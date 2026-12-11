"""GUI web lokal (FastAPI) untuk UniverseDownloader.

Stack yang sama dengan anichin-dl: server FastAPI lokal menyajikan
frontend statis (PWA) dan API JSON untuk antrean/unduhan.

Endpoints
  GET  /                     -> frontend
  GET  /api/health           -> versi, folder output, kind yang didukung
  POST /api/probe            -> probe satu URL tanpa mengunduh
  GET  /api/queue            -> isi antrean persisten
  POST /api/queue            -> tambah URL ke antrean
  DELETE /api/queue/{id}     -> hapus satu job
  POST /api/queue/clear      -> kosongkan antrean
  POST /api/queue/run        -> jalankan antrean di latar (satu runner)
  POST /api/download         -> unduh satu URL langsung di latar
  GET  /api/jobs             -> progres job aktif/selesai (in-memory)
  POST /api/jobs/{id}/cancel -> batalkan job berjalan
  POST /api/jobs/clear       -> bersihkan riwayat job selesai
Server hanya mendengarkan 127.0.0.1 secara default: ini GUI lokal,
bukan layanan jaringan.
"""
from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .. import __version__
from ..download import CancelToken, DownloadCancelled, DownloadError, UnsupportedSource, download
from ..probe import probe
from ..queue import Queue
from ..registry import mode_options, registry_json
from ..source import SourceKind, detect_kind_from_url
from ..torrent import find_torrent_engine

STATIC_DIR = Path(__file__).resolve().parent / "static"

# Kind yang tidak bisa di-probe lewat HTTP.
_NON_HTTP = {SourceKind.MAGNET, SourceKind.SFTP, SourceKind.GIT}


# ------------------------------------------------------------------ model
class AddRequest(BaseModel):
    urls: list[str] = Field(min_length=1)
    output: str | None = None
    name: str | None = None
    connections: int = 4
    retry: int = 3
    max_segments: int | None = None
    extractor: bool | None = None
    mode: str | None = None
    cookies: str | None = None


class DirectRequest(AddRequest):
    pass


class ProbeRequest(BaseModel):
    url: str


# ------------------------------------------------------------------ state
@dataclass
class JobRecord:
    id: str
    url: str
    status: str = "queued"          # queued|downloading|completed|failed|paused|cancelled
    output_dir: str = "."
    kind: str | None = None
    downloaded: int = 0
    total: int | None = None
    path: str | None = None
    error: str | None = None
    started: float = field(default_factory=time.time)
    updated: float = field(default_factory=time.time)
    _speed_mark: tuple[float, int] = field(default=(0.0, 0), repr=False)

    def speed(self) -> float:
        dt = self.updated - self._speed_mark[0]
        db = self.downloaded - self._speed_mark[1]
        return (db / dt) if dt > 0 and db > 0 else 0.0

    def to_json(self) -> dict:
        return {
            "id": self.id, "url": self.url, "status": self.status,
            "output_dir": self.output_dir, "kind": self.kind,
            "downloaded": self.downloaded, "total": self.total,
            "speed": round(self.speed(), 1), "path": self.path,
            "error": self.error, "started": self.started, "updated": self.updated,
        }


class WebState:
    def __init__(self, output_dir: str | Path):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.queue = Queue(self.output_dir / ".universedownloader" / "queue.json")
        self.jobs: dict[str, JobRecord] = {}
        self.tokens: dict[str, CancelToken] = {}
        self.lock = threading.Lock()
        self.runner: threading.Thread | None = None

    def job(self, url: str, output_dir: str) -> JobRecord:
        rec = JobRecord(id=uuid.uuid4().hex[:12], url=url, output_dir=output_dir)
        with self.lock:
            self.jobs[rec.id] = rec
        return rec

    def progress(self, rec: JobRecord):
        def cb(downloaded: int, total: int | None) -> None:
            now = time.time()
            with self.lock:
                if now - rec.updated >= 0.25:
                    rec._speed_mark = (rec.updated, rec.downloaded)
                rec.downloaded = downloaded
                rec.total = total
                rec.updated = now
        return cb

    def runner_alive(self) -> bool:
        with self.lock:
            return self.runner is not None and self.runner.is_alive()


