"""Engine unduhan HTTP inti (M1).

FR-10 atomic rename `.part` -> final; FR-11 resume `Range`; FR-12 retry
backoff+jitter; FR-14 verifikasi ukuran + checksum; FR-18 dynamic
segmentation multi-koneksi; PRD §8 tidak menyimpan secret; tidak mengunduh
apa pun selain direct-file/unknown di M1.
"""
from __future__ import annotations

import hashlib
import http.client
import os
import random
import socket
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from .naming import filename_from_headers, filename_from_url, safe_join
from .probe import DEFAULT_UA, ProbeResult, probe
from .source import NOT_YET_DOWNLOADABLE, SourceKind, detect_kind_from_url
from .extractor import (
    ExtractorError, ExtractorUnavailable, download_extracted, download_gallery,
)
from .cloud import download_cloud
from .torrent import download_torrent
from .streams import (
    DrmUnsupported, download_dash, download_ftp, download_hls,
    extract_feed_enclosures, fetch_text, scan_page_candidates,
)

__all__ = [
    "DownloadResult", "DownloadError", "UnsupportedSource", "DownloadCancelled",
    "CancelToken", "download", "download_git", "CHUNK",
]

CHUNK = 64 * 1024
_RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}
SEGMENT_THRESHOLD = 1 * 1024 * 1024   # di bawah ini single-stream


class DownloadError(Exception):
    """Gagal mengunduh setelah retry."""


class UnsupportedSource(DownloadError):
    """Kind sumber tidak diunduh di M1."""


class DownloadCancelled(DownloadError):
    """Dibatalkan pemanggil (Ctrl+C / tombol Batal).

    ``resumable``: single-stream & SFTP menyimpan `.part` sehingga panggilan
    berikutnya melanjutkan lewat `Range`; multi-segmen menghapus `.part`
    yang sudah dialokasikan penuh agar tidak terbaca sebagai "lengkap".
    """

    def __init__(self, message: str = "unduhan dibatalkan", *, resumable: bool = True):
        super().__init__(message)
        self.resumable = resumable


