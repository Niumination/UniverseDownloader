"""Test pembatalan (Batal/Pause) — HTTP server lambat lokal, tanpa internet.

Membuktikan tiga hal yang dijanjikan tombol Batal:
1. single-stream berhenti cepat dan `.part` dipertahankan (resumable=True),
2. resume berikutnya menyelesaikan berkas utuh dengan hash benar,
3. multi-segmen membuang `.part` berongga (resumable=False) supaya tidak
   terbaca sebagai berkas lengkap.
"""
import hashlib
import http.server
import os
import tempfile
import threading
import time
import unittest

from universedownloader.download import (
    CancelToken, DownloadCancelled, download,
)

PAYLOAD = os.urandom(64 * 1024) + b"cancel-marker" + os.urandom(64 * 1024)
PAYLOAD = PAYLOAD * 16                      # ~2 MB, di atas SEGMENT_THRESHOLD
NAME = "slow.bin"
BIG = len(PAYLOAD) > 1024 * 1024            # syarat multi-segmen


class SlowHandler(http.server.BaseHTTPRequestHandler):
    payload = PAYLOAD
    name = NAME
    chunk = 8 * 1024
    delay = 0.004

    def log_message(self, *a):
        pass

    def _headers(self, status, length, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Disposition", f'attachment; filename="{self.name}"')
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()

    def do_HEAD(self):
        self._headers(200, len(self.payload))

    def do_GET(self):
        rng = self.headers.get("Range")
        start, end = 0, len(self.payload) - 1
        status = 200
        if rng and rng.startswith("bytes="):
            spec = rng[len("bytes="):]
            a, _, b = spec.partition("-")
            try:
                start = int(a) if a else 0
                end = int(b) if b else end
            except ValueError:
                start, end = 0, len(self.payload) - 1
            end = min(end, len(self.payload) - 1)
            status = 206
        body = self.payload[start:end + 1]
        extra = {"Content-Range": f"bytes {start}-{end}/{len(self.payload)}"} if status == 206 else None
        self._headers(status, len(body), extra)
        try:
            for i in range(0, len(body), self.chunk):
                self.wfile.write(body[i:i + self.chunk])
                self.wfile.flush()
                time.sleep(self.delay)
        except (BrokenPipeError, ConnectionResetError):
            pass


def make_server(handler):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


class TestCancel(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.srv, self.port = make_server(SlowHandler)
        self.url = f"http://127.0.0.1:{self.port}/{NAME}"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def test_single_stream_cancel_keeps_part_for_resume(self):
        token = CancelToken()
        first = {"done": False}

        def progress(done, total, _tok=token, _flag=first):
            if not _flag["done"] and done > 0:
                _flag["done"] = True
                _tok.cancel()

        sub = os.path.join(self.tmp, "single")
        with self.assertRaises(DownloadCancelled) as ctx:
            download(self.url, output_dir=sub, connections=1, timeout=20,
                     progress=progress, cancel=token, write_metadata=False)
        self.assertTrue(ctx.exception.resumable)
        part = os.path.join(sub, NAME + ".part")
        self.assertTrue(os.path.exists(part), "`.part` harus dipertahankan untuk resume")
        self.assertGreater(os.path.getsize(part), 0)
        self.assertFalse(os.path.exists(os.path.join(sub, NAME)))

        # Resume tanpa token batal: berkas utuh.
        r = download(self.url, output_dir=sub, connections=1, timeout=20,
                     write_metadata=False)
        self.assertTrue(r.resumed)
        self.assertEqual(r.bytes, len(PAYLOAD))
        self.assertEqual(r.sha256, hashlib.sha256(PAYLOAD).hexdigest())
        with open(r.path, "rb") as fh:
            self.assertEqual(fh.read(), PAYLOAD)

    @unittest.skipUnless(BIG, "payload terlalu kecil untuk multi-segmen")
    def test_multiseg_cancel_discards_holey_part(self):
        # Server diperlambat supaya pembatalan pasti jatuh di tengah segmen
        # (callback progres multi-segmen hanya terpanggil setelah satu segmen
        # utuh, jadi timer thread lebih deterministik daripada progres).
        class Slower(SlowHandler):
            delay = 0.008

        srv, port = make_server(Slower)
        try:
            token = CancelToken()

            def canceller():
                time.sleep(0.05)
                token.cancel()

            t = threading.Thread(target=canceller, daemon=True)
            sub = os.path.join(self.tmp, "multi")
            t.start()
            with self.assertRaises(DownloadCancelled) as ctx:
                download(f"http://127.0.0.1:{port}/{NAME}", output_dir=sub,
                         connections=4, timeout=20, cancel=token, write_metadata=False)
            t.join()
            self.assertFalse(ctx.exception.resumable)
            self.assertFalse(os.path.exists(os.path.join(sub, NAME + ".part")),
                             "`.part` berongga tidak boleh tertinggal")
            self.assertFalse(os.path.exists(os.path.join(sub, NAME)))
        finally:
            srv.shutdown()
            srv.server_close()

    def test_precancelled_token_fails_fast(self):
        token = CancelToken()
        token.cancel()
        with self.assertRaises(DownloadCancelled):
            download(self.url, output_dir=os.path.join(self.tmp, "pre"),
                     connections=1, timeout=5, cancel=token, write_metadata=False)


if __name__ == "__main__":
    unittest.main()
