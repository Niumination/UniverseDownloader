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
    assert set(d) == {"modes", "sources", "categories"}
    assert any(m["id"] == "dewasa" for m in d["modes"])
    assert any(s["category"] == "arsip" for s in d["sources"])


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
