"""Registry sumber & mode unduhan (kategori yang tampil di GUI).

Mode menentukan strategi unduhan (mis. paksa extractor, matikan extractor,
mode dewasa); sumber menamai situs/layanan yang sudah dipetakan beserta
contoh URL dan status uji. Daftar bisa diperluas tanpa mengubah kode lewat
berkas JSON: ``<output>/.universedownloader/sources.json`` dengan bentuk
``{"modes": {...}, "sources": [...]}``.
"""
from __future__ import annotations

import json
from pathlib import Path

__all__ = [
    "MODES", "SOURCES", "CATEGORIES", "list_modes", "list_sources",
    "list_categories", "mode_options", "load_custom", "registry_json",
]

# mode -> opsi engine + catatan. use_extractor: True=paksa yt-dlp dulu,
# False=matikan fallback, None=auto.
MODES: dict[str, dict] = {
    "auto": {"label": "Auto", "use_extractor": None,
             "note": "klasifikasi URL/probe menentukan jalurnya."},
    "langsung": {"label": "Tautan langsung", "use_extractor": False,
                 "note": "HTTP/FTP direct-file, resume + multi-koneksi."},
    "video": {"label": "Video / streaming", "use_extractor": True,
              "note": "yt-dlp didahulukan; HLS/DASH tetap ditangani native."},
    "arsip": {"label": "Arsip", "use_extractor": True,
              "note": "koleksi arsip (Archive.org dll) lewat extractor."},
    "galeri": {"label": "Galeri", "use_extractor": False,
               "note": "halaman galeri: scan markup dulu, gallery-dl fallback."},
    "feed": {"label": "Feed / podcast", "use_extractor": None,
             "note": "enclosure RSS/Atom diunduh sebagai tautan langsung."},
    "git": {"label": "Repo git", "use_extractor": None,
            "note": "git clone --depth 1 / pull --ff-only."},
    "torrent": {"label": "Torrent / magnet", "use_extractor": None,
                "note": "metadata dibaca sendiri; unduh butuh engine."},
    "cloud": {"label": "Cloud", "use_extractor": None,
              "note": "tautan langsung provider atau extractor."},
    "jaringan": {"label": "FTP / SFTP", "use_extractor": None,
                 "note": "adapter FTP/FTPS dan sftp://."},
    "dewasa": {"label": "Dewasa (bebas unduh)", "use_extractor": True,
               "note": "situs dewasa yang didukung yt-dlp; usia 18+, hanya konten legal."},
}

# kategori tampil di GUI
CATEGORIES: list[dict] = [
    {"id": "umum", "label": "Umum"},
    {"id": "video", "label": "Video / stream"},
    {"id": "arsip", "label": "Arsip"},
    {"id": "galeri", "label": "Galeri"},
    {"id": "feed", "label": "Feed / podcast"},
    {"id": "torrent", "label": "Torrent"},
    {"id": "cloud", "label": "Cloud"},
    {"id": "dev", "label": "Dev / git"},
    {"id": "jaringan", "label": "FTP / SFTP"},
    {"id": "dewasa", "label": "Dewasa"},
    {"id": "drama", "label": "Drama / AI"},
]


def _src(id: str, label: str, category: str, mode: str, example: str = "",
         hosts: tuple[str, ...] = (), note: str = "", status: str = "belum") -> dict:
    return {"id": id, "label": label, "category": category, "mode": mode,
            "example": example, "hosts": list(hosts), "note": note,
            "status": status}


