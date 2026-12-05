"""Extractor engine M3: membungkus yt-dlp dan gallery-dl (subprocess).

PRD §12 M3 / FR-19: situs yang menyajikan video/gambar/playlist tanpa
tautan berkas langsung yang jelas ditangani extractor matang, bukan
parser buatan sendiri. Modul ini hanya *menjalankan* binary extractor
yang terpasang di mesin pemanggil dan melaporkan hasilnya secara jujur.

Batas keras:
- Binary tidak ditemukan -> ExtractorUnavailable (bukan kegagalan diam).
- Cookies hanya diteruskan bila pemanggil memberi path berkas cookie
  miliknya sendiri secara eksplisit (opt-in); isinya tidak pernah
  disalin ke log/metadata/repo.
- Tidak ada bypass DRM/auth; kegagalan extractor (bot-check, geo, DRM,
  halaman berubah) dilaporkan sebagai ExtractorError dengan ringkasan
  stderr untuk diagnosis.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from .naming import filename_from_url, sanitize_filename
from .streams import fetch_bytes

__all__ = [
    "ExtractorUnavailable", "ExtractorError", "ExtractorResult",
    "find_tool", "probe_extracted", "download_extracted",
    "download_gallery", "DEFAULT_FORMAT",
]

DEFAULT_FORMAT = "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b/best"


class ExtractorUnavailable(Exception):
    """Binary extractor tidak terpasang di mesin ini."""


class ExtractorError(Exception):
    """Extractor berjalan tetapi gagal (halaman berubah, bot-check, dst.)."""


@dataclass
class ExtractorResult:
    # Atribut ini diselaraskan dengan StreamResult agar dapat memakai
    # jalur finalisasi yang sama di download.py.
    path: Path
    total_bytes: int
    segments: int = 1
    retries: int = 0
    partial: bool = False
    note: str = ""
    files: list = field(default_factory=list)
    title: str = ""
    extractor: str = ""


def find_tool(name: str | None, *, override: str | None = None) -> str:
    """Lokasi binary; `override` (path eksplisit) didahulukan."""
    cand = override or name
    if cand:
        p = shutil.which(cand) or (cand if Path(cand).expanduser().exists() else None)
        if p:
            return str(Path(p).expanduser()) if os.path.sep in str(p) else p
    raise ExtractorUnavailable(
        f"binary '{name}' tidak ditemukan di PATH; pasang dulu atau beri path eksplisit"
    )


def _common_args(url: str, headers: dict | None, cookies: str | None) -> list[str]:
    args: list[str] = []
    if cookies:
        if not Path(cookies).expanduser().exists():
            raise ExtractorError(f"berkas cookies tidak ditemukan: {cookies}")
        args += ["--cookies", str(Path(cookies).expanduser())]
    for k, v in (headers or {}).items():
        args += ["--add-header", f"{k}:{v}"]
    # yt-dlp 2025+ butuh runtime JS untuk tantangan situs tertentu;
    # node yang terpasang dipakai bila tersedia. Versi lama yang menolak
    # argumen ini akan gagal terbuka dan dilaporkan sebagai ExtractorError.
    args.append(url)
    return args


def _run(cmd: list[str], *, timeout: int) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        raise ExtractorError(f"extractor timeout setelah {timeout}s: {cmd[0]}") from e
    except OSError as e:
        raise ExtractorUnavailable(f"tidak bisa menjalankan {cmd[0]}: {e}") from e


def _stderr_tail(proc: subprocess.CompletedProcess, limit: int = 500) -> str:
    s = (proc.stderr or "").strip().replace("\n", " ")
    return s[-limit:] if s else f"exit={proc.returncode}"


def probe_extracted(url: str, *, headers: dict | None = None,
                    cookies: str | None = None, executable: str | None = None,
                    timeout: int = 120) -> dict:
    """Info satu media via `yt-dlp -j --no-playlist` (tanpa mengunduh)."""
    exe = find_tool("yt-dlp", override=executable)
    cmd = [exe, "-j", "--no-warnings", "--no-playlist"]
    if shutil.which("node"):
        cmd += ["--js-runtimes", "node"]
    cmd += _common_args(url, headers, cookies)
    proc = _run(cmd, timeout=timeout)
    if proc.returncode != 0:
        raise ExtractorError(f"yt-dlp probe gagal: {_stderr_tail(proc)}")
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as e:
        raise ExtractorError(f"output JSON yt-dlp tak terbaca: {e}") from e


def download_extracted(url: str, output_dir: str | Path, *, stem: str | None = None,
                       headers: dict | None = None, cookies: str | None = None,
                       executable: str | None = None, format_selector: str = DEFAULT_FORMAT,
                       timeout: int = 900) -> ExtractorResult:
    """Unduh satu media via yt-dlp; kembalikan berkas utama + daftar berkas.

    Template nama memakai judul+id dari extractor; yt-dlp sendiri
    mensanitasi pemisah path pada judul.
    """
    exe = find_tool("yt-dlp", override=executable)
    output_dir = Path(output_dir); output_dir.mkdir(parents=True, exist_ok=True)
    template = str(output_dir / "%(title).180B [%(id)s].%(ext)s")
    cmd = [exe, "--no-warnings", "--no-playlist",
           "-f", format_selector, "--merge-output-format", "mp4",
           "-o", template, "--print", "after_move:filepath"]
    if shutil.which("node"):
        cmd += ["--js-runtimes", "node"]
    cmd += _common_args(url, headers, cookies)
    proc = _run(cmd, timeout=timeout)
    if proc.returncode != 0:
        raise ExtractorError(f"yt-dlp download gagal: {_stderr_tail(proc)}")
    paths = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]
    files = [Path(p) for p in paths if Path(p).exists()]
    if not files:
        raise ExtractorError("yt-dlp selesai tetapi tidak melaporkan berkas hasil")
    main = files[0]
    total = sum(f.stat().st_size for f in files)
    return ExtractorResult(path=main, total_bytes=main.stat().st_size, segments=1,
                           retries=0, partial=False, files=files,
                           note=f"yt-dlp files={len(files)} total={total}")


def download_gallery(url: str, output_dir: str | Path, *, stem: str = "gallery",
                     headers: dict | None = None, cookies: str | None = None,
                     executable: str | None = None, timeout: int = 300,
                     retry: int = 3) -> ExtractorResult:
    """Fallback gallery-dl: daftar URL berkas (`-g`), unduh satu per satu.

    Bila binary gallery-dl tidak terpasang -> ExtractorUnavailable.
    """
    exe = find_tool("gallery-dl", override=executable)
    output_dir = Path(output_dir); output_dir.mkdir(parents=True, exist_ok=True)
    cmd = [exe, "-g"]
    if cookies:
        if not Path(cookies).expanduser().exists():
            raise ExtractorError(f"berkas cookies tidak ditemukan: {cookies}")
        cmd += ["--cookies", str(Path(cookies).expanduser())]
    cmd.append(url)
    proc = _run(cmd, timeout=timeout)
    if proc.returncode != 0:
        raise ExtractorError(f"gallery-dl gagal: {_stderr_tail(proc)}")
    urls = [ln.strip() for ln in (proc.stdout or "").splitlines()
            if ln.strip().startswith(("http://", "https://"))]
    if not urls:
        raise ExtractorError("gallery-dl tidak melaporkan URL berkas apa pun")
    stem = sanitize_filename(stem, "gallery")
    files: list[Path] = []
    retries = 0
    for idx, u in enumerate(urls, start=1):
        body, _final, rr = fetch_bytes(u, headers=headers, timeout=60, retry=retry)
        retries += rr
        name0 = filename_from_url(u, "file")
        ext = Path(name0).suffix.lower() or ".bin"
        dest = output_dir / f"{stem}_{idx:03d}{ext}"
        tmp = dest.with_name(dest.name + ".part")
        tmp.write_bytes(body)
        os.replace(tmp, dest)
        files.append(dest)
    return ExtractorResult(path=files[0], total_bytes=files[0].stat().st_size,
                           segments=len(files), retries=retries, partial=False,
                           files=files, note=f"gallery-dl files={len(files)}")
