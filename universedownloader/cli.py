"""CLI UniverseDownloader (M1).

`universedownloader URL...` / `add` / `list` / `run` / `clear`.
`--json`, `--connections`, `--retry`, `--checksum`, `--header`, `-o`.
"""
from __future__ import annotations

import argparse
import json
import signal
import sys
from pathlib import Path

from . import __version__
from .download import (
    CancelToken, DownloadCancelled, DownloadError, UnsupportedSource, download,
)
from .probe import probe
from .queue import Queue
from .source import SourceKind, validate_scheme

__all__ = ["main"]


def _parse_header(values: list[str] | None) -> dict:
    out: dict = {}
    for v in values or []:
        if ":" in v:
            k, _, val = v.partition(":")
            out[k.strip()] = val.strip()
    return out


def _queue_path(output_dir: str) -> Path:
    return Path(output_dir) / ".universedownloader" / "queue.json"


def _emit(obj, json_mode: bool) -> None:
    if json_mode:
        print(json.dumps(obj, ensure_ascii=False, default=str))
    else:
        print(obj)


def _download_one(url, args, headers, cancel: CancelToken | None = None) -> dict:
    try:
        validate_scheme(url)
    except ValueError as e:
        return {"url": url, "ok": False, "error": str(e)}
    try:
        res = download(
            url,
            output_dir=args.output,
            filename=args.name,
            connections=args.connections,
            retry=args.retry,
            timeout=args.timeout,
            headers=headers,
            checksum=args.checksum,
            expected_checksum=args.expected_checksum,
            max_segments=getattr(args, "max_segments", None),
            use_extractor=getattr(args, "extractor", None),
            cookies=getattr(args, "cookies", None),
            cancel=cancel,
        )
        return {"url": url, "ok": True, **res.to_json()}
    except DownloadCancelled as e:
        return {"url": url, "ok": False, "cancelled": True,
                "resumable": getattr(e, "resumable", True), "error": str(e)}
    except UnsupportedSource as e:
        return {"url": url, "ok": False, "unsupported": True, "error": str(e)}
    except DownloadError as e:
        return {"url": url, "ok": False, "error": str(e)}


