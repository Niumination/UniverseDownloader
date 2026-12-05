"""Klasifikasi sumber unduhan.

FR-02 (normalisasi & validasi skema) + FR-03 (klasifikasi sumber otomatis).
M1 hanya *mengunduh* ``direct-file`` + ``unknown`` (fallback HTTP); kind lain
dideteksi & dilaporkan untuk adapter milestone berikutnya.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from urllib.parse import urlsplit

__all__ = ["SourceKind", "SourceInfo", "classify", "detect_kind_from_url", "ALLOWED_SCHEMES"]


class SourceKind(str, Enum):
    DIRECT_FILE = "direct-file"
    WEB_PAGE = "web-page"
    STREAM_HLS = "stream-hls"
    STREAM_DASH = "stream-dash"
    TORRENT = "torrent"
    MAGNET = "magnet"
    FTP = "ftp"
    SFTP = "sftp"
    CLOUD = "cloud"
    GIT = "git"
    FEED = "feed"
    UNKNOWN = "unknown"


@dataclass
class SourceInfo:
    url: str
    kind: SourceKind
    scheme: str
    host: str
    filename: str | None = None


# Skema yang diterima. Semua skema lain DITOLAK (mis. javascript:, file:, data:
# kecuali eksplisit di masa depan) untuk mencegah akses berbahaya.
ALLOWED_SCHEMES = {"http", "https", "ftp", "ftps", "sftp", "magnet", "torrent"}

_VIDEO_EXTS = {".mp4", ".webm", ".mkv", ".mov", ".avi", ".flv", ".m4v", ".mpg", ".mpeg", ".ts"}
_AUDIO_EXTS = {".mp3", ".m4a", ".aac", ".ogg", ".opus", ".flac", ".wav"}
_STREAM_HLS_EXTS = {".m3u8"}
_STREAM_DASH_EXTS = {".mpd"}
_TORRENT_EXTS = {".torrent"}
_HTML_EXTS = {".html", ".htm", ".php", ".asp", ".aspx", ".jsp"}
_FEED_EXTS = {".rss", ".atom"}
# Host repo persis (bukan substring di mana pun dalam URL).
_GIT_HOSTS = {"github.com", "gitlab.com", "bitbucket.org"}

_HLS_TYPES = {"application/x-mpegurl", "application/vnd.apple.mpegurl",
              "audio/mpegurl", "audio/x-mpegurl", "application/mpegurl"}
_DASH_TYPES = {"application/dash+xml"}
_HTML_TYPES = {"text/html", "application/xhtml+xml"}
_FEED_TYPES = {"application/rss+xml", "application/atom+xml", "application/feed+json"}
_TORRENT_TYPES = {"application/x-bittorrent"}


def _ext(url: str) -> str:
    path = urlsplit(url).path
    name = path.rsplit("/", 1)[-1]
    if "." in name:
        return "." + name.rsplit(".", 1)[-1].lower()
    return ""


def validate_scheme(url: str) -> str:
    """Kembalikan skema ternormalisasi; tolak skema tak diizinkan."""
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    if scheme == "magnet":
        return scheme
    if scheme not in ALLOWED_SCHEMES:
        raise ValueError(f"skema tidak diizinkan: {scheme!r} pada {url!r}")
    return scheme


def detect_kind_from_url(url: str) -> SourceKind:
    """Klasifikasi awal hanya dari URL (sebelum melihat header/body)."""
    u = url.strip()
    low = u.lower()
    if low.startswith("magnet:"):
        return SourceKind.MAGNET
    scheme = urlsplit(u).scheme.lower()
    if scheme in {"ftp", "ftps"}:
        return SourceKind.FTP
    if scheme == "sftp":
        return SourceKind.SFTP
    ext = _ext(u)
    if ext in _STREAM_HLS_EXTS:
        return SourceKind.STREAM_HLS
    if ext in _STREAM_DASH_EXTS:
        return SourceKind.STREAM_DASH
    if ext in _TORRENT_EXTS:
        return SourceKind.TORRENT
    # Repo git: host persis github/gitlab/bitbucket, atau path berakhiran
    # `.git`. Substring ".git" di mana pun dalam URL TIDAK cukup — itu
    # keliru menandai `raw.githubusercontent.com` (permulaan ".github...")
    # dan `githubusercontent` sebagai repo, padahal itu file langsung.
    _parts = urlsplit(u)
    _host = (_parts.hostname or "").lower()
    _path = _parts.path.lower()
    if _host in _GIT_HOSTS or _path.endswith(".git"):
        return SourceKind.GIT
    if ext in _FEED_EXTS:
        return SourceKind.FEED
    if any(k in low for k in ("dropbox.com", "drive.google.com", "onedrive", "1drv.ms", "mega.nz")):
        return SourceKind.CLOUD
    if ext in _HTML_EXTS or ext == "":
        return SourceKind.WEB_PAGE
    return SourceKind.DIRECT_FILE


def classify(
    url: str,
    *,
    content_type: str | None = None,
    content_disposition: str | None = None,
    accept_ranges: bool | None = None,
    body_sample: bytes | None = None,
) -> SourceKind:
    """Klasifikasi akhir memakai header/body bila ada."""
    url_kind = detect_kind_from_url(url)
    ct = (content_type or "").split(";", 1)[0].strip().lower()

    if ct in _HLS_TYPES:
        return SourceKind.STREAM_HLS
    if ct in _DASH_TYPES:
        return SourceKind.STREAM_DASH
    if ct in _TORRENT_TYPES:
        return SourceKind.TORRENT
    if ct in _HTML_TYPES:
        # Halaman HTML bisa menyembunyikan stream; sniffing di milestone
        # berikutnya. Bila URL eksplisit stream/torrent, pertahankan.
        if url_kind in (SourceKind.STREAM_HLS, SourceKind.STREAM_DASH, SourceKind.TORRENT):
            return url_kind
        if body_sample and _looks_like_hls(body_sample):
            return SourceKind.STREAM_HLS
        if body_sample and _looks_like_dash(body_sample):
            return SourceKind.STREAM_DASH
        return SourceKind.WEB_PAGE
    if ct in _FEED_TYPES:
        return SourceKind.FEED
    if body_sample and _looks_like_hls(body_sample):
        return SourceKind.STREAM_HLS
    if body_sample and _looks_like_dash(body_sample):
        return SourceKind.STREAM_DASH
    if ct.startswith("video/") or ct.startswith("audio/"):
        return SourceKind.DIRECT_FILE
    if ct.startswith("text/html"):
        return SourceKind.WEB_PAGE
    if ct.startswith("text/"):
        # text/plain, text/csv, dst. pada URL tanpa ekstensi (mis. berkas
        # LICENSE di raw host) adalah berkas langsung, bukan halaman web
        # dan bukan "unknown". HTML sudah ditangani tepat di atas.
        return SourceKind.DIRECT_FILE

    # Bila URL punya petunjuk kuat, pakai itu; else fallback.
    if url_kind in (SourceKind.STREAM_HLS, SourceKind.STREAM_DASH, SourceKind.TORRENT,
                    SourceKind.MAGNET, SourceKind.FTP, SourceKind.SFTP, SourceKind.CLOUD,
                    SourceKind.GIT, SourceKind.FEED):
        return url_kind
    if url_kind == SourceKind.WEB_PAGE and not ct:
        return SourceKind.WEB_PAGE
    if url_kind == SourceKind.DIRECT_FILE:
        return SourceKind.DIRECT_FILE
    if _is_binary_type(ct) or _has_file_ext(url):
        return SourceKind.DIRECT_FILE
    return SourceKind.UNKNOWN


def _is_binary_type(ct: str) -> bool:
    return ct.startswith(("application/", "image/", "font/", "video/", "audio/")) and ct not in _HTML_TYPES


def _has_file_ext(url: str) -> bool:
    return bool(_ext(url)) and _ext(url) not in _HTML_EXTS


def _looks_like_hls(body: bytes) -> bool:
    return body.lstrip().startswith(b"#EXTM3U")


def _looks_like_dash(body: bytes) -> bool:
    head = body.lstrip()[:512].lower()
    return b"<mpd" in head


# Sumber yang dikenali tapi BELUM diunduh (adapter milestone berikutnya).
# HLS/DASH/FTP/FEED + scan halaman kini ditangani di download.py (M2).
NOT_YET_DOWNLOADABLE = {
    SourceKind.TORRENT, SourceKind.MAGNET,
    SourceKind.SFTP, SourceKind.CLOUD, SourceKind.GIT,
}

_WS = re.compile(r"\s+")
