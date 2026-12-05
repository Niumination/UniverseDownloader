"""Test TUI memakai Textual pilot (headless). Dilewati bila textual absen.

Di sistem tanpa textual, suite utama tetap hijau lewat skip ini; jalur
penuh dijalankan di venv yang memasang extra `tui` proyek.
"""
import http.server
import importlib.util
import os
import tempfile
import threading
import unittest

PAYLOAD = b"TUI-PILOT-PAYLOAD-" * 5000


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, head=False):
        body = PAYLOAD if "file.bin" in self.path else b"<html>hi</html>"
        ct = "application/octet-stream" if "file.bin" in self.path else "text/html"
        self.send_response(200)
        self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(body)))
        if "file.bin" in self.path:
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Disposition", 'attachment; filename="file.bin"')
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def do_HEAD(self):
        self._send(head=True)

    def do_GET(self):
        self._send(head=False)


def _start_server():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


HAS_TEXTUAL = importlib.util.find_spec("textual") is not None


@unittest.skipUnless(HAS_TEXTUAL, "textual tidak terpasang (extra tui belum diinstall)")
class TestTuiPilot(unittest.IsolatedAsyncioTestCase):
    async def test_download_and_queue_via_pilot(self):
        from textual.widgets import DataTable, Input

        from universedownloader.queue import Queue
        from universedownloader.tui import UniverseDownloaderApp

        srv, port = _start_server()
        tmp = tempfile.mkdtemp()
        url = f"http://127.0.0.1:{port}/file.bin"
        try:
            app = UniverseDownloaderApp(output_dir=tmp)
            async with app.run_test() as pilot:
                # 1) Ketik URL lalu Enter -> masuk antrean persisten.
                inp = app.query_one("#url", Input)
                inp.value = url
                await pilot.press("enter")
                await pilot.pause()
                qpath = os.path.join(tmp, ".universedownloader", "queue.json")
                self.assertTrue(os.path.exists(qpath))
                self.assertEqual(len(Queue(qpath).list()), 1)
                table = app.query_one("#queue", DataTable)
                self.assertEqual(table.row_count, 1)

                # 2) Klik Unduh pada URL yang sama -> berkas utuh terunduh.
                inp.value = url
                await pilot.click("#btn-download")
                dest = os.path.join(tmp, "file.bin")
                for _ in range(60):
                    await pilot.pause(0.25)
                    if os.path.exists(dest):
                        break
                self.assertTrue(os.path.exists(dest), "berkas hasil pilot tidak muncul")
                with open(dest, "rb") as fh:
                    self.assertEqual(fh.read(), PAYLOAD)
        finally:
            srv.shutdown(); srv.server_close()


if __name__ == "__main__":
    unittest.main()
