"""GUI web FastAPI: endpoint dasar tanpa jaringan nyata."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from universedownloader.web.server import create_app


@pytest.fixture()
def client(tmp_path):
    return TestClient(create_app(tmp_path / "out"))


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    d = r.json()
    assert d["name"] == "UniverseDownloader"
    assert "direct-file" in d["kinds"]
    assert "torrent_engine" in d


def test_index_served(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "UniverseDownloader" in r.text
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/manifest.webmanifest").status_code == 200


def test_sources_endpoint(client):
    d = client.get("/api/sources").json()
    assert set(d) == {"modes", "sources", "categories", "discover"}
    assert any(m["id"] == "dewasa" for m in d["modes"])
    assert any(s["category"] == "arsip" for s in d["sources"])
    assert any(p["method"] == "archive" for p in d["discover"])


def test_discover_unknown_preset(client):
    assert client.get("/api/discover", params={"preset": "tidak-ada"}).status_code == 404


def test_discover_preset(client, monkeypatch):
    from universedownloader.web import server as web_server
    from universedownloader.discover import DiscoverItem
    monkeypatch.setattr(
        web_server, "discover_latest",
        lambda url, limit=20, method=None, query=None: [
            DiscoverItem(title="Item Uji", url="https://contoh/1", source="uji")])
    r = client.get("/api/discover", params={"preset": "archive-baru", "limit": 10})
    assert r.status_code == 200
    d = r.json()
    assert d["count"] == 1
    assert d["items"][0]["title"] == "Item Uji"


def test_queue_add_list_delete_clear(client):
    r = client.post("/api/queue", json={"urls": ["https://example.com/a.bin"]})
    assert r.status_code == 200
    job = r.json()["added"][0]
    assert job["status"] == "queued"

    jobs = client.get("/api/queue").json()["jobs"]
    assert len(jobs) == 1

    assert client.delete(f"/api/queue/{job['id']}").json() == {"removed": job["id"]}
    assert client.delete(f"/api/queue/{job['id']}").status_code == 404

    client.post("/api/queue", json={"urls": ["https://example.com/b.bin"]})
    assert client.post("/api/queue/clear").json() == {"cleared": True}
    assert client.get("/api/queue").json()["jobs"] == []


def test_queue_add_rejects_empty(client):
    assert client.post("/api/queue", json={"urls": []}).status_code == 422


def test_run_empty_queue(client):
    assert client.post("/api/queue/run").json() == {"started": False, "pending": 0}


def test_probe_non_http(client):
    r = client.post("/api/probe", json={"url": "magnet:?xt=urn:btih:" + "a" * 40})
    assert r.status_code == 200
    d = r.json()
    assert d["kind"] == "magnet"
    assert "non-HTTP" in d["note"]


def test_jobs_empty_and_cancel_unknown(client):
    assert client.get("/api/jobs").json() == {"jobs": []}
    assert client.post("/api/jobs/tidakada/cancel").status_code == 404
    assert client.post("/api/jobs/clear").json() == {"cleared": 0}


# ---------------------------------------------------------------- preview
PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c63f8cfc0500f000485018084a98c210000000049454e44ae426082"
)


def test_media_serves_inside_and_guards_outside(client, tmp_path):
    out = tmp_path / "out"
    f = out / "gambar.png"
    f.write_bytes(PNG_1PX)
    assert client.get("/api/media", params={"path": str(f)}).status_code == 200
    luar = tmp_path / "rahasia.txt"
    luar.write_text("rahasia")
    assert client.get("/api/media", params={"path": str(luar)}).status_code == 403
    assert client.get("/api/media", params={"path": str(out / "tiada")}).status_code == 404


def test_preview_image(client, tmp_path):
    out = tmp_path / "out"
    f = out / "gambar.png"
    f.write_bytes(PNG_1PX)
    d = client.get("/api/preview", params={"path": str(f)}).json()
    assert d["kind"] == "image"
    assert d["url"].startswith("/api/media?path=")


def test_thumb_rejects_non_public_scheme_and_host(client):
    assert client.get("/api/thumb", params={"u": "ftp://contoh/x.jpg"}).status_code == 400
    assert client.get("/api/thumb", params={"u": "http://127.0.0.1:8765/x.jpg"}).status_code == 400


def test_preview_video_generates_thumb(client, tmp_path):
    import shutil
    import subprocess
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg tidak terpasang")
    out = tmp_path / "out"
    vid = out / "klip.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=red:s=64x64:d=1",
         "-pix_fmt", "yuv420p", str(vid)],
        capture_output=True, timeout=60)
    assert vid.exists()
    d = client.get("/api/preview", params={"path": str(vid)}).json()
    assert d["kind"] == "video"
    assert d["thumb"]