# ------------------------------------------------------------------ runner
def _execute(state: WebState, rec: JobRecord, url: str, **opts) -> None:
    token = CancelToken()
    with state.lock:
        state.tokens[rec.id] = token
        rec.status = "downloading"
        rec.updated = time.time()
    try:
        res = download(url, output_dir=rec.output_dir, progress=state.progress(rec),
                       cancel=token, **opts)
        with state.lock:
            rec.status = "completed"
            rec.kind = res.kind.value
            rec.path = res.path
            rec.downloaded = res.bytes
            rec.total = res.bytes
    except DownloadCancelled:
        with state.lock:
            rec.status = "paused"
    except (DownloadError, UnsupportedSource, ValueError, OSError) as e:
        with state.lock:
            rec.status = "failed"
            rec.error = str(e)[:500]
    finally:
        with state.lock:
            rec.updated = time.time()
            state.tokens.pop(rec.id, None)


def _run_queue(state: WebState) -> None:
    try:
        while True:
            pending = [j for j in state.queue.list("queued")]
            if not pending:
                return
            job = pending[0]
            rec = state.job(job.url, job.output_dir)
            state.queue.update(job.id, status="downloading")
            use_ext = job.use_extractor
            if use_ext is None and job.mode:
                use_ext = mode_options(job.mode, state.output_dir / ".universedownloader" / "sources.json")["use_extractor"]
            _execute(state, rec, job.url, connections=job.connections,
                     retry=job.retry, max_segments=job.max_segments,
                     use_extractor=use_ext, cookies=job.cookies,
                     filename=job.filename)
            final = "completed" if rec.status == "completed" else (
                "paused" if rec.status == "paused" else "failed")
            state.queue.update(job.id, status=final, result_path=rec.path,
                               error=rec.error, attempts=job.attempts + 1)
    finally:
        with state.lock:
            state.runner = None


