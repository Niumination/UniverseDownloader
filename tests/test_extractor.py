"""Test M3 extractor memakai binary stub lokal (bukan yt-dlp asli).

Stub meniru kontrak CLI yang dipakai adapter: `-j` mengeluarkan JSON,
mode unduh menerima `-o` template lalu mencetak path berkas hasil
(`--print after_move:filepath`), dan `gallery-dl -g` mencetak daftar URL.
Dengan begitu jalur subprocess adapter terverifikasi tanpa bergantung
situs/versi extractor nyata di mesin penguji.
"""
import hashlib
import http.server
import os
import stat
import sys
import tempfile
import threading
import unittest

from universedownloader.download import download
from universedownloader.extractor import (
    ExtractorUnavailable, download_extracted, download_gallery, probe_extracted,
)

YT_STUB = r'''
import json, os, sys
args = sys.argv[1:]
if "-j" in args:
    print(json.dumps({"id": "abc123", "title": "Stub Video One", "ext": "mp4",
                      "extractor": "stub", "duration": 12}))
    raise SystemExit(0)
tpl = args[args.index("-o") + 1] if "-o" in args else "out.mp4"
dest = (tpl.replace("%(title).180B", "Stub Video One")
           .replace("[%(id)s]", "[abc123]")
           .replace("%(ext)s", "mp4"))
os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
with open(dest, "wb") as f:
    f.write(b"EXTRACTED-MP4-" * 1000)
print(dest)
'''

GALLERY_STUB = r'''
import sys
base = sys.argv[-1].rstrip("/")
print(base + "/img1.png")
print(base + "/img2.png")
'''

PAYLOAD = b"EXTRACTED-MP4-" * 1000


def write_exe(directory, name, body):
    p = os.path.join(directory, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write("#!" + sys.executable + "\n" + body)
    os.chmod(p, os.stat(p).st_mode | stat.S_IEXEC)
    return p


class PageHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, head=False):
        if "img1.png" in self.path:
            body, ct = b"\x89PNG\r\n\x1a\nIMG1" * 20, "image/png"
        elif "img2.png" in self.path:
            body, ct = b"\x89PNG\r\n\x1a\nIMG2" * 20, "image/png"
        else:
            body, ct = b"<html><body>no media here</body></html>", "text/html"
        self.send_response(200)
        self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def do_HEAD(self):
        self._send(head=True)

    def do_GET(self):
        self._send(head=False)


class TestExtractorStubs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        self.yt = write_exe(self.bin, "yt-stub", YT_STUB)
        self.gal = write_exe(self.bin, "gallery-stub", GALLERY_STUB)
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), PageHandler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def tearDown(self):
        self.srv.shutdown(); self.srv.server_close()

    def test_probe_and_download_stub(self):
        info = probe_extracted(self.base + "/watch", executable=self.yt)
        self.assertEqual(info["title"], "Stub Video One")
        self.assertEqual(info["extractor"], "stub")
        r = download_extracted(self.base + "/watch", self.tmp,
                               executable=self.yt, timeout=30)
        with open(r.path, "rb") as fh:
            self.assertEqual(fh.read(), PAYLOAD)
        self.assertEqual(hashlib.sha256(PAYLOAD).hexdigest(),
                         hashlib.sha256(open(r.path, "rb").read()).hexdigest())

    def test_missing_binary_unavailable(self):
        with self.assertRaises(ExtractorUnavailable):
            download_extracted(self.base + "/watch", self.tmp,
                               executable="/nonexistent/yt-dlp-x123")
        with self.assertRaises(ExtractorUnavailable):
            download_gallery(self.base + "/gal", self.tmp,
                             executable="/nonexistent/gallery-dl-x123")

    def test_gallery_stub_downloads_each_url(self):
        r = download_gallery(self.base + "/gal", self.tmp,
                             executable=self.gal, timeout=30)
        self.assertEqual(len(r.files), 2)
        self.assertEqual(r.segments, 2)
        with open(r.files[0], "rb") as fh:
            self.assertIn(b"IMG1", fh.read())
        with open(r.files[1], "rb") as fh:
            self.assertIn(b"IMG2", fh.read())

    def test_page_fallback_uses_extractor_auto(self):
        out = os.path.join(self.tmp, "pageout")
        r = download(self.base + "/watch", output_dir=out, timeout=10,
                     extractor_path=self.yt, write_metadata=False)
        with open(r.path, "rb") as fh:
            self.assertEqual(fh.read(), PAYLOAD)
        self.assertTrue(r.stream_note.startswith("yt-dlp"))


if __name__ == "__main__":
    unittest.main()