def _install_sigint_cancel(cancel: CancelToken):
    """Ctrl+C pertama = batal rapi (`.part` disimpan); tidak mematikan proses."""
    def _handler(signum, frame):  # noqa: ARG001
        if cancel.is_cancelled():
            raise KeyboardInterrupt
        cancel.cancel()
        print("\nmembatalkan… (Ctrl+C lagi untuk paksa keluar)", file=sys.stderr)
    old = None
    try:
        old = signal.signal(signal.SIGINT, _handler)
    except (ValueError, OSError):
        return None
    return old


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="universedownloader",
        description="UniverseDownloader — downloader universal (CLI + TUI).",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command")

    def add_dl(sp):
        sp.add_argument("urls", nargs="+", help="URL sumber")
        sp.add_argument("-o", "--output", default="./downloads", help="folder output")
        sp.add_argument("--name", default=None, help="nama file paksa")
        sp.add_argument("--connections", type=int, default=4, help="multi-koneksi per file")
        sp.add_argument("--retry", type=int, default=3)
        sp.add_argument("--max-segments", type=int, default=None,
                        help="batasi jumlah segmen stream (default: semua)")
        sp.add_argument("--timeout", type=float, default=30.0)
        sp.add_argument("--checksum", choices=["sha256", "md5"], default=None)
        sp.add_argument("--expected-checksum", default=None)
        sp.add_argument("--header", action="append", default=None, help='header kustom "K: V" (opt-in)')
        sp.add_argument("--extractor", dest="extractor", action="store_const", const=True, default=None,
                        help="paksa extractor yt-dlp lebih dulu")
        sp.add_argument("--no-extractor", dest="extractor", action="store_const", const=False,
                        help="matikan fallback extractor")
        sp.add_argument("--cookies", default=None, help="path berkas cookies milikmu (opt-in, untuk extractor)")
        sp.add_argument("--json", action="store_true")

    # default-style direct (tanpa subcommand) ditangani di main; tapi sediakan juga 'download'
    d = sub.add_parser("download", help="unduh langsung")
    add_dl(d)

    a = sub.add_parser("add", help="tambah ke antrean persisten")
    a.add_argument("urls", nargs="+")
    a.add_argument("-o", "--output", default="./downloads")
    a.add_argument("--name", default=None)
    a.add_argument("--connections", type=int, default=4)
    a.add_argument("--retry", type=int, default=3)
    a.add_argument("--max-segments", type=int, default=None)
    a.add_argument("--extractor", dest="extractor", action="store_const", const=True, default=None)
    a.add_argument("--no-extractor", dest="extractor", action="store_const", const=False)
    a.add_argument("--cookies", default=None)
    a.add_argument("--json", action="store_true")

    l = sub.add_parser("list", help="tampilkan antrean")
    l.add_argument("-o", "--output", default="./downloads")
    l.add_argument("--json", action="store_true")

    r = sub.add_parser("run", help="proses antrean")
    r.add_argument("-o", "--output", default="./downloads")
    r.add_argument("--timeout", type=float, default=30.0)
    r.add_argument("--checksum", choices=["sha256", "md5"], default=None)
    r.add_argument("--header", action="append", default=None)
    r.add_argument("--json", action="store_true")

    c = sub.add_parser("clear", help="kosongkan antrean")
    c.add_argument("-o", "--output", default="./downloads")
    c.add_argument("--json", action="store_true")

    t = sub.add_parser("tui", help="buka antarmuka TUI (butuh extra textual)")
    t.add_argument("urls", nargs="*")
    t.add_argument("-o", "--output", default="./downloads")

    w = sub.add_parser("web", help="buka GUI web lokal (butuh extra web)")
    w.add_argument("-o", "--output", default="./downloads")
    w.add_argument("--host", default="127.0.0.1", help="alamat bind (default lokal)")
    w.add_argument("--port", type=int, default=8765)
    w.add_argument("--open", action="store_true", help="buka browser otomatis")

    pr = sub.add_parser("probe", help="probe sumber tanpa mengunduh")
    pr.add_argument("urls", nargs="+")
    pr.add_argument("--header", action="append", default=None)
    pr.add_argument("--timeout", type=float, default=20.0)
    pr.add_argument("--json", action="store_true")

    sr = sub.add_parser("sources", help="daftar sumber & mode yang dipetakan")
    sr.add_argument("--category", default=None)
    sr.add_argument("--json", action="store_true")

    di = sub.add_parser("discover", help="daftar terbaru dari satu sumber")
    di.add_argument("url", nargs="?", default="https://archive.org")
    di.add_argument("--method", choices=["auto", "feed", "archive", "ytdlp"], default="auto")
    di.add_argument("--query", default=None)
    di.add_argument("--limit", type=int, default=20)
    di.add_argument("--json", action="store_true")

    sc = sub.add_parser("schedule", help="jadwal unduhan berulang")
    sc.add_argument("action", choices=["add", "list", "due", "done", "remove", "enable", "disable"])
    sc.add_argument("id", nargs="?", default=None)
    sc.add_argument("--url", default=None)
    sc.add_argument("--every", default="1h", help="interval: 30m, 2h, 1d, 90s")
    sc.add_argument("-o", "--output", default="./downloads")
    sc.add_argument("--mode", default=None)
    sc.add_argument("--json", action="store_true")

    return p


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()

    # Dukung `universedownloader URL...` tanpa subcommand 'download'.
    known = {"download", "add", "list", "run", "clear", "probe", "tui", "web",
             "sources", "discover", "schedule", "--version", "-h", "--help"}
    if argv and argv[0] not in known:
        argv = ["download"] + argv

    args = parser.parse_args(argv)
    headers = _parse_header(getattr(args, "header", None))

    if args.command in (None,):
        parser.print_help()
        return 0

    if args.command == "download":
        token = CancelToken()
        old = _install_sigint_cancel(token)
        try:
            results = [_download_one(u, args, headers, token) for u in args.urls]
        finally:
            if old is not None:
                signal.signal(signal.SIGINT, old)
        for r in results:
            _emit(r, args.json)
        if any(r.get("cancelled") for r in results):
            return 130
        return 0 if all(r["ok"] for r in results) else 1

    if args.command == "probe":
        out = []
        for u in args.urls:
            pr = probe(u, headers=headers, timeout=args.timeout)
            out.append({
                "url": u, "final_url": pr.url, "kind": pr.kind.value, "status": pr.status,
                "content_type": pr.content_type, "content_length": pr.content_length,
                "accept_ranges": pr.accept_ranges, "supports_range": pr.supports_range,
                "filename": pr.filename, "etag": pr.etag, "last_modified": pr.last_modified,
                "redirects": pr.redirects, "error": pr.error,
            })
        for o in out:
            _emit(o, args.json)
        return 0

    if args.command == "tui":
        try:
            from .tui import UniverseDownloaderApp
        except ImportError as e:
            print(f"Textual tidak terpasang ({e}). Pasang dengan: pip install 'universedownloader[tui]'",
                  file=sys.stderr)
            return 2
        UniverseDownloaderApp(output_dir=args.output, urls=args.urls).run()
        return 0

    if args.command == "web":
        try:
            from .web.server import serve
        except ImportError as e:
            print(f"GUI web butuh FastAPI/uvicorn ({e}). Pasang dengan: "
                  "pip install 'universedownloader[web]'", file=sys.stderr)
            return 2
        return serve(output_dir=args.output, host=args.host, port=args.port,
                     open_browser=args.open)

    if args.command == "sources":
        from .registry import list_modes, list_sources
        data = {"modes": list_modes(), "sources": list_sources(category=args.category)}
        if args.json:
            _emit(data, True)
        else:
            for s in data["sources"]:
                print(f"{s.get('status', 'belum'):<9} {s.get('category', ''):<9} "
                      f"{s['id']:<14} {s['label']}")
        return 0

    if args.command == "discover":
        from .discover import discover
        method = None if args.method == "auto" else args.method
        try:
            items = discover(args.url, limit=args.limit, method=method,
                             query=args.query)
        except (ValueError, RuntimeError, OSError) as e:
            print(f"gagal: {e}", file=sys.stderr)
            return 1
        if args.json:
            _emit({"items": [i.to_json() for i in items]}, True)
        else:
            for it in items:
                dur = f" [{int(it.duration)}s]" if it.duration else ""
                print(f"{(it.date or ''):<12} {(it.title or '')[:70]}{dur}")
                print(f"  {it.url}")
        return 0

    if args.command == "schedule":
        import time
        from dataclasses import asdict

        from .i18n import Translator, locale_from_env
        from .scheduler import Scheduler
        tr = Translator(locale_from_env())
        sch = Scheduler(_queue_path(args.output).parent / "schedule.json")
        act = args.action
        if act == "add":
            if not args.url:
                print("--url wajib untuk schedule add", file=sys.stderr)
                return 2
            try:
                entry = sch.add(args.url, args.every, output=args.output, mode=args.mode)
            except ValueError as e:
                print(str(e), file=sys.stderr)
                return 2
            _emit({"entry": asdict(entry)}, args.json)
            if not args.json:
                print(tr.t("queue.added"), entry.id, entry.url, f"tiap {entry.interval}s")
            return 0
        if act in ("list", "due"):
            entries = [asdict(e) for e in sch.list(due_only=(act == "due"))]
            _emit({"entries": entries}, args.json)
            if not args.json:
                if not entries:
                    print(tr.t("queue.empty"))
                for e in entries:
                    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(e["next_run"]))
                    print(f"{e['id']}  {'on ' if e['enabled'] else 'off'}  next={when}  {e['url']}")
            return 0
        if not args.id:
            print("id wajib untuk aksi ini", file=sys.stderr)
            return 2
        if act == "done":
            entry = sch.mark_done(args.id)
        elif act == "remove":
            entry = {"id": args.id} if sch.remove(args.id) else None
        else:
            entry = sch.enable(args.id, act == "enable")
        if entry is None:
            print(tr.t("error.not_found"), args.id, file=sys.stderr)
            return 1
        payload = asdict(entry) if hasattr(entry, "__dataclass_fields__") else entry
        _emit({"entry": payload}, args.json)
        if not args.json:
            print(tr.t("done.label"), args.id)
        return 0

    q = Queue(_queue_path(args.output))

    if args.command == "add":
        added = []
        for u in args.urls:
            try:
                validate_scheme(u)
            except ValueError as e:
                _emit({"url": u, "ok": False, "error": str(e)}, args.json)
                continue
            job = q.add(u, output_dir=args.output, filename=args.name,
                        connections=args.connections, retry=args.retry,
                        max_segments=args.max_segments,
                        use_extractor=args.extractor, cookies=args.cookies)
            added.append(job.to_json())
        _emit({"added": added, "queue_size": len(q.list())}, args.json)
        return 0

    if args.command == "list":
        jobs = [j.to_json() for j in q.list()]
        _emit({"jobs": jobs, "count": len(jobs)}, args.json)
        return 0

    if args.command == "clear":
        q.clear()
        _emit({"cleared": True}, args.json)
        return 0

    if args.command == "run":
        results = []
        token = CancelToken()
        old = _install_sigint_cancel(token)
        cancelled = False
        try:
            for job in q.list(status="queued"):
                if token.is_cancelled():
                    q.update(job.id, status="paused", error="dibatalkan sebelum mulai")
                    results.append({"id": job.id, "ok": False, "cancelled": True})
                    cancelled = True
                    continue
                q.update(job.id, status="downloading", attempts=job.attempts + 1)
                try:
                    res = download(
                        job.url, output_dir=job.output_dir, filename=job.filename,
                        connections=job.connections, retry=job.retry, timeout=args.timeout,
                        headers=headers, checksum=args.checksum,
                        max_segments=getattr(job, "max_segments", None),
                        use_extractor=getattr(job, "use_extractor", None),
                        cookies=getattr(job, "cookies", None),
                        cancel=token,
                    )
                    q.update(job.id, status="completed", result_path=res.path, error=None)
                    results.append({"id": job.id, "ok": True, "path": res.path})
                except DownloadCancelled as e:
                    status = "paused" if getattr(e, "resumable", True) else "cancelled"
                    q.update(job.id, status=status, error=str(e))
                    results.append({"id": job.id, "ok": False, "cancelled": True,
                                    "resumable": getattr(e, "resumable", True),
                                    "error": str(e)})
                    cancelled = True
                except Exception as e:
                    q.update(job.id, status="failed", error=str(e))
                    results.append({"id": job.id, "ok": False, "error": str(e)})
        finally:
            if old is not None:
                signal.signal(signal.SIGINT, old)
        _emit({"results": results}, args.json)
        if cancelled:
            return 130
        return 0 if all(r["ok"] for r in results) else 1

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
