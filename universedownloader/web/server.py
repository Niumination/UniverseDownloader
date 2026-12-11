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

import hashlib
import ipaddress
import mimetypes
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import quote, urlsplit

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .. import __version__
from ..download import CancelToken, DownloadCancelled, DownloadError, UnsupportedSource, download
from ..dedup import DedupIndex
from ..discover import discover as discover_latest
from ..mirrors import MirrorPool
from ..probe import probe
from ..queue import Queue
from ..ratelimit import HostLimiter
from ..registry import list_discover, mode_options, registry_json
from ..scheduler import Scheduler
from ..source import SourceKind, detect_kind_from_url
from ..torrent import find_torrent_engine

STATIC_DIR = Path(__file__).resolve().parent / "static"

# Kind yang tidak bisa di-probe lewat HTTP.
_NON_HTTP = {SourceKind.MAGNET, SourceKind.SFTP, SourceKind.GIT}

# Preview media.
MAX_THUMB_BYTES = 15 * 1024 * 1024
_IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".avif", ".svg", ".bmp"}
_VIDEO_EXT = {".mp4", ".webm", ".mkv", ".mov", ".avi", ".m4v", ".ts", ".flv"}


def _host_is_public(host: str) -> bool:
    """Tolak host lokal/privat agar proksi thumbnail tidak bisa dipakai
    menjelajah jaringan mesin sendiri."""
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False
    for info in infos:
        addr = ipaddress.ip_address(info[4][0])
        if not addr.is_global:
            return False
    return True


def _fetch_thumb(url: str, cache_dir: Path) -> tuple[bytes, str]:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise HTTPException(400, "URL thumbnail harus http(s)")
    if not _host_is_public(parts.hostname):
        raise HTTPException(400, "host thumbnail tidak publik")
    cache_dir.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(url.encode()).hexdigest()
    for ext in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".svg"):
        cached = cache_dir / (key + ext)
        if cached.exists():
            ct = mimetypes.guess_type(cached.name)[0] or "image/jpeg"
            return cached.read_bytes(), ct
    req = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 (UniverseDownloader preview)"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            ct = resp.headers.get_content_type()
            if not ct.startswith("image/"):
                raise HTTPException(415, f"bukan gambar: {ct}")
            data = resp.read(MAX_THUMB_BYTES + 1)
    except HTTPException:
        raise
    except OSError as e:
        raise HTTPException(502, f"gagal mengambil thumbnail: {e}") from e
    if len(data) > MAX_THUMB_BYTES:
        raise HTTPException(413, "thumbnail terlalu besar")
    ext = mimetypes.guess_extension(ct) or ".jpg"
    (cache_dir / (key + ext)).write_bytes(data)
    return data, ct


def _resolve_under(root: Path, raw: str) -> Path:
    p = Path(raw).expanduser().resolve()
    if not p.is_relative_to(root.resolve()):
        raise HTTPException(403, "path di luar folder output")
    return p


