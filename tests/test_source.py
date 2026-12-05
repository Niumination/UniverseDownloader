import unittest

from universedownloader.source import SourceKind, classify, detect_kind_from_url, validate_scheme


class TestSource(unittest.TestCase):
    def test_magnet(self):
        self.assertEqual(detect_kind_from_url("magnet:?xt=urn:btih:abc"), SourceKind.MAGNET)

    def test_streams(self):
        self.assertEqual(detect_kind_from_url("http://x/v.m3u8"), SourceKind.STREAM_HLS)
        self.assertEqual(detect_kind_from_url("http://x/v.mpd"), SourceKind.STREAM_DASH)
        self.assertEqual(classify("http://x/v", content_type="application/x-mpegURL"), SourceKind.STREAM_HLS)
        # Beberapa CDN (mis. Mux) memakai audio/mpegurl untuk playlist HLS;
        # itu harus stream-hls, bukan direct-file dari cabang audio/*.
        self.assertEqual(classify("http://x/v.m3u8", content_type="audio/mpegurl"), SourceKind.STREAM_HLS)
        self.assertEqual(classify("http://x/v", content_type="application/dash+xml"), SourceKind.STREAM_DASH)
        self.assertEqual(classify("http://x/v", body_sample=b"#EXTM3U\n#EXT-X-"), SourceKind.STREAM_HLS)

    def test_torrent(self):
        self.assertEqual(detect_kind_from_url("http://x/f.torrent"), SourceKind.TORRENT)
        self.assertEqual(classify("http://x/f", content_type="application/x-bittorrent"), SourceKind.TORRENT)

    def test_html_vs_file(self):
        self.assertEqual(classify("http://x/page", content_type="text/html"), SourceKind.WEB_PAGE)
        self.assertEqual(classify("http://x/f.bin", content_type="application/octet-stream"), SourceKind.DIRECT_FILE)
        self.assertEqual(classify("http://x/f.mp4", content_type="video/mp4"), SourceKind.DIRECT_FILE)

    def test_ftp_sftp(self):
        self.assertEqual(detect_kind_from_url("ftp://x/f"), SourceKind.FTP)
        self.assertEqual(detect_kind_from_url("sftp://x/f"), SourceKind.SFTP)

    def test_git_host_vs_raw_file(self):
        # Regresi uji-coba putaran 2: substring ".git" tidak boleh
        # menandai raw.githubusercontent.com sebagai repo git.
        self.assertEqual(
            detect_kind_from_url("https://raw.githubusercontent.com/python/cpython/main/README.rst"),
            SourceKind.DIRECT_FILE,
        )
        self.assertEqual(
            classify("https://raw.githubusercontent.com/python/cpython/main/LICENSE.txt",
                     content_type="text/plain; charset=utf-8"),
            SourceKind.DIRECT_FILE,
        )
        # Tanpa ekstensi + text/plain juga berkas langsung (bukan unknown).
        self.assertEqual(
            classify("https://raw.githubusercontent.com/python/cpython/main/LICENSE",
                     content_type="text/plain; charset=utf-8"),
            SourceKind.DIRECT_FILE,
        )
        self.assertEqual(detect_kind_from_url("https://github.com/python/cpython"), SourceKind.GIT)
        self.assertEqual(detect_kind_from_url("https://example.com/repo.git"), SourceKind.GIT)

    def test_validate_scheme_rejects_dangerous(self):
        with self.assertRaises(ValueError):
            validate_scheme("javascript:alert(1)")
        with self.assertRaises(ValueError):
            validate_scheme("file:///etc/passwd")
        self.assertEqual(validate_scheme("HTTPS://x/y"), "https")


if __name__ == "__main__":
    unittest.main()
