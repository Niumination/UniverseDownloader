"""Penemuan daftar terbaru: parsing feed/archive/yt-dlp dengan data palsu (tanpa jaringan)."""
from __future__ import annotations

import json

import pytest

import universedownloader.discover as disc

RSS = """<?xml version="1.0"?>
<rss version="2.0"><channel><title>Uji</title>
  <item><title>Ep 1</title><link>https://situs/ep-1</link>
    <enclosure url="https://cdn/ep-1.mp3" type="audio/mpeg"/>
    <pubDate>Mon, 01 Dec 2026 10:00:00 GMT</pubDate></item>
  <item><title>Ep 2</title><link>https://situs/ep-2</link>
    <pubDate>Tue, 02 Dec 2026 10:00:00 GMT</pubDate></item>
  <item><title>Ep 3</title><link>https://situs/ep-3</link></item>
</channel></rss>"""


def test_detect_method():
    assert disc.detect_method("https://archive.org/details/x") == "archive"
    assert disc.detect_method("https://contoh/podcast.rss") == "feed"
    assert disc.detect_method("https://www.youtube.com/@x/videos") == "ytdlp"


def test_discover_feed(monkeypatch):
    monkeypatch.setattr(disc, "fetch_text",
                        lambda url, **kw: (RSS, url, 0))
    items = disc.discover_feed("https://situs/feed", limit=2)
    assert [i.title for i in items] == ["Ep 1", "Ep 2"]
    assert items[0].url == "https://cdn/ep-1.mp3"   # enclosure menang
    assert items[1].url == "https://situs/ep-2"
    assert items[0].date.startswith("Mon")


def test_discover_feed_rejects_non_xml(monkeypatch):
    monkeypatch.setattr(disc, "fetch_text", lambda url, **kw: ("bukan xml", url, 0))
    with pytest.raises(ValueError):
        disc.discover_feed("https://situs/feed")


def test_discover_archive(monkeypatch):
    payload = {"response": {"docs": [
        {"identifier": "abc", "title": "Film A", "addeddate": "2026-12-11T00:00:00Z",
         "mediatype": "movies"},
        {"identifier": "def", "title": "Film B", "addeddate": "2026-12-10T00:00:00Z",
         "mediatype": "movies"},
    ]}}
    monkeypatch.setattr(disc, "fetch_text", lambda url, **kw: (json.dumps(payload), url, 0))
    items = disc.discover_archive("mediatype:(movies)", limit=20)
    assert [i.url for i in items] == ["https://archive.org/details/abc",
                                      "https://archive.org/details/def"]
    assert items[0].date.startswith("2026-12-11")


class _Proc:
    def __init__(self, stdout: str, returncode: int = 0, stderr: str = ""):
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


def test_discover_ytdlp_playlist(monkeypatch):
    data = {"_type": "playlist", "entries": [
        {"id": "aaa", "title": "Video A", "url": "https://www.youtube.com/watch?v=aaa",
         "thumbnail": "https://t/a.jpg", "duration": 61, "timestamp": 1797000000},
        {"id": "bbb", "title": "Video B", "url": "https://www.youtube.com/watch?v=bbb"},
        {"id": "ccc", "title": "Video C", "url": "https://www.youtube.com/watch?v=ccc"},
    ]}
    monkeypatch.setattr(disc, "_ytdlp_exe", lambda: "yt-dlp")
    monkeypatch.setattr(disc.subprocess, "run",
                        lambda cmd, **kw: _Proc(json.dumps(data)))
    items = disc.discover_ytdlp("https://www.youtube.com/@x/videos", limit=2)
    assert [i.title for i in items] == ["Video A", "Video B"]
    assert items[0].duration == 61
    assert items[0].date


def test_discover_ytdlp_single_video(monkeypatch):
    data = {"_type": "video", "webpage_url": "https://situs/v/1", "title": "Satu"}
    monkeypatch.setattr(disc, "_ytdlp_exe", lambda: "yt-dlp")
    monkeypatch.setattr(disc.subprocess, "run", lambda cmd, **kw: _Proc(json.dumps(data)))
    items = disc.discover_ytdlp("https://situs/v/1")
    assert len(items) == 1 and items[0].url == "https://situs/v/1"


