"""TUI UniverseDownloader (M4) berbasis Textual.

Layar: input URL + folder output, tombol Probe/Unduh/Tambah Antrean/
Jalankan Antrean/Bersihkan, tabel antrean persisten, dan log aktivitas.
Unduhan berjalan sebagai worker async (`asyncio.to_thread`) sehingga
antarmuka tidak membeku; progres dilaporkan seperlunya (per persen).

Batas jujur: belum ada pause/resume interaktif di dalam TUI (engine
download M1 bersifat sinkron di thread worker); tombol pembatalan
tidak disediakan agar tidak menjanjikan sesuatu yang tak bisa dipenuhi
thread yang sedang berjalan. TUI berhenti lewat Ctrl+Q.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from textual.app import App, ComposeResult
from textual.containers import Horizontal
from textual.widgets import Button, DataTable, Footer, Header, Input, RichLog

from .download import DownloadError, UnsupportedSource, download
from .probe import probe
from .queue import Queue
from .source import validate_scheme

__all__ = ["UniverseDownloaderApp", "main"]


def _queue_for(output_dir: str) -> Queue:
    return Queue(Path(output_dir) / ".universedownloader" / "queue.json")


class UniverseDownloaderApp(App):
    TITLE = "UniverseDownloader"
    SUB_TITLE = "M4 TUI — downloader universal"
    BINDINGS = [("ctrl+q", "quit", "Keluar")]
    CSS = """
    #queue { height: 1fr; }
    #log { height: 12; border: tall $panel; }
    #buttons { height: auto; }
    """

    def __init__(self, output_dir: str = "./downloads", urls: list[str] | None = None):
        super().__init__()
        self._output_dir = output_dir
        self._initial_urls = list(urls or [])

    # ------------------------------------------------------------- layout
    def compose(self) -> ComposeResult:
        yield Header()
        yield Input(placeholder="URL sumber — Enter untuk masuk antrean", id="url")
        yield Input(value=self._output_dir, id="output",
                    placeholder="folder output")
        with Horizontal(id="buttons"):
            yield Button("Probe", id="btn-probe")
            yield Button("Unduh", id="btn-download", variant="primary")
            yield Button("Tambah Antrean", id="btn-add")
            yield Button("Jalankan Antrean", id="btn-run")
            yield Button("Bersihkan", id="btn-clear")
        yield DataTable(id="queue")
        yield RichLog(id="log", highlight=True, markup=True)
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#queue", DataTable)
        table.add_columns("ID", "Status", "URL", "Hasil")
        self._refresh_table()
        self._log("UniverseDownloader TUI siap. Tempel URL lalu Enter/Unduh.")
        for u in self._initial_urls:
            self._add_to_queue(u)

    # -------------------------------------------------------------- util
    def _output(self) -> str:
        return self.query_one("#output", Input).value.strip() or "./downloads"

    def _log(self, msg: str) -> None:
        self.query_one("#log", RichLog).write(msg)

    def _refresh_table(self) -> None:
        q = _queue_for(self._output_dir if not self.is_running else self._output())
        table = self.query_one("#queue", DataTable)
        table.clear()
        for job in q.list():
            table.add_row(job.id, job.status, job.url,
                          job.result_path or job.error or "")

    def _add_to_queue(self, url: str) -> bool:
        url = (url or "").strip()
        if not url:
            return False
        try:
            validate_scheme(url)
        except ValueError as e:
            self._log(f"[red]ditolak: {e}[/red]")
            return False
        q = _queue_for(self._output())
        job = q.add(url, output_dir=self._output())
        self._log(f"antrean +{job.id} {url}")
        self._refresh_table()
        return True

    # -------------------------------------------------------------- event
    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "url":
            if self._add_to_queue(event.input.value):
                event.input.value = ""
        elif event.input.id == "output":
            self._log(f"folder output: {self._output()}")
            self._refresh_table()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        url = self.query_one("#url", Input).value.strip()
        if bid == "btn-add":
            if self._add_to_queue(url):
                self.query_one("#url", Input).value = ""
        elif bid == "btn-download":
            if url:
                self.download_worker([url])
                self.query_one("#url", Input).value = ""
            else:
                self._log("[yellow]isi URL dulu[/yellow]")
        elif bid == "btn-probe":
            if url:
                self.probe_worker(url)
            else:
                self._log("[yellow]isi URL dulu[/yellow]")
        elif bid == "btn-run":
            self.run_queue_worker()
        elif bid == "btn-clear":
            _queue_for(self._output()).clear()
            self._refresh_table()
            self._log("antrean dibersihkan")

    # ------------------------------------------------------------- worker
    @staticmethod
    def _fmt_probe(pr) -> str:
        return (f"probe [{pr.kind.value}] status={pr.status} "
                f"len={pr.content_length} range={pr.supports_range} "
                f"file={pr.filename} etag={pr.etag} error={pr.error}")

    async def _run_downloads(self, urls: list[str], job_ids: list[str] | None = None) -> None:
        out = self._output()
        q = _queue_for(out)
        for idx, url in enumerate(urls):
            job_id = job_ids[idx] if job_ids else None
            if job_id:
                q.update(job_id, status="downloading")
                self._refresh_table()
            self._log(f"mulai: {url}")
            last_pct = {"v": -1}

            def progress(done, total, _last=last_pct, _url=url):
                if not total:
                    return
                pct = int(done * 100 / total)
                if pct != _last["v"]:
                    _last["v"] = pct
                    self.call_from_thread(self._log, f"  {_url} {pct}% ({done}/{total})")

            try:
                res = await asyncio.to_thread(
                    lambda u=url: download(u, output_dir=out, timeout=60,
                                           progress=progress))
                self._log(f"[green]ok[/green] {res.path} ({res.bytes} byte, "
                          f"sha256 {res.sha256[:12]}…, kind={res.kind.value}, "
                          f"segments={res.segments}, retries={res.retries})")
                if job_id:
                    q.update(job_id, status="completed", result_path=res.path, error=None)
            except (DownloadError, UnsupportedSource) as e:
                self._log(f"[red]gagal[/red] {url}: {e}")
                if job_id:
                    q.update(job_id, status="failed", error=str(e))
            except Exception as e:  # jaring pengaman UI: tampilkan, jangan sembunyikan
                self._log(f"[red]error[/red] {url}: {type(e).__name__}: {e}")
                if job_id:
                    q.update(job_id, status="failed", error=str(e))
            self._refresh_table()

    # Worker didaftarkan lewat decorator di bawah kelas (lihat _register_workers).
    async def probe_worker(self, url: str) -> None:  # digantikan versi @work di bawah
        self._log(self._fmt_probe(await asyncio.to_thread(probe, url, timeout=20)))

    async def download_worker(self, urls: list[str]) -> None:
        await self._run_downloads(list(urls))

    async def run_queue_worker(self) -> None:
        q = _queue_for(self._output())
        jobs = q.list(status="queued")
        if not jobs:
            self._log("antrean kosong (status queued tidak ada)")
            return
        await self._run_downloads([j.url for j in jobs], [j.id for j in jobs])


def _register_workers() -> None:
    """Bungkus method async sebagai Textual worker (kompatibel 0.86–8.x)."""
    from textual import work

    UniverseDownloaderApp.probe_worker = work(UniverseDownloaderApp.probe_worker)  # type: ignore[assignment]
    UniverseDownloaderApp.download_worker = work(UniverseDownloaderApp.download_worker)  # type: ignore[assignment]
    UniverseDownloaderApp.run_queue_worker = work(UniverseDownloaderApp.run_queue_worker)  # type: ignore[assignment]


_register_workers()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="universedownloader-tui",
                                description="UniverseDownloader TUI (Textual).")
    p.add_argument("urls", nargs="*", help="URL awal untuk antrean")
    p.add_argument("-o", "--output", default="./downloads", help="folder output")
    args = p.parse_args(argv)
    UniverseDownloaderApp(output_dir=args.output, urls=args.urls).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
