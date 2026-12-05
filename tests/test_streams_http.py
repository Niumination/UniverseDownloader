"""Integration test M2 memakai HTTP server lokal (stdlib). Tanpa internet."""
import hashlib
import http.server
import os
import tempfile
import threading
import unittest

from universedownloader.download import UnsupportedSource, download
from universedownloader.streams import parse_ftp_url, scan_page_candidates

SEG = {
    "low1.ts": b"LOWSEG1-" * 100,
    "low2.ts": b"LOWSEG2-" * 100,
    "high1.ts": b"HIGHSEG1-" * 100,
    "high2.ts": b"HIGHSEG2-" * 100,
    "high3.ts": b"HIGHSEG3-" * 100,
}
MASTER = (
    "#EXTM3U\n"
    '#EXT-X-STREAM-INF:BANDWIDTH=200000,RESOLUTION=640x360\nlow.m3u8\n'
    '#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=1280x720\nhigh.m3u8\n'
)


def media(name1, name2, name3=None):
    lines = ["#EXTM3U", "#EXT-X-TARGETDURATION:4", "#EXTINF:4.0,", name1,
             "#EXTINF:4.0,", name2]
    if name3:
        lines += ["#EXTINF:4.0,", name3]
    lines.append("#EXT-X-ENDLIST")
    return ("\n".join(lines) + "\n").encode()


HIGH = media("high1.ts", "high2.ts", "high3.ts")
LOW = media("low1.ts", "low2.ts")
DRM = (
    b"#EXTM3U\n"
    b'#EXT-X-KEY:METHOD=SAMPLE-AES,URI="key.bin"\n'
    b"#EXT-X-TARGETDURATION:4\n#EXTINF:4.0,\nhigh1.ts\n#EXT-X-ENDLIST\n"
)
MPD = b"""<?xml version="1.0"?>
<MPD mediaPresentationDuration="PT6S" xmlns="urn:mpeg:dash:schema:mpd:2011">
 <Period>
  <AdaptationSet mimeType="video/mp4">
   <Representation id="v200" bandwidth="200000"><SegmentTemplate timescale="1" duration="2" startNumber="1" initialization="vinit-$RepresentationID$.mp4" media="vseg-$RepresentationID$-$Number$.m4s"/></Representation>
   <Representation id="v800" bandwidth="800000"><SegmentTemplate timescale="1" duration="2" startNumber="1" initialization="vinit-$RepresentationID$.mp4" media="vseg-$RepresentationID$-$Number$.m4s"/></Representation>
  </AdaptationSet>
  <AdaptationSet mimeType="audio/mp4">
   <Representation id="a64" bandwidth="64000"><SegmentTemplate timescale="1" duration="2" startNumber="1" initialization="ainit-$RepresentationID$.mp4" media="aseg-$RepresentationID$-$Number$.m4s"/></Representation>
  </AdaptationSet>
 </Period>
</MPD>
"""


def dash_body(path):
    if path.startswith("vinit-"):
        return b"VINIT-" + path.encode() + b"-" * 50
    if path.startswith("ainit-"):
        return b"AINIT-" + path.encode() + b"-" * 50
    if path.startswith("vseg-"):
        return b"VSEG-" + path.encode() + b"-" * 50
    if path.startswith("aseg-"):
        return b"ASEG-" + path.encode() + b"-" * 50
    return None


def route(path):
    """Kembalikan (body, content_type) atau None -> 404."""
    p = path.split("?")[0].lstrip("/")
    if p == "master.m3u8":
        return MASTER.encode(), "application/x-mpegURL"
    if p == "high.m3u8":
        return HIGH, "application/x-mpegURL"
    if p == "low.m3u8":
        return LOW, "application/x-mpegURL"
    if p == "drm.m3u8":
        return DRM, "application/x-mpegURL"
    if p == "video.mpd":
        return MPD, "application/dash+xml"
    if p == "page":
        html = ('<html><body><script>var cfg={"file":"/master.m3u8"};</script>'
                '</body></html>').encode()
        return html, "text/html"
    if p == "feed.xml":
        body = (
            '<?xml version="1.0"?><rss version="2.0"><channel><item>'
            '<title>x</title><enclosure url="/small.txt" type="text/plain"/>'
            '</item></channel></rss>'
        ).encode()
        return body, "application/rss+xml"
    if p == "small.txt":
        return b"feed enclosure payload\n" * 50, "text/plain"
    if p in SEG:
        return SEG[p], "video/mp2t"
    b = dash_body(p)
    if b is not None:
        return b, "video/mp4"
    return None


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, head=False):
        r = route(self.path)
        if r is None:
            self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers(); return
        body, ct = r
        self.send_response(200)
        self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def do_HEAD(self):
        self._send(head=True)

    def do_GET(self):
        # Range tidak dibutuhkan adapter stream; probe GET-range kecil
        # diabaikan server uji ini (body penuh dikembalikan).
        self._send(head=False)


