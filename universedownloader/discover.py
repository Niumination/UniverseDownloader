"""Penemuan daftar terbaru per sumber (rilis terbaru / sehari sebelumnya).

Tiga mekanisme, satu bentuk keluaran:

- ``feed``    : RSS/Atom -> entri terbaru (enclosure/tautan).
- ``archive`` : Archive.org advancedsearch, urut ``addeddate desc``.
- ``ytdlp``   : daftar/playlist/channel apa pun yang didukung yt-dlp
                (``--flat-playlist``), termasuk situs dewasa & drama.

Semua mengembalikan ``DiscoverItem`` dan dibatasi 10-20 item secara
default. Tanpa jaringan item kosong/kesalahan dilaporkan apa adanya.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from urllib.parse import urlencode, urljoin

from .streams import fetch_text

__all__ = ["DiscoverItem", "discover", "discover_feed", "discover_archive",
           "discover_ytdlp", "detect_method"]

DEFAULT_LIMIT = 20
MAX_LIMIT = 50


@dataclass
class DiscoverItem:
    title: str
    url: str
    source: str
    thumbnail: str | None = None
    duration: float | None = None
    date: str | None = None
    extra: dict = field(default_factory=dict)

    def to_json(self) -> dict:
        return {"title": self.title, "url": self.url, "source": self.source,
                "thumbnail": self.thumbnail, "duration": self.duration,
                "date": self.date, **({"extra": self.extra} if self.extra else {})}


def _limit(limit: int) -> int:
    return max(1, min(int(limit), MAX_LIMIT))


# ------------------------------------------------------------------ feed
def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _text(el, name: str) -> str | None:
    for child in el:
        if _local(child.tag) == name and (child.text or "").strip():
            return child.text.strip()
    return None


def _first_attr(el, names: tuple[str, ...], attrs: tuple[str, ...]) -> str | None:
    for child in el:
        if _local(child.tag) in names:
            for a in attrs:
                v = child.get(a)
                if v:
                    return v.strip()
    return None


def discover_feed(url: str, limit: int = DEFAULT_LIMIT) -> list[DiscoverItem]:
    text, final, _ = fetch_text(url, timeout=25, retry=1)
    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        raise ValueError(f"bukan XML feed yang valid: {e}") from e
    entries = [el for el in root.iter() if _local(el.tag) in ("item", "entry")]
    items: list[DiscoverItem] = []
    for el in entries[: _limit(limit)]:
        title = _text(el, "title") or "(tanpa judul)"
        link = _text(el, "link")
        if not link:
            link = _first_attr(el, ("link",), ("href",))
        enclosure = _first_attr(el, ("enclosure",), ("url",))
        thumb = (_first_attr(el, ("thumbnail", "image"), ("url",))
                 or _first_attr(el, ("content",), ("url",)))
        date = _text(el, "pubDate") or _text(el, "published") or _text(el, "updated")
        target = enclosure or link
        if not target:
            continue
        items.append(DiscoverItem(
            title=title, url=urljoin(final, target), source="feed",
            thumbnail=thumb and urljoin(final, thumb), date=date,
            extra={"halaman": urljoin(final, link)} if link else {},
        ))
    return items


# --------------------------------------------------------------- archive
_ARCHIVE_API = "https://archive.org/advancedsearch.php"


def discover_archive(query: str = "mediatype:(movies)", limit: int = DEFAULT_LIMIT,
                     *, sort: str = "addeddate desc") -> list[DiscoverItem]:
    params = {
        "q": query, "rows": str(_limit(limit)), "output": "json",
        "sort[]": sort, "fl[]": ["identifier", "title", "addeddate", "mediatype"],
    }
    url = _ARCHIVE_API + "?" + urlencode(params, doseq=True)
    text, _, _ = fetch_text(url, timeout=25, retry=1)
    try:
        docs = json.loads(text)["response"]["docs"]
    except (json.JSONDecodeError, KeyError) as e:
        raise ValueError(f"respons Archive.org tak terduga: {e}") from e
    items = []
    for d in docs:
        ident = d.get("identifier")
        if not ident:
            continue
        items.append(DiscoverItem(
            title=d.get("title") or ident,
            url=f"https://archive.org/details/{ident}",
            source="archive",
            date=d.get("addeddate"),
            extra={"mediatype": d.get("mediatype", "")},
        ))
    return items


# ----------------------------------------------------------------- ytdlp
def _ytdlp_exe() -> str:
    exe = shutil.which("yt-dlp")
    if not exe:
        raise RuntimeError("yt-dlp tidak terpasang di mesin ini")
    return exe


def _entry_url(entry: dict, base: str) -> str | None:
    for key in ("webpage_url", "url"):
        v = entry.get(key)
        if isinstance(v, str) and v.startswith(("http://", "https://")):
            return v
    vid = entry.get("id")
    ie = (entry.get("ie_key") or entry.get("extractor_key") or "").lower()
    if vid and "youtube" in ie:
        return f"https://www.youtube.com/watch?v={vid}"
    v = entry.get("url")
    if isinstance(v, str) and v:
        return urljoin(base, v)
    return None


def discover_ytdlp(url: str, limit: int = DEFAULT_LIMIT) -> list[DiscoverItem]:
    n = _limit(limit)
    cmd = [_ytdlp_exe(), "-J", "--flat-playlist", "--no-warnings",
           "--playlist-end", str(n), url]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    except subprocess.TimeoutExpired as e:
        raise RuntimeError("yt-dlp melebihi 90 dtk") from e
    if proc.returncode != 0:
        tail = (proc.stderr or "").strip().splitlines()[-1:] or [""]
        raise RuntimeError(f"yt-dlp gagal: {tail[0][:300]}")
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as e:
        raise RuntimeError(f"output yt-dlp tak terbaca: {e}") from e
    entries = data.get("entries") if data.get("_type") == "playlist" else [data]
    items: list[DiscoverItem] = []
    for e in (entries or [])[:n]:
        if not isinstance(e, dict):
            continue
        target = _entry_url(e, url)
        if not target:
            continue
        date = None
        if e.get("timestamp"):
            date = time.strftime("%Y-%m-%d", time.gmtime(e["timestamp"]))
        elif e.get("upload_date"):
            date = e["upload_date"]
        items.append(DiscoverItem(
            title=e.get("title") or target,
            url=target, source="ytdlp",
            thumbnail=e.get("thumbnail"),
            duration=e.get("duration"),
            date=date,
            extra={"extractor": e.get("extractor_key") or e.get("ie_key") or ""},
        ))
    return items


# ---------------------------------------------------------------- dispatch
def detect_method(url: str) -> str:
    low = url.lower()
    if "archive.org" in low:
        return "archive"
    if low.endswith((".rss", ".atom", ".xml")) or "/feed" in low or "feeds." in low:
        return "feed"
    return "ytdlp"


def discover(url: str, limit: int = DEFAULT_LIMIT, *, method: str | None = None,
             query: str | None = None) -> list[DiscoverItem]:
    """Temukan item terbaru dari satu sumber."""
    method = method or detect_method(url)
    if method == "archive":
        return discover_archive(query or "mediatype:(movies)", limit)
    if method == "feed":
        return discover_feed(url, limit)
    return discover_ytdlp(url, limit)
