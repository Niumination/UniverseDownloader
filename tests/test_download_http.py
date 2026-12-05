"""Integration test memakai HTTP server lokal (stdlib). Tidak butuh internet."""
import hashlib
import http.server
import os
import tempfile
import threading
import unittest

from universedownloader.download import DownloadError, UnsupportedSource, download
from universedownloader.probe import probe
from universedownloader.source import SourceKind

PAYLOAD = (b"UniverseDownloader-M1-" + os.urandom(0) + b"0123456789" * 200_000)  # ~2 MB
SMALL = b"hello world, universal downloader" * 3
NAME = "file.bin"


class Handler(http.server.BaseHTTPRequestHandler):
    payload = PAYLOAD
    support_range = True
    name = NAME

    def log_message(self, *a):
        pass

    def _send(self, body, status=200, extra=None, head=False):
        self.send_response(status)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Accept-Ranges", "bytes" if self.support_range else "none")
        self.send_header("Content-Disposition", f'attachment; filename="{self.name}"')
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def do_HEAD(self):
        self._send(self.payload, head=True)

    def do_GET(self):
        rng = self.headers.get("Range")
        if self.support_range and rng and rng.startswith("bytes="):
            spec = rng[len("bytes="):]
            start_s, _, end_s = spec.partition("-")
            try:
                start = int(start_s) if start_s else 0
                end = int(end_s) if end_s else len(self.payload) - 1
            except ValueError:
                start, end = 0, len(self.payload) - 1
            end = min(end, len(self.payload) - 1)
            chunk = self.payload[start:end + 1]
            self.send_response(206)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(chunk)))
            self.send_header("Content-Range", f"bytes {start}-{end}/{len(self.payload)}")
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            self.wfile.write(chunk)
            return
        self._send(self.payload)


def make_server(handler):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, srv.server_address[1]


class TestProbe(unittest.TestCase):
    def test_probe_detects_length_and_range_and_filename(self):
        srv, port = make_server(Handler)
        try:
            pr = probe(f"http://127.0.0.1:{port}/{NAME}", timeout=5)
            self.assertIsNone(pr.error)
            self.assertEqual(pr.content_length, len(PAYLOAD))
            self.assertTrue(pr.accept_ranges)
            self.assertTrue(pr.supports_range)
            self.assertEqual(pr.filename, NAME)
            self.assertIn(pr.kind, (SourceKind.DIRECT_FILE, SourceKind.UNKNOWN))
        finally:
            srv.shutdown(); srv.server_close()


class TestDownload(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.srv, self.port = make_server(Handler)
        self.url = f"http://127.0.0.1:{self.port}/{NAME}"

    def tearDown(self):
        self.srv.shutdown(); self.srv.server_close()

    def test_single_and_multi_download_verified(self):
        # force single-stream
        r1 = download(self.url, output_dir=self.tmp, connections=1, timeout=10, write_metadata=False)
        self.assertEqual(r1.bytes, len(PAYLOAD))
        self.assertTrue(r1.verified_size)
        self.assertEqual(r1.sha256, hashlib.sha256(PAYLOAD).hexdigest())
        self.assertEqual(open(r1.path, "rb").read(), PAYLOAD)
        self.assertFalse(os.path.exists(r1.path + ".part"))  # atomic rename

        # multi-segment
        sub = os.path.join(self.tmp, "multi")
        r2 = download(self.url, output_dir=sub, connections=8, timeout=10, write_metadata=False)
        self.assertEqual(r2.bytes, len(PAYLOAD))
        self.assertGreaterEqual(r2.segments, 1)
        with open(r2.path, "rb") as fh:
            self.assertEqual(fh.read(), PAYLOAD)
        self.assertEqual(r2.sha256, r1.sha256)

    def test_resume_from_part(self):
        dest = os.path.join(self.tmp, NAME)
        part = dest + ".part"
        half = len(PAYLOAD) // 2
        with open(part, "wb") as f:
            f.write(PAYLOAD[:half])
        r = download(self.url, output_dir=self.tmp, connections=1, timeout=10, write_metadata=False)
        self.assertTrue(r.resumed)
        self.assertEqual(open(r.path, "rb").read(), PAYLOAD)
        self.assertEqual(r.sha256, hashlib.sha256(PAYLOAD).hexdigest())

    def test_checksum(self):
        good = hashlib.sha256(PAYLOAD).hexdigest()
        r = download(self.url, output_dir=os.path.join(self.tmp, "a"), timeout=10,
                     checksum="sha256", expected_checksum=good, write_metadata=False)
        self.assertTrue(r.verified_checksum)
        with self.assertRaises(DownloadError):
            download(self.url, output_dir=os.path.join(self.tmp, "b"), timeout=10,
                     checksum="sha256", expected_checksum="0" * 64, write_metadata=False)

    def test_no_range_fallback_single(self):
        class NoRange(Handler):
            support_range = False
        srv, port = make_server(NoRange)
        try:
            r = download(f"http://127.0.0.1:{port}/{NAME}", output_dir=self.tmp,
                         connections=8, timeout=10, write_metadata=False)
            self.assertEqual(open(r.path, "rb").read(), PAYLOAD)
            self.assertEqual(r.segments, 1)
        finally:
            srv.shutdown(); srv.server_close()

    def test_drop_mid_download_retries_and_resumes(self):
        # Regresi putaran-2: koneksi putus di tengah single-stream harus
        # terdeteksi sebagai short read, lalu retry+Range melanjutkan,
        # bukan selesai palsu dengan file terpotong.
        class Drop(Handler):
            dropped = False

            def do_GET(self):
                rng = self.headers.get("Range")
                if not Drop.dropped and not rng:
                    Drop.dropped = True
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Length", str(len(PAYLOAD)))
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("Content-Disposition", f'attachment; filename="{NAME}"')
                    self.end_headers()
                    self.wfile.write(PAYLOAD[:300000])
                    self.wfile.flush()
                    self.close_connection = True
                    try:
                        self.connection.close()
                    except Exception:
                        pass
                    return
                return Handler.do_GET(self)

        srv, port = make_server(Drop)
        try:
            r = download(f"http://127.0.0.1:{port}/{NAME}",
                         output_dir=os.path.join(self.tmp, "drop"),
                         connections=1, retry=5, timeout=10, write_metadata=False)
            with open(r.path, "rb") as fh:
                self.assertEqual(fh.read(), PAYLOAD)
            self.assertEqual(r.bytes, len(PAYLOAD))
            self.assertTrue(r.verified_size)
            self.assertEqual(r.sha256, hashlib.sha256(PAYLOAD).hexdigest())
            self.assertGreaterEqual(r.retries, 1)  # penghitung retry terisi nyata
        finally:
            srv.shutdown(); srv.server_close()

    def test_unsupported_web_page(self):
        class Html(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass
            def do_HEAD(self):
                self._h()
            def do_GET(self):
                self._h()
                self.wfile.write(b"<html>hi</html>")
            def _h(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", "15")
                self.end_headers()
        srv, port = make_server(Html)
        try:
            with self.assertRaises(UnsupportedSource):
                # Extractor dimatikan eksplisit agar uji ini deterministik
                # (tidak bergantung binary yt-dlp terpasang di mesin).
                download(f"http://127.0.0.1:{port}/page", output_dir=self.tmp, timeout=10,
                         use_extractor=False)
        finally:
            srv.shutdown(); srv.server_close()


if __name__ == "__main__":
    unittest.main()