SOURCES: list[dict] = [
    # umum / langsung
    _src("direct", "Tautan langsung (file apa pun)", "umum", "langsung",
         "https://example.com/file.bin", note="HTTP/HTTPS resume + multi-koneksi.", status="teruji"),
    _src("webpage", "Halaman web biasa", "umum", "auto",
         note="scan markup untuk stream/file eksplisit."),
    _src("unknown", "Tidak dikenal (fallback HTTP)", "umum", "auto",
         note="probe menentukan; fallback ke unduhan langsung."),
    # video / stream
    _src("hls", "HLS (.m3u8)", "video", "video",
         "https://devstreaming-cdn.apple.com/videos/streaming/examples/bipbop_4x3/bipbop_4x3_variant.m3u8",
         note="segmen digabung; mux ffmpeg bila ada.", status="teruji"),
    _src("dash", "DASH (.mpd)", "video", "video", note="video+audio, mux ffmpeg.", status="teruji"),
    _src("youtube", "YouTube (yt-dlp)", "video", "video",
         "https://www.youtube.com/watch?v=aqz-KE-bpKQ", hosts=("youtube.com", "youtu.be")),
    _src("wikimedia", "Wikimedia Commons", "arsip", "video",
         "https://commons.wikimedia.org/wiki/File:Big_Buck_Bunny_4K.webm",
         hosts=("commons.wikimedia.org",), status="teruji"),
    _src("archive", "Archive.org", "arsip", "arsip",
         "https://archive.org/details/BigBuckBunny_124", hosts=("archive.org",), status="teruji"),
    _src("gallery", "Galeri (gallery-dl)", "galeri", "galeri",
         note="fallback otomatis untuk halaman galeri."),
    # feed
    _src("feed", "Feed RSS / Atom", "feed", "feed",
         note="enclosure pertama diunduh."),
    _src("podcast", "Podcast (enclosure audio)", "feed", "feed",
         "https://feeds.simplecast.com/54nAGcIl"),
    # torrent / cloud / dev / jaringan
    _src("torrent", "Torrent / Magnet", "torrent", "torrent",
         "magnet:?xt=urn:btih:…", note="butuh engine aria2c/transmission/webtorrent."),
    _src("cloud", "Cloud (Drive/Dropbox/OneDrive/…)", "cloud", "cloud",
         "https://drive.google.com/file/d/…", note="Mega butuh klien khusus."),
    _src("git", "Repo git", "dev", "git",
         "https://github.com/octocat/Hello-World", hosts=("github.com", "gitlab.com", "bitbucket.org"),
         status="teruji"),
    _src("ftp", "FTP / FTPS", "jaringan", "jaringan", "ftp://host/file.bin"),
    _src("sftp", "SFTP", "jaringan", "jaringan", "sftp://user@host/file.bin",
         note="paramiko opsional; host key wajib terverifikasi."),
    # dewasa
    _src("adult-generic", "Situs dewasa (dukungan yt-dlp)", "dewasa", "dewasa",
         note="18+; hanya konten legal dan bebas unduh."),
    _src("missav", "MissAV (JAV)", "dewasa", "dewasa",
         "https://missav.ws/ja/new", hosts=("missav.ws",),
         note="Cloudflare memblokir akses otomatis (403/challenge); butuh sesi browser manusia.",
         status="terbatas"),
    _src("pornhub", "Pornhub", "dewasa", "dewasa", hosts=("pornhub.com",), status="terbatas"),
    _src("xvideos", "XVideos", "dewasa", "dewasa", hosts=("xvideos.com",), status="terbatas",
         note="probe live lolos 12 Des; unduhan penuh belum diuji."),
    _src("xhamster", "xHamster", "dewasa", "dewasa", hosts=("xhamster.com",), status="terbatas"),
    _src("xnxx", "XNXX", "dewasa", "dewasa", hosts=("xnxx.com",), status="terbatas"),
    _src("redtube", "RedTube", "dewasa", "dewasa", hosts=("redtube.com",), status="terbatas"),
    # drama
    _src("drama-ai", "Drama AI / sub Indo", "drama", "video",
         note="situs drama AI dipetakan bertahap; butuh uji live per situs."),
    _src("drama-cn", "Drama China (Tencent/Youku/iQiyi)", "drama", "video",
         "https://v.qq.com/x/page/q326831cny0.html", hosts=("v.qq.com", "youku.com", "iqiyi.com"),
         note="probe Tencent lolos 12 Des; unduhan penuh belum diuji.", status="terbatas"),
]


