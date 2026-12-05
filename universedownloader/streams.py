"""Adapter streaming & sumber M2: HLS, DASH, scan halaman, feed, FTP.

FR-19 (media sniffing kandidat stream dari halaman), FR-21 (rekonstruksi
HLS/DASH + remux), PRD §6 (Stream: .m3u8/.mpd; FTP; feed).

Batas keras yang ditegakkan di modul ini:
- Playlist/MPD terenkripsi DRM (HLS `EXT-X-KEY` METHOD != NONE selain
  identitas METHOD=NONE; DASH `ContentProtection`) -> DrmUnsupported,
  tidak pernah diunduh.
- Segmen diunduh persis seperti yang diminta pemain; tidak ada bypass
  DRM/auth, tidak mengambil kredensial. Header sesi hanya diteruskan bila
  pemanggil memberikannya sendiri (opt-in).
- Halaman web: hanya kandidat stream/file yang tampak eksplisit di markup
  halaman yang diikuti, dengan prioritas stream di atas file langsung.
"""
from __future__ import annotations

import ftplib
import http.client
import os
import random
import re
import shutil
import socket
import subprocess
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

from .naming import sanitize_filename

__all__ = [
    "DrmUnsupported", "StreamResult", "fetch_bytes", "fetch_text",
    "parse_hls", "download_hls", "download_dash", "scan_page_candidates",
    "extract_feed_enclosures", "parse_ftp_url", "download_ftp", "mux_av",
]

_REDIRECTS = {301, 302, 303, 307, 308}


class DrmUnsupported(Exception):
    """Konten terenkripsi DRM; tidak diunduh (bukan kegagalan jaringan)."""


@dataclass
class StreamResult:
    path: Path
    total_bytes: int
    segments: int = 0
    retries: int = 0
    partial: bool = False
    extra_files: list = field(default_factory=list)
    variant_bandwidth: int | None = None
    muxed: bool = False
    note: str = ""


# ---------------------------------------------------------------- fetch

def _once(url: str, headers: dict, timeout: float):
    parts = urlsplit(url)
    cls = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    conn = cls(parts.hostname or "", parts.port, timeout=timeout)
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    conn.request("GET", path, headers=headers)
    return conn.getresponse(), conn


def fetch_bytes(url: str, *, headers: dict | None = None, timeout: float = 30.0,
                retry: int = 3) -> tuple[bytes, str, int]:
    """GET dengan redirect + retry backoff. Kembalikan (body, url_akhir, retries)."""
    h = {"User-Agent": "UniverseDownloader/0.1 (+local; no telemetry)", "Accept": "*/*"}
    if headers:
        h.update(headers)
    attempt = 0
    while True:
        try:
            current = url
            for _ in range(11):
                resp, conn = _once(current, h, timeout)
                try:
                    status = resp.status
                    hdrs = {k.lower(): v for k, v in resp.getheaders()}
                    if status in _REDIRECTS and "location" in hdrs:
                        resp.read()
                        current = urljoin(current, hdrs["location"])
                        continue
                    body = resp.read()
                    if status >= 400:
                        raise OSError(f"HTTP {status} pada {current}")
                    return body, current, attempt
                finally:
                    resp.close(); conn.close()
            raise OSError(f"terlalu banyak redirect: {url}")
        except (http.client.HTTPException, OSError, socket.timeout) as exc:
            attempt += 1
            if attempt > retry:
                raise OSError(f"gagal fetch setelah {retry} retry: {url}: {exc}") from exc
            time.sleep(0.5 * (2 ** (attempt - 1)) + random.uniform(0, 0.25))


def fetch_text(url: str, **kw) -> tuple[str, str, int]:
    body, final, retries = fetch_bytes(url, **kw)
    return body.decode("utf-8", errors="replace"), final, retries


# ------------------------------------------------------------------ HLS

