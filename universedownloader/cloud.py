"""Adapter sumber cloud (FR-03 `cloud`).

Provider dikenali dari host, lalu URL dinormalisasi ke tautan langsung
bila provider mendukungnya (Dropbox, OneDrive, Google Drive). Bila
normalisasi tidak cukup (halaman unduh antar), jalur extractor yt-dlp
dipakai. Provider yang butuh klien khusus (Mega) dilaporkan eksplisit,
bukan ditebak.
"""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit, urlunsplit

__all__ = [
    "CloudProvider", "detect_cloud_provider", "normalize_cloud_url",
    "download_cloud",
]

# host -> provider. Dicocokkan sebagai akhiran domain (bukan substring).
_PROVIDERS: dict[str, str] = {
    "drive.google.com": "google-drive",
    "docs.google.com": "google-drive",
    "dropbox.com": "dropbox",
    "www.dropbox.com": "dropbox",
    "dl.dropboxusercontent.com": "dropbox",
    "1drv.ms": "onedrive",
    "onedrive.live.com": "onedrive",
    "mega.nz": "mega",
    "mega.co.nz": "mega",
    "mediafire.com": "mediafire",
    "www.mediafire.com": "mediafire",
    "pixeldrain.com": "pixeldrain",
    "gofile.io": "gofile",
    "terabox.com": "terabox",
    "www.terabox.com": "terabox",
}

# Provider yang tidak bisa ditangani tanpa klien khusus.
_NEEDS_CLIENT = {
    "mega": "Mega butuh klien khusus (megatools/`mega.py`); pasang lalu ulangi, "
            "atau unduh manual dari browser.",
}


class CloudProvider(str):
    """Nama provider cloud (str tipis agar mudah di-JSON-kan)."""


def detect_cloud_provider(url: str) -> str | None:
    host = (urlsplit(url).hostname or "").lower()
    if not host:
        return None
    for known, provider in _PROVIDERS.items():
        if host == known or host.endswith("." + known):
            return provider
    return None


def _gdrive_id(url: str) -> str | None:
    parts = urlsplit(url)
    qs = parse_qs(parts.query)
    if "id" in qs:
        return qs["id"][0]
    m = re.search(r"/file/d/([\w-]{10,})", parts.path) or re.search(r"/d/([\w-]{10,})", parts.path)
    return m.group(1) if m else None


def normalize_cloud_url(url: str) -> str | None:
    """Tautan langsung bila provider mendukung; None bila tidak bisa."""
    provider = detect_cloud_provider(url)
    parts = urlsplit(url)
    if provider == "google-drive":
        fid = _gdrive_id(url)
        if not fid:
            return None
        return f"https://drive.google.com/uc?export=download&id={fid}"
    if provider == "dropbox":
        qs = parse_qs(parts.query)
        if qs.get("dl") == ["1"]:
            return url
        q = "dl=1"
        return urlunsplit((parts.scheme, parts.netloc, parts.path, q, parts.fragment))
    if provider == "onedrive":
        if "download" in parse_qs(parts.query) or parts.path.rstrip("/").endswith("/download"):
            return url
        sep = "&" if parts.query else "?"
        return url + sep + "download=1"
    return None


def download_cloud(url: str, output_dir: str | Path, **kw):
    """Unduh URL cloud lewat tautan langsung atau extractor yt-dlp.

    Argumen sisa diteruskan ke engine HTTP (`download`) atau extractor.
    """
    provider = detect_cloud_provider(url)
    if provider is None:
        provider = "unknown"
    if provider in _NEEDS_CLIENT:
        from .download import UnsupportedSource
        raise UnsupportedSource(f"cloud '{provider}': {_NEEDS_CLIENT[provider]}")

    from .download import download
    direct = normalize_cloud_url(url)
    if direct and direct != url:
        try:
            return download(direct, output_dir=output_dir, **kw)
        except Exception:
            # Tautan langsung ditolak (mis. halaman scan-virus Google Drive):
            # coba extractor sebelum menyerah.
            pass

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    from .extractor import ExtractorError, ExtractorUnavailable, download_extracted
    try:
        return download_extracted(url, output_dir, headers=kw.get("headers"),
                                  cookies=kw.get("cookies"),
                                  executable=kw.get("extractor_path"))
    except (ExtractorUnavailable, ExtractorError) as e:
        from .download import UnsupportedSource
        raise UnsupportedSource(
            f"cloud '{provider}': tautan langsung tidak tersedia dan extractor gagal: {e}"
        ) from e