# ------------------------------------------------------------------ app
def create_app(output_dir: str | Path = "./downloads") -> FastAPI:
    state = WebState(output_dir)
    app = FastAPI(title="UniverseDownloader", version=__version__)
    app.state.core = state

    if STATIC_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    def _index() -> FileResponse:
        index = STATIC_DIR / "index.html"
        if not index.exists():
            raise HTTPException(500, "frontend tidak ditemukan")
        return FileResponse(index)

    @app.get("/")
    def index() -> FileResponse:
        return _index()

    @app.get("/favicon.svg")
    def favicon() -> FileResponse:
        return FileResponse(STATIC_DIR / "favicon.svg")

    @app.get("/manifest.webmanifest")
    def manifest() -> FileResponse:
        return FileResponse(STATIC_DIR / "manifest.webmanifest")

    @app.get("/sw.js")
    def service_worker() -> FileResponse:
        return FileResponse(STATIC_DIR / "sw.js")

    @app.get("/api/health")
    def health() -> dict:
        return {
            "name": "UniverseDownloader", "version": __version__,
            "output_dir": str(state.output_dir),
            "kinds": [k.value for k in SourceKind],
            "torrent_engine": find_torrent_engine(),
            "runner_alive": state.runner_alive(),
        }

    @app.get("/api/sources")
    def sources() -> dict:
        return registry_json(state.output_dir / ".universedownloader" / "sources.json")

    @app.post("/api/probe")
    def probe_url(req: ProbeRequest) -> dict:
        url = req.url.strip()
        kind = detect_kind_from_url(url)
        if kind in _NON_HTTP:
            return {"url": url, "kind": kind.value, "note": "non-HTTP; tidak di-probe"}
        try:
            pr = probe(url)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        except OSError as e:
            raise HTTPException(502, f"probe gagal: {e}") from e
        return {
            "url": pr.url, "original_url": pr.original_url, "kind": pr.kind.value,
            "status": pr.status, "content_type": pr.content_type,
            "content_length": pr.content_length, "accept_ranges": pr.accept_ranges,
            "supports_range": pr.supports_range, "filename": pr.filename,
            "etag": pr.etag, "last_modified": pr.last_modified,
        }

    @app.get("/api/queue")
    def queue_list() -> dict:
        return {"jobs": [j.to_json() for j in state.queue.list()]}

    @app.post("/api/queue")
    def queue_add(req: AddRequest) -> dict:
        out = req.output or str(state.output_dir)
        added = []
        for url in req.urls:
            job = state.queue.add(
                url.strip(), output_dir=out, filename=req.name,
                connections=req.connections, retry=req.retry,
                max_segments=req.max_segments, use_extractor=req.extractor,
                mode=req.mode, cookies=req.cookies,
            )
            added.append(job.to_json())
        return {"added": added}

    @app.delete("/api/queue/{job_id}")
    def queue_remove(job_id: str) -> dict:
        if not state.queue.remove(job_id):
            raise HTTPException(404, "job tidak ada")
        return {"removed": job_id}

    @app.post("/api/queue/clear")
    def queue_clear() -> dict:
        state.queue.clear()
        return {"cleared": True}

    @app.post("/api/queue/run")
    def queue_run() -> dict:
        if state.runner_alive():
            raise HTTPException(409, "runner antrean masih berjalan")
        pending = state.queue.list("queued")
        if not pending:
            return {"started": False, "pending": 0}
        with state.lock:
            state.runner = threading.Thread(target=_run_queue, args=(state,), daemon=True)
            state.runner.start()
        return {"started": True, "pending": len(pending)}

    @app.post("/api/download")
    def download_now(req: DirectRequest) -> dict:
        out = req.output or str(state.output_dir)
        ids = []
        for url in req.urls:
            rec = state.job(url.strip(), out)
            use_ext = req.extractor
            if use_ext is None and req.mode:
                use_ext = mode_options(req.mode, state.output_dir / ".universedownloader" / "sources.json")["use_extractor"]
            opts = dict(connections=req.connections, retry=req.retry,
                        max_segments=req.max_segments, use_extractor=use_ext,
                        cookies=req.cookies, filename=req.name)
            threading.Thread(target=_execute, args=(state, rec, url.strip()),
                             kwargs=opts, daemon=True).start()
            ids.append(rec.id)
        return {"jobs": ids}

    @app.get("/api/jobs")
    def jobs_list() -> dict:
        with state.lock:
            recs = sorted(state.jobs.values(), key=lambda r: r.started, reverse=True)
            return {"jobs": [r.to_json() for r in recs[:100]]}

    @app.post("/api/jobs/{job_id}/cancel")
    def job_cancel(job_id: str) -> dict:
        with state.lock:
            token = state.tokens.get(job_id)
            rec = state.jobs.get(job_id)
        if rec is None:
            raise HTTPException(404, "job tidak ada")
        if token is None:
            raise HTTPException(409, "job tidak sedang berjalan")
        token.cancel()
        return {"cancelled": job_id}

    @app.post("/api/jobs/clear")
    def jobs_clear() -> dict:
        with state.lock:
            done = [k for k, v in state.jobs.items()
                    if v.status in ("completed", "failed", "paused", "cancelled")]
            for k in done:
                state.jobs.pop(k, None)
        return {"cleared": len(done)}

    return app


def serve(*, output_dir: str | Path = "./downloads", host: str = "127.0.0.1",
          port: int = 8765, open_browser: bool = False) -> int:
    import uvicorn
    if open_browser:
        import webbrowser
        threading.Timer(0.8, lambda: webbrowser.open(f"http://{host}:{port}/")).start()
    uvicorn.run(create_app(output_dir), host=host, port=port, log_level="info")
    return 0