def parse_hls(text: str, base_url: str) -> dict:
    """Parse playlist HLS. Mengembalikan variants/segments/init/encrypted."""
    variants = []
    segments = []
    init_segment = None
    encrypted = False
    is_master = False
    lines = [ln.strip() for ln in text.splitlines()]
    i = 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("#EXT-X-STREAM-INF:"):
            is_master = True
            attrs = _parse_attrs(ln.split(":", 1)[1])
            bw = int(attrs.get("BANDWIDTH", "0") or 0)
            # URI adalah baris non-komentar berikutnya
            j = i + 1
            while j < len(lines) and (not lines[j] or lines[j].startswith("#")):
                j += 1
            if j < len(lines):
                variants.append({"bandwidth": bw, "resolution": attrs.get("RESOLUTION", ""),
                                 "url": urljoin(base_url, lines[j])})
            i = j
        elif ln.startswith("#EXT-X-MAP:"):
            m = re.search(r'URI="([^"]+)"', ln)
            if m:
                init_segment = urljoin(base_url, m.group(1))
        elif ln.startswith("#EXT-X-KEY:"):
            m = re.search(r"METHOD=([^,]+)", ln)
            if m and m.group(1).strip().upper() != "NONE":
                encrypted = True
        elif ln and not ln.startswith("#"):
            segments.append(urljoin(base_url, ln))
        i += 1
    return {"is_master": is_master, "variants": variants, "segments": segments,
            "init_segment": init_segment, "encrypted": encrypted}


def _parse_attrs(s: str) -> dict:
    out = {}
    for part in re.findall(r'([A-Z0-9-]+)=("[^"]*"|[^,]*)', s):
        out[part[0]] = part[1].strip().strip('"')
    return out


def download_hls(url: str, output_dir: str | Path, *, stem: str = "stream",
                 headers: dict | None = None, timeout: float = 30.0, retry: int = 3,
                 max_segments: int | None = None) -> StreamResult:
    """Unduh HLS: pilih variant bandwidth tertinggi, gabung segmen apa adanya.

    Segmen `.ts` digabung menjadi `.ts`; bila ada init segment fMP4 atau
    segmen `.m4s`/`.mp4`, hasilnya `.mp4` (init + segmen). Playlist
    terenkripsi -> DrmUnsupported. `max_segments` membatasi jumlah segmen
    (hasil `partial=True`) untuk cuplikan/uji.
    """
    output_dir = Path(output_dir); output_dir.mkdir(parents=True, exist_ok=True)
    text, final_url, r0 = fetch_text(url, headers=headers, timeout=timeout, retry=retry)
    pl = parse_hls(text, final_url)
    if pl["encrypted"]:
        raise DrmUnsupported("playlist HLS terenkripsi (EXT-X-KEY); DRM tidak didukung")
    bandwidth = None
    retries = r0
    if pl["is_master"] and pl["variants"]:
        best = max(pl["variants"], key=lambda v: v["bandwidth"])
        bandwidth = best["bandwidth"]
        text, final_url, r1 = fetch_text(best["url"], headers=headers, timeout=timeout, retry=retry)
        retries += r1
        pl = parse_hls(text, final_url)
        if pl["encrypted"]:
            raise DrmUnsupported("playlist HLS terenkripsi (EXT-X-KEY); DRM tidak didukung")
    segments = pl["segments"]
    partial = False
    if max_segments is not None and len(segments) > max_segments:
        segments = segments[:max_segments]
        partial = True
    is_fmp4 = pl["init_segment"] is not None or any(
        s.split("?")[0].lower().endswith((".m4s", ".mp4")) for s in segments)
    ext = ".mp4" if is_fmp4 else ".ts"
    stem = sanitize_filename(stem, "stream")
    dest = output_dir / (stem + ext)
    tmp = dest.with_name(dest.name + ".part")
    total = 0
    with open(tmp, "wb") as out:
        if pl["init_segment"]:
            body, _, rr = fetch_bytes(pl["init_segment"], headers=headers, timeout=timeout, retry=retry)
            retries += rr; out.write(body); total += len(body)
        for seg in segments:
            body, _, rr = fetch_bytes(seg, headers=headers, timeout=timeout, retry=retry)
            retries += rr; out.write(body); total += len(body)
    os.replace(tmp, dest)
    return StreamResult(path=dest, total_bytes=total, segments=len(segments),
                        retries=retries, partial=partial, variant_bandwidth=bandwidth,
                        note="hls-concat")