def _video_duration(src: Path) -> float | None:
    ff = shutil.which("ffprobe")
    if not ff:
        return None
    try:
        r = subprocess.run(
            [ff, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(src)],
            capture_output=True, text=True, timeout=15)
        return float(r.stdout.strip())
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def _video_thumb(src: Path, cache_dir: Path) -> str | None:
    ff = shutil.which("ffmpeg")
    if not ff:
        return None
    cache_dir.mkdir(parents=True, exist_ok=True)
    st = src.stat()
    key = hashlib.sha1(f"{src}:{st.st_mtime}:{st.st_size}".encode()).hexdigest()
    out = cache_dir / (key + ".jpg")
    if not out.exists():
        dur = _video_duration(src)
        ss = max(0.0, min(1.0, (dur or 3.0) / 3.0))
        try:
            subprocess.run(
                [ff, "-y", "-ss", f"{ss:.2f}", "-i", str(src), "-frames:v", "1",
                 "-vf", "scale='min(480,iw)':-2", str(out)],
                capture_output=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            return None
        if not out.exists():
            return None
    return f"/api/media?path={quote(str(out))}"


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
    rate_limit: float | None = Field(default=None, gt=0)
    cookies: str | None = None


class DirectRequest(AddRequest):
    pass


class ProbeRequest(BaseModel):
    url: str


class ScheduleRequest(BaseModel):
    url: str
    interval: str = "1h"
    output: str | None = None
    mode: str | None = None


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
        base = self.output_dir / ".universedownloader"
        self.queue = Queue(base / "queue.json")
        self.dedup = DedupIndex(base / "dedup.json")
        self.schedule = Scheduler(base / "schedule.json")
        self.hosts = MirrorPool([], cooldown=120.0)
        self.limiter: HostLimiter | None = None
        self.limiter_rate: float | None = None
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
        state.dedup.record(url, path=res.path)
    except DownloadCancelled:
        with state.lock:
            rec.status = "paused"
    except (DownloadError, UnsupportedSource, ValueError, OSError) as e:
        with state.lock:
            rec.status = "failed"
            rec.error = str(e)[:500]
        state.dedup.forget(url)
    finally:
        with state.lock:
            rec.updated = time.time()
            state.tokens.pop(rec.id, None)


def _run_queue(state: WebState) -> None:
    hosts = sorted({urlsplit(j.url).hostname or "" for j in state.queue.list("queued")})
    with state.lock:
        state.hosts = MirrorPool(hosts, cooldown=120.0)
    try:
        while True:
            pending = [j for j in state.queue.list("queued")]
            if not pending:
                return
            best = state.hosts.pick()
            if best:
                pending.sort(key=lambda j: 0 if (urlsplit(j.url).hostname or "") == best else 1)
            job = pending[0]
            host = urlsplit(job.url).hostname or ""
            if job.rate_limit:
                with state.lock:
                    if state.limiter is None or state.limiter_rate != job.rate_limit:
                        state.limiter = HostLimiter(job.rate_limit)
                        state.limiter_rate = job.rate_limit
                state.limiter.wait(host)
            rec = state.job(job.url, job.output_dir)
            state.queue.update(job.id, status="downloading")
            use_ext = job.use_extractor
            if use_ext is None and job.mode:
                use_ext = mode_options(job.mode, state.output_dir / ".universedownloader" / "sources.json")["use_extractor"]
            _execute(state, rec, job.url, connections=job.connections,
                     retry=job.retry, max_segments=job.max_segments,
                     use_extractor=use_ext, cookies=job.cookies,
                     filename=job.filename)
            try:
                state.hosts.report(host, rec.status == "completed")
            except ValueError:
                pass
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

    @app.get("/api/discover")
    def discover(preset: str = "archive-baru", url: str | None = None,
                 query: str | None = None, limit: int = 20) -> dict:
        presets = {p["id"]: p for p in list_discover()}
        p = presets.get(preset)
        if p is None:
            raise HTTPException(404, f"preset tidak ada: {preset}")
        target = (url or p.get("url") or "").strip()
        if not target and p["method"] != "archive":
            raise HTTPException(400, "URL sumber kosong untuk preset ini")
        try:
            items = discover_latest(
                target or "https://archive.org", limit=limit,
                method=None if p["method"] == "auto" else p["method"],
                query=query or p.get("query"))
        except (ValueError, RuntimeError, OSError) as e:
            raise HTTPException(502, str(e)) from e
        return {"preset": preset, "items": [i.to_json() for i in items],
                "count": len(items)}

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
        data = {
            "url": pr.url, "original_url": pr.original_url, "kind": pr.kind.value,
            "status": pr.status, "content_type": pr.content_type,
            "content_length": pr.content_length, "accept_ranges": pr.accept_ranges,
            "supports_range": pr.supports_range, "filename": pr.filename,
            "etag": pr.etag, "last_modified": pr.last_modified,
            "extract": None,
        }
        # Metadata extractor (judul/thumbnail/durasi) untuk pratinjau di GUI.
        # Best-effort: kegagalan tidak menggagalkan probe HTTP.
        try:
            from ..extractor import probe_extracted
            info = probe_extracted(pr.url, timeout=20)
            data["extract"] = {
                "title": info.get("title"),
                "thumbnail": info.get("thumbnail"),
                "duration": info.get("duration"),
                "ext": info.get("ext"),
                "extractor": info.get("extractor"),
            }
        except Exception:  # noqa: BLE001 - pratinjau opsional
            pass
        return data

    @app.get("/api/thumb")
    def thumb(u: str) -> Response:
        data, ct = _fetch_thumb(u, state.output_dir / ".universedownloader" / "thumbs")
        return Response(content=data, media_type=ct,
                        headers={"Cache-Control": "max-age=86400"})

    @app.get("/api/media")
    def media(path: str) -> FileResponse:
        p = _resolve_under(state.output_dir, path)
        if not p.is_file():
            raise HTTPException(404, "berkas tidak ada")
        return FileResponse(p)

    @app.get("/api/preview")
    def preview(path: str) -> dict:
        p = _resolve_under(state.output_dir, path)
        if not p.is_file():
            raise HTTPException(404, "berkas tidak ada")
        url = f"/api/media?path={quote(str(p))}"
        ext = p.suffix.lower()
        if ext in _IMAGE_EXT:
            return {"kind": "image", "url": url, "thumb": url}
        if ext in _VIDEO_EXT:
            thumb = _video_thumb(p, state.output_dir / ".universedownloader" / "thumbs")
            return {"kind": "video", "url": url, "thumb": thumb}
        return {"kind": "other", "url": url, "thumb": None}

    @app.get("/api/queue")
    def queue_list() -> dict:
        return {"jobs": [j.to_json() for j in state.queue.list()]}

    @app.post("/api/queue")
    def queue_add(req: AddRequest) -> dict:
        out = req.output or str(state.output_dir)
        existing = {j.url for j in state.queue.list()
                    if j.status in ("queued", "downloading", "completed")}
        added, skipped = [], []
        for raw in req.urls:
            url = raw.strip()
            if url in existing or state.dedup.is_duplicate(url):
                skipped.append(url)
                continue
            job = state.queue.add(
                url, output_dir=out, filename=req.name,
                connections=req.connections, retry=req.retry,
                max_segments=req.max_segments, use_extractor=req.extractor,
                mode=req.mode, rate_limit=req.rate_limit, cookies=req.cookies,
            )
            state.dedup.record(url)
            existing.add(url)
            added.append(job.to_json())
        return {"added": added, "skipped": skipped}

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

    # ------------------------------------------------------------ jadwal
    @app.get("/api/schedule")
    def schedule_list(due_only: bool = False) -> dict:
        return {"entries": [asdict(e) for e in state.schedule.list(due_only=due_only)]}

    @app.post("/api/schedule")
    def schedule_add(req: ScheduleRequest) -> dict:
        try:
            entry = state.schedule.add(req.url, req.interval,
                                       output=req.output or str(state.output_dir),
                                       mode=req.mode)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return {"entry": asdict(entry)}

    @app.delete("/api/schedule/{entry_id}")
    def schedule_remove(entry_id: str) -> dict:
        if not state.schedule.remove(entry_id):
            raise HTTPException(404, "jadwal tidak ada")
        return {"removed": entry_id}

    @app.post("/api/schedule/{entry_id}/done")
    def schedule_done(entry_id: str) -> dict:
        entry = state.schedule.mark_done(entry_id)
        if entry is None:
            raise HTTPException(404, "jadwal tidak ada")
        return {"entry": asdict(entry)}

    @app.post("/api/schedule/run")
    def schedule_run() -> dict:
        # Muat ulang dari disk: jadwal bisa diubah di luar proses ini.
        with state.lock:
            state.schedule = Scheduler(state.schedule.path)
            due = state.schedule.due()
        enqueued = []
        for entry in due:
            job = state.queue.add(entry.url, output_dir=entry.output, mode=entry.mode)
            state.schedule.mark_done(entry.id)
            enqueued.append(job.to_json())
        return {"enqueued": enqueued}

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