# Preset "terbaru" untuk GUI/CLI: daftar rilisan terakhir per sumber.
DISCOVER: list[dict] = [
    {"id": "archive-baru", "label": "Archive.org — film terbaru", "method": "archive",
     "url": "https://archive.org", "query": "mediatype:(movies)", "category": "arsip"},
    {"id": "archive-audio", "label": "Archive.org — audio terbaru", "method": "archive",
     "url": "https://archive.org", "query": "mediatype:(audio)", "category": "arsip"},
    {"id": "feed-podcast", "label": "Podcast (feed)", "method": "feed",
     "url": "https://feeds.simplecast.com/54nAGcIl", "category": "feed"},
    {"id": "youtube-cari", "label": "YouTube — pencarian teratas", "method": "auto",
     "url": "ytsearch20:berita hari ini", "category": "video",
     "note": "trending YouTube tidak lagi bisa dienumerasi; gunakan channel/playlist untuk terbaru."},
    {"id": "youtube-channel", "label": "YouTube — channel (unggahan terbaru)", "method": "auto",
     "url": "https://www.youtube.com/@YouTube/videos", "category": "video"},
    {"id": "dewasa-channel", "label": "Dewasa — channel/model", "method": "auto",
     "url": "", "category": "dewasa",
     "note": "tempel URL channel/model/halaman situs dewasa yang didukung yt-dlp."},
    {"id": "drama-channel", "label": "Drama — daftar/serial", "method": "auto",
     "url": "", "category": "drama",
     "note": "tempel URL daftar/serial drama; 10-20 episode terbaru ditampilkan."},
]


def list_discover() -> list[dict]:
    return [dict(d) for d in DISCOVER]


def load_custom(path: str | Path | None) -> dict:
    """Baca registry tambahan pengguna (opsional)."""
    if not path:
        return {}
    p = Path(path)
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _merged(custom_path: str | Path | None = None) -> tuple[dict, list[dict]]:
    custom = load_custom(custom_path)
    modes = dict(MODES)
    for k, v in (custom.get("modes") or {}).items():
        if isinstance(v, dict):
            modes[k] = {**modes.get(k, {}), **v}
    sources = list(SOURCES)
    seen = {s["id"] for s in sources}
    for s in (custom.get("sources") or []):
        if isinstance(s, dict) and s.get("id") and s["id"] not in seen:
            sources.append({**{k: "" for k in ("example", "note", "mode", "category")}, **s})
            seen.add(s["id"])
    return modes, sources


def list_modes(custom_path: str | Path | None = None) -> list[dict]:
    modes, _ = _merged(custom_path)
    return [{"id": k, **v} for k, v in modes.items()]


def list_sources(custom_path: str | Path | None = None,
                 category: str | None = None) -> list[dict]:
    _, sources = _merged(custom_path)
    if category:
        sources = [s for s in sources if s.get("category") == category]
    return sources


def list_categories(custom_path: str | Path | None = None) -> list[dict]:
    _, sources = _merged(custom_path)
    used = {s.get("category") for s in sources}
    cats = [c for c in CATEGORIES if c["id"] in used]
    known = {c["id"] for c in cats}
    for s in sources:
        cid = s.get("category")
        if cid and cid not in known:
            cats.append({"id": cid, "label": cid})
            known.add(cid)
    return cats


def mode_options(mode: str | None, custom_path: str | Path | None = None) -> dict:
    """Opsi engine untuk satu mode; mode tak dikenal -> auto."""
    modes, _ = _merged(custom_path)
    m = modes.get(mode or "auto") or modes["auto"]
    return {"use_extractor": m.get("use_extractor"),
            "label": m.get("label", mode or "auto"),
            "note": m.get("note", "")}


def registry_json(custom_path: str | Path | None = None) -> dict:
    return {
        "modes": list_modes(custom_path),
        "sources": list_sources(custom_path),
        "categories": list_categories(custom_path),
        "discover": list_discover(),
    }