class CancelToken:
    """Sinyal pembatalan thread-safe untuk satu unduhan/job."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    def is_cancelled(self) -> bool:
        return self._event.is_set()

    def raise_if_cancelled(self) -> None:
        if self._event.is_set():
            raise DownloadCancelled("unduhan dibatalkan")


@dataclass
class DownloadResult:
    url: str
    path: str
    bytes: int
    kind: SourceKind
    filename: str
    sha256: str | None = None
    md5: str | None = None
    resumed: bool = False
    segments: int = 1
    verified_size: bool | None = None
    verified_checksum: bool | None = None
    expected_checksum: str | None = None
    retries: int = 0
    metadata_path: str | None = None
    partial: bool = False
    stream_note: str = ""

    def to_json(self) -> dict:
        d = dict(self.__dict__)
        d["kind"] = self.kind.value
        return d


def _hashes(data_path: Path) -> tuple[str, str]:
    sha = hashlib.sha256()
    md = hashlib.md5()
    with open(data_path, "rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            sha.update(block)
            md.update(block)
    return sha.hexdigest(), md.hexdigest()


def _sleep_backoff(attempt: int) -> None:
    base = 0.5 * (2 ** (attempt - 1))
    time.sleep(base + random.uniform(0, 0.25))


def _http_response(url: str, headers: dict, timeout: float, method: str = "GET") -> http.client.HTTPResponse:
    parts = urlsplit(url)
    conn_cls = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    conn = conn_cls(parts.hostname or "", parts.port, timeout=timeout)
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    conn.request(method, path, headers=headers)
    return conn.getresponse(), conn


def _open_with_redirects(url: str, headers: dict, timeout: float, max_redirects: int = 10):
    current = url
    for _ in range(max_redirects + 1):
        resp, conn = _http_response(current, headers, timeout)
        if resp.status in (301, 302, 303, 307, 308):
            loc = {k.lower(): v for k, v in resp.getheaders()}.get("location")
            resp.read()
            resp.close()
            conn.close()
            if not loc:
                break
            from urllib.parse import urljoin
            current = urljoin(current, loc)
            continue
        return resp, conn, current
    raise DownloadError(f"terlalu banyak redirect: {url}")


def download(
    url: str,
    *,
    output_dir: str | Path = ".",
    filename: str | None = None,
    connections: int = 4,
    retry: int = 3,
    timeout: float = 30.0,
    headers: dict | None = None,
    checksum: str | None = None,            # "sha256" | "md5" | None
    expected_checksum: str | None = None,
    progress=None,                          # callable(downloaded, total)
    probe_result: ProbeResult | None = None,
    write_metadata: bool = True,
    max_segments: int | None = None,        # batas segmen stream (cuplikan/uji)
    use_extractor: bool | None = None,      # None=auto fallback, True=paksa dulu, False=off
    extractor_path: str | None = None,      # path binary yt-dlp eksplisit (uji)
    cookies: str | None = None,             # path berkas cookies milik pemanggil (opt-in)
    cancel: CancelToken | None = None,      # sinyal batal (Ctrl+C / Pause TUI)
    _depth: int = 0,                        # penjaga rekursi halaman/feed
) -> DownloadResult:
    """Unduh satu URL ke output_dir; kembalikan hasil terverifikasi.

    M1: `direct-file` + `unknown`. M2: HLS/DASH (FR-21), scan halaman
    (FR-06/19), enclosure feed, FTP/FTPS. Lainnya -> UnsupportedSource.
    Konten DRM ditolak eksplisit, tidak pernah di-bypass.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    user_headers = {"User-Agent": DEFAULT_UA, "Accept": "*/*"}
    if headers:
        user_headers.update(headers)

    # Adapter non-HTTP (M5): git & sftp tidak bisa di-probe via HTTP —
    # deteksi dari URL dan tangani sebelum probe.
    url_kind = detect_kind_from_url(url)
    if url_kind == SourceKind.GIT:
        return download_git(url, output_dir, filename=filename, timeout=max(timeout, 120),
                            write_metadata=write_metadata, cancel=cancel)
    if url_kind == SourceKind.SFTP:
        return _download_sftp_source(url, output_dir, filename=filename, timeout=timeout,
                                     progress=progress, write_metadata=write_metadata,
                                     cancel=cancel)
    if url_kind == SourceKind.CLOUD:
        return download_cloud(url, output_dir, filename=filename, timeout=timeout,
                              headers=headers, cookies=cookies,
                              extractor_path=extractor_path,
                              progress=progress, write_metadata=write_metadata,
                              cancel=cancel)
    if url_kind == SourceKind.MAGNET:
        return download_torrent(url, output_dir, filename=filename,
                                timeout=max(timeout, 600), headers=headers,
                                cancel=cancel, write_metadata=write_metadata)

    pr = probe_result or probe(url, headers=headers, timeout=timeout)
    kind = pr.kind

    if kind == SourceKind.TORRENT:
        return download_torrent(pr.url, output_dir, filename=filename,
                                timeout=max(timeout, 600), headers=headers,
                                cancel=cancel, write_metadata=write_metadata)

    def _stream_result(sres) -> DownloadResult:
        sha, md = _hashes(sres.path)
        res = DownloadResult(
            url=pr.url, path=str(sres.path), bytes=sres.total_bytes, kind=kind,
            filename=sres.path.name, sha256=sha, md5=md, segments=sres.segments,
            retries=sres.retries, partial=sres.partial, stream_note=sres.note,
        )
        if checksum:
            res.verified_checksum = _checksum_ok(res, checksum, expected_checksum)
            if res.verified_checksum is False:
                raise DownloadError(f"checksum {checksum} tidak cocok untuk {sres.path}")
        if write_metadata:
            res.metadata_path = _write_metadata(res, meta_root=output_dir)
        return res

    def _stem_hint() -> str:
        raw = filename or pr.filename or "stream"
        return Path(raw).stem or "stream"

    if kind in (SourceKind.STREAM_HLS, SourceKind.STREAM_DASH):
        try:
            if kind == SourceKind.STREAM_HLS:
                sres = download_hls(pr.url, output_dir, stem=_stem_hint(), headers=user_headers,
                                    timeout=timeout, retry=retry, max_segments=max_segments)
            else:
                sres = download_dash(pr.url, output_dir, stem=_stem_hint(), headers=user_headers,
                                     timeout=timeout, retry=retry, max_segments=max_segments)
        except DrmUnsupported as e:
            raise UnsupportedSource(str(e)) from e
        except OSError as e:
            raise DownloadError(str(e)) from e
        return _stream_result(sres)

    if kind == SourceKind.FTP:
        ftp_dest = safe_join(output_dir, filename or filename_from_url(pr.url, "ftp-download"))
        try:
            sres = download_ftp(pr.url, ftp_dest, timeout=timeout)
        except Exception as e:
            raise DownloadError(f"gagal FTP: {e}") from e
        return _stream_result(sres)

    if kind in (SourceKind.WEB_PAGE, SourceKind.FEED):
        if _depth >= 2:
            raise UnsupportedSource("batas rantai halaman/feed tercapai")
        extractor_errors: list[str] = []
        # Mode paksa: extractor situs didahulukan sebelum scan markup.
        if kind == SourceKind.WEB_PAGE and use_extractor is True:
            try:
                sres = download_extracted(pr.url, output_dir, headers=user_headers,
                                          cookies=cookies, executable=extractor_path)
                return _stream_result(sres)
            except (ExtractorUnavailable, ExtractorError) as e:
                extractor_errors.append(f"yt-dlp: {e}")
        try:
            text, final_url, _r = fetch_text(pr.url, headers=user_headers, timeout=timeout, retry=retry)
        except OSError as e:
            raise DownloadError(str(e)) from e
        if kind == SourceKind.FEED:
            from urllib.parse import urljoin as _uj
            encs = extract_feed_enclosures(text)
            if not encs:
                raise UnsupportedSource("feed tanpa enclosure yang bisa diunduh")
            target = _uj(final_url, encs[0])
        else:
            cands = [c for c in scan_page_candidates(text, final_url)
                     if c not in (pr.url, url)]
            if cands:
                target = cands[0]
                return download(target, output_dir=output_dir, filename=filename,
                                connections=connections, retry=retry, timeout=timeout,
                                headers=headers, checksum=checksum,
                                expected_checksum=expected_checksum,
                                write_metadata=write_metadata, max_segments=max_segments,
                                use_extractor=use_extractor, extractor_path=extractor_path,
                                cookies=cookies, _depth=_depth + 1)
            # Scan markup kosong: fallback extractor (M3), kecuali dimatikan.
            if use_extractor is not False:
                try:
                    sres = download_extracted(pr.url, output_dir, headers=user_headers,
                                              cookies=cookies, executable=extractor_path)
                    return _stream_result(sres)
                except (ExtractorUnavailable, ExtractorError) as e:
                    extractor_errors.append(f"yt-dlp: {e}")
                try:
                    sres = download_gallery(pr.url, output_dir, stem=_stem_hint(),
                                            headers=user_headers, cookies=cookies,
                                            retry=retry)
                    return _stream_result(sres)
                except (ExtractorUnavailable, ExtractorError, OSError) as e:
                    extractor_errors.append(f"gallery-dl: {e}")
            detail = "; ".join(extractor_errors)[:400] if extractor_errors else "extractor dimatikan"
            raise UnsupportedSource(
                "halaman web terdeteksi; tidak ada kandidat stream/file "
                f"eksplisit di markup, dan extractor gagal: {detail}")
        return download(target, output_dir=output_dir, filename=filename,
                        connections=connections, retry=retry, timeout=timeout,
                        headers=headers, checksum=checksum,
                        expected_checksum=expected_checksum,
                        write_metadata=write_metadata, max_segments=max_segments,
                        use_extractor=use_extractor, extractor_path=extractor_path,
                        cookies=cookies, _depth=_depth + 1)

    if kind in NOT_YET_DOWNLOADABLE:
        raise UnsupportedSource(
            f"kind '{kind.value}' dideteksi tapi belum diunduh; "
            "butuh adapter milestone berikutnya."
        )

    # Nama file aman.
    chosen = filename or pr.filename or filename_from_headers(pr.headers, pr.url, "download")
    dest = safe_join(output_dir, chosen)
    part = dest.with_name(dest.name + ".part")
    meta_path = dest.with_name(dest.name + ".part.meta")

    total = pr.content_length
    supports_range = bool(pr.supports_range and pr.accept_ranges and total is not None)

    # Penghitung retry nyata: setiap percobaan ulang (single-stream maupun
    # per-segmen multi-stream) menambahkannya. Diproteksi lock karena
    # worker multi-segmen memanggilnya dari banyak thread.
    _retries = [0]
    _retries_lock = threading.Lock()

    def _bump_retry(_n=None):
        with _retries_lock:
            _retries[0] += 1

    resumed = False
    segments = 1

    existing_part = part.stat().st_size if part.exists() else 0

    # Sudah ada file final identik? (dedup sederhana berdasar ukuran) -> skip
    if dest.exists() and total is not None and dest.stat().st_size == total and existing_part == 0:
        sha, md = _hashes(dest)
        res = DownloadResult(url=pr.url, path=str(dest), bytes=dest.stat().st_size, kind=kind,
                             filename=dest.name, sha256=sha, md5=md, verified_size=True,
                             segments=1, resumed=False, retries=0)
        if checksum:
            res.verified_checksum = _checksum_ok(res, checksum, expected_checksum)
        return res

    if existing_part and not supports_range:
        # Tidak bisa resume tanpa Range; mulai ulang.
        try:
            part.unlink()
        except FileNotFoundError:
            pass
        existing_part = 0

    if supports_range and total is not None and connections > 1 and total >= SEGMENT_THRESHOLD \
            and existing_part == 0:
        # Multi-segment fresh download.
        segments = min(connections, max(1, total // (256 * 1024)))
        _download_multiseg(pr.url, part, total, segments, user_headers, timeout, retry,
                           progress=progress, retries_counter=_bump_retry, cancel=cancel)
        resumed = False
    else:
        # Single stream (+ resume bila ada `.part` & supports_range).
        start = existing_part if (supports_range and existing_part and existing_part < (total or 1 << 62)) else 0
        if start:
            resumed = True
        _download_single(pr.url, part, start=start, total=total, headers=user_headers,
                         timeout=timeout, retry=retry, progress=progress,
                         retries_counter=_bump_retry, cancel=cancel)
        segments = 1

    # Verifikasi ukuran.
    actual = part.stat().st_size if part.exists() else 0
    verified_size = None
    if total is not None:
        verified_size = (actual == total)
        if not verified_size:
            raise DownloadError(f"ukuran tidak cocok: diunduh {actual} != total {total}")

    # Atomic rename `.part` -> final.
    os.replace(part, dest)
    try:
        if meta_path.exists():
            meta_path.unlink()
    except FileNotFoundError:
        pass

    sha, md = _hashes(dest)
    result = DownloadResult(
        url=pr.url, path=str(dest), bytes=actual, kind=kind, filename=dest.name,
        sha256=sha, md5=md, resumed=resumed, segments=segments,
        verified_size=verified_size, retries=_retries[0],
    )
    if checksum:
        result.verified_checksum = _checksum_ok(result, checksum, expected_checksum)
        if result.verified_checksum is False:
            raise DownloadError(f"checksum {checksum} tidak cocok untuk {dest}")
    if write_metadata:
        result.metadata_path = _write_metadata(result, meta_root=output_dir)
    return result


def _checksum_ok(result: DownloadResult, checksum: str, expected: str | None) -> bool | None:
    got = result.sha256 if checksum.lower() == "sha256" else result.md5
    if expected:
        return got is not None and got.lower() == expected.lower().strip()
    return None  # checksum dihitung & dilaporkan; tidak ada pembanding eksternal


def _write_metadata(result: DownloadResult, *, meta_root: Path) -> str | None:
    import json
    meta_dir = meta_root / ".universedownloader" / "metadata"
    try:
        meta_dir.mkdir(parents=True, exist_ok=True)
        # Nama metadata tidak menyimpan secret; hanya info unduhan.
        safe = result.filename.replace(os.sep, "_")
        path = meta_dir / (safe + ".json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(result.to_json(), f, ensure_ascii=False, indent=2)
        return str(path)
    except OSError:
        return None


def _download_single(url, part, *, start, total, headers, timeout, retry, progress, retries_counter, cancel=None) -> None:
    h = dict(headers)
    if start:
        h["Range"] = f"bytes={start}-"
    attempt = 0
    while True:
        try:
            resp, conn, _final = _open_with_redirects(url, h, timeout)
            try:
                status = resp.status
                if start and status != 206:
                    # server tidak hormati Range -> mulai ulang
                    start = 0
                    h.pop("Range", None)
                    mode_truncate = True
                else:
                    mode_truncate = (start == 0)
                written = start
                # buka file
                flag = "r+b" if (part.exists() and not mode_truncate) else "wb"
                with open(part, flag) as out:
                    if start and not mode_truncate:
                        out.seek(start)
                    else:
                        out.truncate(0)
                    while True:
                        chunk = resp.read(CHUNK)
                        if not chunk:
                            break
                        if cancel is not None:
                            cancel.raise_if_cancelled()
                        out.write(chunk)
                        written += len(chunk)
                        if progress:
                            progress(written, total)
                # Koneksi putus di tengah: resp.read() bisa mengembalikan b""
                # seolah EOF bersih. Bila total diketahui dan belum lengkap,
                # anggap gagal sementara -> retry loop melanjutkan via Range
                # dari ukuran .part saat ini (resume), bukan selesai palsu.
                if total is not None and written < total:
                    raise OSError(f"short read: {written} < {total}")
                return
            finally:
                resp.close()
                conn.close()
        except (http.client.HTTPException, OSError, socket.timeout) as exc:
            attempt += 1
            retries_counter(attempt)
            if attempt > retry:
                raise DownloadError(f"gagal stream setelah {retry} retry: {exc}") from exc
            # recompute resume offset dari file
            start = part.stat().st_size if part.exists() and start is not None else start
            if start:
                h["Range"] = f"bytes={start}-"
            _sleep_backoff(attempt)


def _download_multiseg(url, part, total, segments, headers, timeout, retry, progress, retries_counter, cancel=None) -> None:
    # pre-allocate
    with open(part, "wb") as f:
        f.truncate(total)
    seg_size = total // segments
    bounds = []
    for i in range(segments):
        s = i * seg_size
        e = total - 1 if i == segments - 1 else (i + 1) * seg_size - 1
        bounds.append((s, e))

    done = [0] * segments
    done_lock = threading.Lock()
    errors: list = []

    def worker(idx, s, e):
        nonlocal errors
        h = dict(headers)
        h["Range"] = f"bytes={s}-{e}"
        attempt = 0
        want = e - s + 1
        try:
            while True:
                try:
                    if cancel is not None:
                        cancel.raise_if_cancelled()
                    resp, conn, _f = _open_with_redirects(url, h, timeout)
                    try:
                        if resp.status not in (206, 200):
                            raise DownloadError(f"range status {resp.status}")
                        got = 0
                        pos = s
                        fd = os.open(part, os.O_WRONLY)
                        try:
                            while got < want:
                                if cancel is not None:
                                    cancel.raise_if_cancelled()
                                chunk = resp.read(min(CHUNK, want - got))
                                if not chunk:
                                    break
                                os.pwrite(fd, chunk, pos)
                                pos += len(chunk)
                                got += len(chunk)
                        finally:
                            os.close(fd)
                        if got < want:
                            raise DownloadError(f"segmen {idx} pendek: {got}<{want}")
                        with done_lock:
                            done[idx] = want
                            if progress:
                                progress(sum(done), total)
                        return
                    finally:
                        resp.close()
                        conn.close()
                except (http.client.HTTPException, OSError, socket.timeout, DownloadError) as exc:
                    if isinstance(exc, DownloadCancelled):
                        raise
                    attempt += 1
                    retries_counter(attempt)
                    if attempt > retry:
                        raise DownloadError(f"segmen {idx} gagal: {exc}") from exc
                    _sleep_backoff(attempt)
        except Exception as exc:  # kumpulkan, jangan crash thread diam-diam
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i, s, e)) for i, (s, e) in enumerate(bounds)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if errors:
        if any(isinstance(e, DownloadCancelled) for e in errors):
            # `.part` teralokasi penuh (berlubang) tidak boleh dibaca sebagai
            # unduhan selesai — hapus supaya resume berikutnya mulai bersih.
            try:
                part.unlink()
            except FileNotFoundError:
                pass
            raise DownloadCancelled("unduhan multi-segmen dibatalkan", resumable=False)
        raise DownloadError(f"multi-segmen gagal: {errors[0]}")


def _git_dir_name(url: str) -> str:
    name = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
    if name.endswith(".git"):
        name = name[:-4]
    return name or "repo"


def download_git(url: str, output_dir: str | Path, *, filename: str | None = None,
                 timeout: float = 300.0, write_metadata: bool = True,
                 cancel: CancelToken | None = None) -> DownloadResult:
    """FR-03 `git`: clone repo via binary `git` (delegasi, bukan re-implement).

    Repo yang sudah ada di output dir di-`pull --ff-only`, bukan ditimpa.
    Sumber privat mengikuti kredensial git milik pengguna di mesin ini
    (credential helper/SSH agent); aplikasi tidak menyimpan secret.
    """
    import subprocess

    if cancel is not None:
        cancel.raise_if_cancelled()
    name = filename or _git_dir_name(url)
    dest = safe_join(output_dir, name)
    if dest.exists() and (dest / ".git").exists():
        cmd = ["git", "-C", str(dest), "pull", "--ff-only"]
    else:
        cmd = ["git", "clone", "--depth", "1", url, str(dest)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        raise DownloadError(f"git timeout {timeout:.0f}s: {url}") from e
    except OSError as e:
        raise DownloadError(f"git tidak bisa dijalankan: {e}") from e
    if proc.returncode != 0:
        tail = (proc.stderr or "").strip().replace("\n", " ")[-300:]
        raise DownloadError(f"git gagal: {tail}")
    total = 0
    for p in dest.rglob("*"):
        if p.is_file() and ".git" not in p.parts:
            try:
                total += p.stat().st_size
            except OSError:
                pass
    res = DownloadResult(url=url, path=str(dest), bytes=total, kind=SourceKind.GIT,
                         filename=name, segments=1)
    if write_metadata:
        res.metadata_path = _write_metadata(res, meta_root=Path(output_dir))
    return res


def _download_sftp_source(url: str, output_dir: Path, *, filename: str | None,
                          timeout: float, progress, write_metadata: bool,
                          cancel: CancelToken | None = None) -> DownloadResult:
    from .sftp import SftpCancelled, SftpError, SftpUnavailable, download_sftp

    if cancel is not None:
        cancel.raise_if_cancelled()
    dest_name = filename or filename_from_url(url, "sftp-download")
    dest = safe_join(output_dir, dest_name)
    try:
        sres = download_sftp(url, dest, timeout=timeout, progress=progress, cancel=cancel)
    except SftpUnavailable as e:
        raise UnsupportedSource(str(e)) from e
    except SftpCancelled as e:
        raise DownloadCancelled(str(e)) from e
    except (SftpError, OSError) as e:
        raise DownloadError(str(e)) from e
    sha, md = _hashes(dest)
    res = DownloadResult(url=url, path=str(dest), bytes=sres.total_bytes,
                         kind=SourceKind.SFTP, filename=dest.name,
                         sha256=sha, md5=md, segments=1, resumed=sres.resumed,
                         stream_note=sres.note)
    if write_metadata:
        res.metadata_path = _write_metadata(res, meta_root=output_dir)
    return res