def test_discover_ytdlp_failure(monkeypatch):
    monkeypatch.setattr(disc, "_ytdlp_exe", lambda: "yt-dlp")
    monkeypatch.setattr(disc.subprocess, "run",
                        lambda cmd, **kw: _Proc("", 1, "ERROR: gagal total"))
    with pytest.raises(RuntimeError):
        disc.discover_ytdlp("https://situs/x")


def test_discover_dispatch(monkeypatch):
    calls = {}
    item = disc.DiscoverItem(title="x", url="https://x/1", source="uji")

    def rec(name):
        def fn(*a, **kw):
            calls[name] = a
            return [item]
        return fn

    for name in ("discover_feed", "discover_archive", "discover_ytdlp", "discover_html"):
        monkeypatch.setattr(disc, name, rec(name))
    disc.discover("https://contoh/feed.rss")
    disc.discover("https://archive.org/details/x", query="q")
    disc.discover("https://youtube.com/watch?v=1", method="ytdlp")
    assert "discover_feed" in calls
    assert "discover_archive" in calls
    assert "discover_ytdlp" in calls


# ------------------------------------------------------- profil & html
HTML_LISTING = """<html><body>
  <a href="/wiki/File:Satu.ogg">Satu</a>
  <a href="/wiki/File:Dua.ogg">Dua</a>
  <a href="/wiki/File:Satu.ogg">Satu lagi</a>
  <a href="/lain">Bukan media</a>
</body></html>"""


def test_profile_for():
    from universedownloader.sites import profile_for
    assert profile_for("https://commons.wikimedia.org/wiki/File:X").id == "wikimedia"
    assert profile_for("https://www.pornhub.com/view_video.php?viewkey=x").id == "pornhub"
    assert profile_for("https://v.qq.com/x/page/q.html").id == "tencent"
    assert profile_for("https://contoh.example/x") is None


def test_discover_html_listing(monkeypatch):
    monkeypatch.setattr(
        disc, "fetch_text",
        lambda url, **kw: (HTML_LISTING, "https://commons.wikimedia.org/wiki/Category:Uji", 0))
    items = disc.discover_html("https://commons.wikimedia.org/wiki/Category:Uji",
                               limit=5, pattern=r"/wiki/File:[^?#]+")
    assert [i.title for i in items] == ["Satu", "Dua"]
    assert items[0].url == "https://commons.wikimedia.org/wiki/File:Satu.ogg"
    assert items[0].source == "html"


def test_discover_html_rejects_page_without_items(monkeypatch):
    monkeypatch.setattr(disc, "fetch_text", lambda url, **kw: ("<p>kosong</p>", url, 0))
    with pytest.raises(ValueError):
        disc.discover_html("https://contoh/halaman")


def test_discover_falls_back_to_html(monkeypatch):
    monkeypatch.setattr(disc, "discover_ytdlp",
                        lambda url, limit: (_ for _ in ()).throw(RuntimeError("yt-dlp gagal")))
    monkeypatch.setattr(
        disc, "discover_html",
        lambda url, limit, pattern=None: [
            disc.DiscoverItem(title="T", url="https://x/1", source="html")])
    items = disc.discover("https://www.pornhub.com/model/x")
    assert items[0].extra.get("metode") == "html"


def test_discover_feed_first_for_feed_url(monkeypatch):
    calls = []
    monkeypatch.setattr(
        disc, "discover_feed",
        lambda url, limit: calls.append("feed") or [
            disc.DiscoverItem(title="F", url="https://x/f", source="feed")])
    monkeypatch.setattr(disc, "discover_ytdlp", lambda url, limit: calls.append("ytdlp") or [])
    disc.discover("https://contoh/podcast.rss")
    assert calls[0] == "feed"


def test_discover_all_methods_fail(monkeypatch):
    def boom(*a, **kw):
        raise RuntimeError("gagal")
    for name in ("discover_ytdlp", "discover_html", "discover_feed"):
        monkeypatch.setattr(disc, name, boom)
    with pytest.raises(RuntimeError):
        disc.discover("https://contoh.example/x")
