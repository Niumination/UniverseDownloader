"""Profil struktur situs untuk penemuan daftar terbaru.

Setiap keluarga situs punya struktur berbeda (HTML listing, API JSON,
playlist yt-dlp, feed). Profil di sini menamai strategi utamanya dan pola
tautan listing sebagai cadangan, sehingga penemuan tetap bekerja ketika
satu metode gagal.

`discover` mencoba berurutan: metode utama profil -> html listing ->
feed -> (untuk host arsip) API Archive.org. Tanpa profil: yt-dlp dulu,
lalu html listing generik untuk tautan media.
"""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit

__all__ = ["SiteProfile", "PROFILES", "GENERIC_MEDIA_RE", "profile_for"]


@dataclass(frozen=True)
class SiteProfile:
    id: str
    label: str
    hosts: tuple[str, ...]
    discover: str = "ytdlp"          # metode utama: ytdlp|html|feed|archive
    listing_re: str | None = None    # pola tautan item pada halaman listing
    note: str = ""

    def matches(self, host: str) -> bool:
        return any(host == h or host.endswith("." + h) for h in self.hosts)


# Pola tautan media untuk scan HTML generik (cadangan terakhir).
GENERIC_MEDIA_RE = (
    r"\.(?:mp4|m4v|mkv|webm|mov|ts|mp3|m4a|aac|ogg|opus|flac|wav|"
    r"m3u8|mpd|jpg|jpeg|png|gif|webp|avif|pdf|epub|zip)(?:[?#]|$)"
)

PROFILES: tuple[SiteProfile, ...] = (
    SiteProfile("archive", "Archive.org", ("archive.org",), discover="archive",
                listing_re=r"/details/[^/?#]+"),
    SiteProfile("wikimedia", "Wikimedia Commons", ("commons.wikimedia.org",),
                discover="ytdlp", listing_re=r"/wiki/File:[^?#]+"),
    SiteProfile("youtube", "YouTube", ("youtube.com", "youtu.be"),
                discover="ytdlp", listing_re=r"/(?:watch\?v=|shorts/|playlist\?list=)"),
    SiteProfile("tencent", "Tencent Video", ("v.qq.com",), discover="ytdlp",
                listing_re=r"/x/(?:page|cover)/[^?#]+"),
    SiteProfile("youku", "Youku", ("youku.com",), discover="ytdlp",
                listing_re=r"/v_show/id_[^?#]+"),
    SiteProfile("iqiyi", "iQiyi", ("iqiyi.com",), discover="ytdlp",
                listing_re=r"/v_[^?#]+"),
    SiteProfile("mango", "Mango TV", ("mgtv.com",), discover="ytdlp",
                listing_re=r"/b/[^?#]+"),
    SiteProfile("pornhub", "Pornhub", ("pornhub.com",), discover="ytdlp",
                listing_re=r"/view_video\.php\?viewkey=[^&#]+"),
    SiteProfile("xvideos", "XVideos", ("xvideos.com",), discover="ytdlp",
                listing_re=r"/video\.?[0-9a-z]+/"),
    SiteProfile("xhamster", "xHamster", ("xhamster.com",), discover="ytdlp",
                listing_re=r"/videos/[a-z0-9-]+-\d+"),
    SiteProfile("xnxx", "XNXX", ("xnxx.com",), discover="ytdlp",
                listing_re=r"/video[0-9a-z]+/"),
    SiteProfile("redtube", "RedTube", ("redtube.com",), discover="ytdlp",
                listing_re=r"/\d{5,}"),
    SiteProfile("missav", "MissAV (JAV)", ("missav.ws",), discover="ytdlp",
                listing_re=r"/[a-z]{2}/[a-z0-9_]+",
                note="Cloudflare memblokir akses otomatis (403/challenge)."),
)

_BY_HOST = {h: p for p in PROFILES for h in p.hosts}


def profile_for(url: str) -> SiteProfile | None:
    host = (urlsplit(url).hostname or "").lower()
    if not host:
        return None
    for known, prof in _BY_HOST.items():
        if host == known or host.endswith("." + known):
            return prof
    return None