# ----------------------------------------------------------------- DASH

def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _children(elem, name: str):
    return [c for c in elem if _local(c.tag) == name]


def _child(elem, name: str):
    for c in elem:
        if _local(c.tag) == name:
            return c
    return None


def _parse_iso_duration(s: str | None) -> float | None:
    if not s:
        return None
    m = re.fullmatch(r"P(?:(\d+(?:\.\d+)?)D)?(?:T(?:(\d+(?:\.\d+)?)H)?(?:(\d+(?:\.\d+)?)M)?(?:(\d+(?:\.\d+)?)S)?)?", s.strip())
    if not m:
        return None
    d, h, mi, sec = (float(x) if x else 0.0 for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + sec


def _tmpl(template: str, *, rep_id: str, bandwidth: int | str, number: int | None = None) -> str:
    out = template.replace("$RepresentationID$", str(rep_id)).replace("$Bandwidth$", str(bandwidth))
    if number is not None:
        out = re.sub(r"\$Number%0(\d+)d\$", lambda m: str(number).zfill(int(m.group(1))), out)
        out = out.replace("$Number$", str(number))
    return out


def _dash_representations(root):
    """Kumpulkan representation video/audio dengan template/list segmennya."""
    if any(_local(e.tag) == "ContentProtection" for e in root.iter()):
        raise DrmUnsupported("MPD memuat ContentProtection; DRM tidak didukung")
    total_dur = _parse_iso_duration(root.get("mediaPresentationDuration"))
    reps = []
    for period in root.iter():
        if _local(period.tag) != "Period":
            continue
        period_dur = total_dur or _parse_iso_duration(period.get("duration"))
        for aset in _children(period, "AdaptationSet"):
            aset_mime = aset.get("mimeType") or aset.get("contentType") or ""
            aset_tmpl = _child(aset, "SegmentTemplate")
            aset_list = _child(aset, "SegmentList")
            for rep in _children(aset, "Representation"):
                mime = rep.get("mimeType") or aset_mime
                # Elemen XML tanpa anak bernilai falsy; jangan pakai `or`
                # pada elemen, pakai cek None eksplisit.
                tmpl = _child(rep, "SegmentTemplate")
                if tmpl is None:
                    tmpl = aset_tmpl
                seglist = _child(rep, "SegmentList")
                if seglist is None:
                    seglist = aset_list
                if _child(rep, "SegmentTimeline") is not None or (tmpl is not None and _child(tmpl, "SegmentTimeline") is not None):
                    raise OSError("SegmentTimeline DASH belum didukung di adapter ini")
                reps.append({
                    "id": rep.get("id", "rep"),
                    "bandwidth": int(rep.get("bandwidth") or 0),
                    "mime": mime,
                    "template": tmpl, "seglist": seglist, "duration": period_dur,
                })
    return reps


def _dash_segment_urls(rep: dict, base_url: str, max_segments: int | None):
    """Daftar URL segmen media (tanpa init) untuk satu representation."""
    tmpl = rep["template"]
    if tmpl is not None:
        timescale = float(tmpl.get("timescale") or 1)
        seg_dur = float(tmpl.get("duration") or 1) / timescale
        start = int(tmpl.get("startNumber") or 1)
        total = rep["duration"]
        if total is None or seg_dur <= 0:
            raise OSError("durasi MPD/SegmentTemplate tidak diketahui; jumlah segmen tak bisa ditentukan")
        count = int(-(-total // seg_dur))  # ceil
        urls = []
        for n in range(start, start + count):
            urls.append(urljoin(base_url, _tmpl(tmpl.get("media", ""), rep_id=rep["id"],
                                                 bandwidth=rep["bandwidth"], number=n)))
        return urls, total
    seglist = rep["seglist"]
    if seglist is not None:
        urls = [urljoin(base_url, s.get("media", "")) for s in _children(seglist, "SegmentURL")]
        return urls, rep["duration"]
    raise OSError("representation tanpa SegmentTemplate/SegmentList")


def _dash_init_url(rep: dict, base_url: str):
    tmpl = rep["template"]
    if tmpl is not None and tmpl.get("initialization"):
        return urljoin(base_url, _tmpl(tmpl.get("initialization"), rep_id=rep["id"], bandwidth=rep["bandwidth"]))
    seglist = rep["seglist"]
    if seglist is not None:
        init = _child(seglist, "Initialization")
        if init is not None and init.get("sourceURL"):
            return urljoin(base_url, init.get("sourceURL"))
    return None


def _ext_for_mime(mime: str) -> str:
    mime = (mime or "").split(";")[0].strip().lower()
    return {"video/mp4": ".mp4", "audio/mp4": ".m4a", "video/webm": ".webm",
            "audio/webm": ".weba", "video/mp2t": ".ts"}.get(mime, ".bin")


def download_dash(url: str, output_dir: str | Path, *, stem: str = "stream",
                  headers: dict | None = None, timeout: float = 30.0, retry: int = 3,
                  max_segments: int | None = None) -> StreamResult:
    """Unduh DASH: representation video bandwidth tertinggi; audio terbaik
    diunduh terpisah dan di-mux dengan ffmpeg bila tersedia & berhasil.
    `ContentProtection` -> DrmUnsupported."""
    output_dir = Path(output_dir); output_dir.mkdir(parents=True, exist_ok=True)
    body, final_url, retries = fetch_bytes(url, headers=headers, timeout=timeout, retry=retry)
    root = ET.fromstring(body)
    reps = _dash_representations(root)
    videos = [r for r in reps if r["mime"].startswith("video/")]
    audios = [r for r in reps if r["mime"].startswith("audio/")]
    if not videos:
        raise OSError("MPD tanpa representation video")
    best_v = max(videos, key=lambda r: r["bandwidth"])
    stem = sanitize_filename(stem, "stream")

    def grab(rep, suffix):
        urls, _dur = _dash_segment_urls(rep, final_url, max_segments)
        partial = False
        if max_segments is not None and len(urls) > max_segments:
            urls = urls[:max_segments]; partial = True
        dest = output_dir / (stem + suffix)
        tmp = dest.with_name(dest.name + ".part")
        total = 0; rr_sum = 0
        with open(tmp, "wb") as out:
            init = _dash_init_url(rep, final_url)
            if init:
                b, _, rr = fetch_bytes(init, headers=headers, timeout=timeout, retry=retry)
                rr_sum += rr; out.write(b); total += len(b)
            for u in urls:
                b, _, rr = fetch_bytes(u, headers=headers, timeout=timeout, retry=retry)
                rr_sum += rr; out.write(b); total += len(b)
        os.replace(tmp, dest)
        return dest, total, len(urls), partial, rr_sum

    vpath, vtotal, vseg, vpartial, vr = grab(best_v, _ext_for_mime(best_v["mime"]))
    retries += vr
    extra = []
    muxed = False
    audio_path = None
    if audios:
        best_a = max(audios, key=lambda r: r["bandwidth"])
        audio_path, atotal, aseg, apartial, ar = grab(best_a, "_audio" + _ext_for_mime(best_a["mime"]))
        retries += ar; extra.append(audio_path)
        vpartial = vpartial or apartial
        if mux_av(vpath, audio_path, output_dir / (stem + ".mp4")):
            muxed = True
            for extra_f in [vpath, audio_path]:
                try:
                    extra_f.unlink()
                except FileNotFoundError:
                    pass
            extra = []
            return StreamResult(path=output_dir / (stem + ".mp4"),
                                total_bytes=(output_dir / (stem + ".mp4")).stat().st_size,
                                segments=vseg + aseg, retries=retries, partial=vpartial,
                                variant_bandwidth=best_v["bandwidth"], muxed=True,
                                note="dash-muxed-ffmpeg-copy")
    return StreamResult(path=vpath, total_bytes=vtotal, segments=vseg, retries=retries,
                        partial=vpartial, extra_files=extra,
                        variant_bandwidth=best_v["bandwidth"], muxed=False,
                        note="dash-separate" if audios else "dash-video-only")


def mux_av(video: Path, audio: Path, dest: Path) -> bool:
    """Mux video+audio dengan ffmpeg `-c copy`; False bila tak ada ffmpeg/gagal."""
    ff = shutil.which("ffmpeg")
    if not ff:
        return False
    try:
        r = subprocess.run([ff, "-y", "-v", "error", "-i", str(video), "-i", str(audio),
                            "-c", "copy", str(dest)], capture_output=True, timeout=300)
        return r.returncode == 0 and dest.exists() and dest.stat().st_size > 0
    except (OSError, subprocess.SubprocessError):
        return False


# ------------------------------------------------------- page scan & feed

_STREAM_EXTS = (".m3u8", ".mpd")
_VIDEO_EXTS = (".mp4", ".webm", ".mkv", ".mov", ".m4v")
_AUDIO_EXTS = (".mp3", ".m4a", ".aac", ".ogg", ".opus")


def scan_page_candidates(html: str, base_url: str) -> list[str]:
    """Kandidat media eksplisit di markup: stream > video > audio.

    Url relatif diselesaikan terhadap `base_url`. Duplikat dibuang dengan
    urutan kemunculan dipertahankan dalam tiap tingkat prioritas.
    """
    found: list[str] = []
    patterns = [
        r'(?:src|href)\s*=\s*["\']([^"\']+)["\']',
        r'["\'](?:file|source|src|url|hls|dash)["\']\s*:\s*["\']([^"\']+)["\']',
        r'["\'](https?://[^"\']+)["\']',
    ]
    for pat in patterns:
        for m in re.finditer(pat, html, re.I):
            u = m.group(1).strip()
            low = u.split("?")[0].lower()
            if low.endswith(_STREAM_EXTS + _VIDEO_EXTS + _AUDIO_EXTS) and u not in found:
                found.append(u)

    def rank(u: str) -> int:
        low = u.split("?")[0].lower()
        if low.endswith(_STREAM_EXTS):
            return 0
        if low.endswith(_VIDEO_EXTS):
            return 1
        return 2

    ordered = sorted(found, key=rank)  # stabil: urutan asli dalam tingkat sama
    return [urljoin(base_url, u) for u in ordered]


def extract_feed_enclosures(text: str) -> list[str]:
    """URL enclosure RSS (`<enclosure url=...>`) / Atom (`link rel=enclosure`)."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        # HTML-ish feed: ambil atribut url enclosure dengan regex sebagai cadangan.
        return re.findall(r'<enclosure[^>]+url=["\']([^"\']+)["\']', text, re.I)
    out: list[str] = []
    for e in root.iter():
        if _local(e.tag) == "enclosure" and e.get("url"):
            out.append(e.get("url"))
    if not out:
        for e in root.iter():
            if _local(e.tag) == "link" and e.get("rel") == "enclosure" and e.get("href"):
                out.append(e.get("href"))
    return out


# ------------------------------------------------------------------- FTP

def parse_ftp_url(url: str) -> dict:
    p = urlsplit(url)
    if p.scheme not in ("ftp", "ftps"):
        raise ValueError(f"bukan URL FTP: {url!r}")
    return {"scheme": p.scheme, "host": p.hostname or "",
            "port": p.port or (21 if p.scheme == "ftp" else 990),
            "username": unquote(p.username or "anonymous"),
            "password": unquote(p.password or "anonymous@"),
            "path": unquote(p.path or "/")}


def download_ftp(url: str, dest: Path, *, timeout: float = 30.0) -> StreamResult:
    """Unduh satu berkas FTP/FTPS ke `dest` (melalui `.part` di folder sama)."""
    info = parse_ftp_url(url)
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    ftp = ftplib.FTP_TLS(timeout=timeout) if info["scheme"] == "ftps" else ftplib.FTP(timeout=timeout)
    try:
        ftp.connect(info["host"], info["port"])
        ftp.login(info["username"], info["password"])
        if info["scheme"] == "ftps":
            ftp.prot_p()
        with open(tmp, "wb") as out:
            ftp.retrbinary(f"RETR {info['path']}", out.write)
    finally:
        try:
            ftp.quit()
        except Exception:
            try:
                ftp.close()
            except Exception:
                pass
    os.replace(tmp, dest)
    return StreamResult(path=dest, total_bytes=dest.stat().st_size, segments=1,
                        retries=0, partial=False, note="ftp")