def make_server():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


class TestStreams(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.srv, self.port = make_server()

    def tearDown(self):
        self.srv.shutdown(); self.srv.server_close()

    def url(self, p):
        return f"http://127.0.0.1:{self.port}/{p}"

    def test_hls_master_picks_highest_and_concats(self):
        r = download(self.url("master.m3u8"), output_dir=self.tmp, timeout=10, write_metadata=False)
        expect = SEG["high1.ts"] + SEG["high2.ts"] + SEG["high3.ts"]
        with open(r.path, "rb") as fh:
            self.assertEqual(fh.read(), expect)
        self.assertEqual(r.kind.value, "stream-hls")
        self.assertEqual(r.segments, 3)
        self.assertFalse(r.partial)
        self.assertEqual(r.sha256, hashlib.sha256(expect).hexdigest())

    def test_hls_max_segments_partial(self):
        r = download(self.url("master.m3u8"), output_dir=os.path.join(self.tmp, "p"),
                     timeout=10, max_segments=2, write_metadata=False)
        expect = SEG["high1.ts"] + SEG["high2.ts"]
        with open(r.path, "rb") as fh:
            self.assertEqual(fh.read(), expect)
        self.assertTrue(r.partial)
        self.assertEqual(r.segments, 2)

    def test_hls_drm_rejected_no_file(self):
        out = os.path.join(self.tmp, "drm")
        with self.assertRaises(UnsupportedSource):
            download(self.url("drm.m3u8"), output_dir=out, timeout=10, write_metadata=False)
        self.assertFalse(os.path.exists(os.path.join(out, "drm.ts")))

    def test_dash_template_best_video_plus_audio_separate(self):
        r = download(self.url("video.mpd"), output_dir=self.tmp, timeout=10, write_metadata=False)
        # Segmen/tag palsu bukan MP4 valid -> mux ffmpeg gagal secara aman,
        # berkas video menjadi utama dan audio tetap terpisah.
        expect_v = dash_body("vinit-v800.mp4") + b"".join(
            dash_body(f"vseg-v800-{n}.m4s") for n in (1, 2, 3))
        expect_a = dash_body("ainit-a64.mp4") + b"".join(
            dash_body(f"aseg-a64-{n}.m4s") for n in (1, 2, 3))
        with open(r.path, "rb") as fh:
            data = fh.read()
        if r.stream_note == "dash-muxed-ffmpeg-copy":
            self.assertTrue(data)  # lingkungan dengan mux sukses
        else:
            self.assertEqual(data, expect_v)
            audio_files = [f for f in os.listdir(self.tmp) if "_audio" in f]
            self.assertEqual(len(audio_files), 1)
            with open(os.path.join(self.tmp, audio_files[0]), "rb") as fh:
                self.assertEqual(fh.read(), expect_a)
        self.assertEqual(r.kind.value, "stream-dash")

    def test_page_scan_follows_stream_candidate(self):
        r = download(self.url("page"), output_dir=self.tmp, timeout=10, write_metadata=False)
        expect = SEG["high1.ts"] + SEG["high2.ts"] + SEG["high3.ts"]
        with open(r.path, "rb") as fh:
            self.assertEqual(fh.read(), expect)

    def test_feed_enclosure_downloads_file(self):
        r = download(self.url("feed.xml"), output_dir=self.tmp, timeout=10, write_metadata=False)
        with open(r.path, "rb") as fh:
            self.assertEqual(fh.read(), b"feed enclosure payload\n" * 50)


class TestParseHelpers(unittest.TestCase):
    def test_scan_prioritizes_stream_over_file(self):
        html = '<video src="/a.mp4"></video><script>{"file":"/s.m3u8"}</script>'
        cands = scan_page_candidates(html, "http://x.test/page")
        self.assertEqual(cands[0], "http://x.test/s.m3u8")

    def test_parse_ftp_url(self):
        u = parse_ftp_url("ftp://alice:secret@ftp.example:2121/pub/f.bin")
        self.assertEqual(u["host"], "ftp.example")
        self.assertEqual(u["port"], 2121)
        self.assertEqual(u["username"], "alice")
        self.assertEqual(u["path"], "/pub/f.bin")


if __name__ == "__main__":
    unittest.main()
