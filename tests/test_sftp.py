"""Test adapter SFTP tanpa jaringan: klien palsu menyuntikkan isi remote.

Yang diuji nyata: parsing URL, resume dari `.part` (offset dipakai sebagai
titik mulai remote), verifikasi ukuran, atomic rename, pembatalan, dan
konversi error engine (SftpCancelled -> DownloadCancelled, SftpUnavailable
-> UnsupportedSource) lewat `download()`.
"""
import os
import tempfile
import types
import unittest
from unittest import mock

from universedownloader.download import (
    DownloadCancelled, UnsupportedSource, download,
)
from universedownloader.sftp import (
    SftpCancelled, SftpError, SftpUnavailable, download_sftp, parse_sftp_url,
)

DATA = b"sftp-remote-file-" * 3000


class FakeRemote:
    def __init__(self, data):
        self.data = data
        self.pos = 0
        self.reads = []

    def seek(self, off):
        self.pos = off
        return off

    def read(self, n):
        self.reads.append((self.pos, n))
        chunk = self.data[self.pos:self.pos + n]
        self.pos += len(chunk)
        return chunk

    def close(self):
        pass


class FakeSftp:
    def __init__(self, data, path="/remote/file.bin"):
        self.data = data
        self.path = path
        self.closed = False
        self.remote = None

    def stat(self, path):
        if path != self.path:
            raise FileNotFoundError(path)
        return types.SimpleNamespace(st_size=len(self.data))

    def open(self, path, mode="rb"):
        if path != self.path:
            raise FileNotFoundError(path)
        self.remote = FakeRemote(self.data)
        return self.remote

    def close(self):
        self.closed = True


class FakeSSH:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


def factory_for(data, holder=None, path="/remote/file.bin"):
    def factory(info, timeout):
        sftp = FakeSftp(data, path)
        ssh = FakeSSH()
        if holder is not None:
            holder["sftp"], holder["ssh"], holder["info"] = sftp, ssh, info
        return sftp, ssh
    return factory


class TestParseUrl(unittest.TestCase):
    def test_parse_credentials_and_port(self):
        info = parse_sftp_url("sftp://user:p%40ss@host.example:2222/var/tmp/x.bin")
        self.assertEqual(info["host"], "host.example")
        self.assertEqual(info["port"], 2222)
        self.assertEqual(info["username"], "user")
        self.assertEqual(info["password"], "p@ss")
        self.assertEqual(info["path"], "/var/tmp/x.bin")

    def test_default_port_and_rejections(self):
        self.assertEqual(parse_sftp_url("sftp://h/f.bin")["port"], 22)
        with self.assertRaises(SftpError):
            parse_sftp_url("https://h/f.bin")
        with self.assertRaises(SftpError):
            parse_sftp_url("sftp://h/dir/")
        with self.assertRaises(SftpError):
            parse_sftp_url("sftp:///f.bin")


class TestDownloadSftp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.dest = os.path.join(self.tmp, "file.bin")

    def test_full_download_and_atomic_rename(self):
        holder = {}
        seen = []
        res = download_sftp(
            "sftp://host/remote/file.bin", self.dest,
            client_factory=factory_for(DATA, holder),
            progress=lambda d, t: seen.append((d, t)),
        )
        self.assertEqual(res.total_bytes, len(DATA))
        self.assertFalse(res.resumed)
        with open(self.dest, "rb") as fh:
            self.assertEqual(fh.read(), DATA)
        self.assertFalse(os.path.exists(self.dest + ".part"))
        self.assertEqual(seen[-1], (len(DATA), len(DATA)))
        self.assertTrue(holder["sftp"].closed, "klien SFTP harus ditutup")
        self.assertTrue(holder["ssh"].closed, "transport SSH harus ditutup")

    def test_resume_starts_at_part_offset(self):
        part = self.dest + ".part"
        half = len(DATA) // 2
        with open(part, "wb") as fh:
            fh.write(DATA[:half])
        holder = {}
        res = download_sftp("sftp://host/remote/file.bin", self.dest,
                            client_factory=factory_for(DATA, holder))
        self.assertTrue(res.resumed)
        self.assertEqual(res.total_bytes, len(DATA))
        with open(self.dest, "rb") as fh:
            self.assertEqual(fh.read(), DATA)
        first_pos, _ = holder["sftp"].remote.reads[0]
        self.assertEqual(first_pos, half, "resume harus mulai di offset .part")

    def test_size_mismatch_raises_and_keeps_part(self):
        class ShortSftp(FakeSftp):
            def stat(self, path):
                return types.SimpleNamespace(st_size=len(self.data) + 10)

        def factory(info, timeout):
            return ShortSftp(DATA), FakeSSH()

        with self.assertRaises(SftpError):
            download_sftp("sftp://host/remote/file.bin", self.dest, client_factory=factory)
        self.assertTrue(os.path.exists(self.dest + ".part"))

    def test_cancel_keeps_part(self):
        class Token:
            def __init__(self):
                self.n = 0

            def is_cancelled(self):
                return self.n >= 1

            def raise_if_cancelled(self):
                self.n += 1
                if self.n >= 2:
                    raise SftpCancelled("batal")

        with self.assertRaises(SftpCancelled):
            download_sftp("sftp://host/remote/file.bin", self.dest,
                          client_factory=factory_for(DATA), cancel=Token())
        self.assertTrue(os.path.exists(self.dest + ".part"))

    def test_stale_bigger_part_restarts(self):
        part = self.dest + ".part"
        with open(part, "wb") as fh:
            fh.write(DATA + b"extra-stale-bytes")
        res = download_sftp("sftp://host/remote/file.bin", self.dest,
                            client_factory=factory_for(DATA))
        self.assertFalse(res.resumed)
        with open(self.dest, "rb") as fh:
            self.assertEqual(fh.read(), DATA)

    def test_complete_part_is_renamed_without_transfer(self):
        part = self.dest + ".part"
        with open(part, "wb") as fh:
            fh.write(DATA)
        holder = {}
        res = download_sftp("sftp://host/remote/file.bin", self.dest,
                            client_factory=factory_for(DATA, holder))
        self.assertTrue(res.resumed)
        self.assertIsNone(holder["sftp"].remote, "tidak boleh ada transfer ulang")
        with open(self.dest, "rb") as fh:
            self.assertEqual(fh.read(), DATA)


class TestEngineRouting(unittest.TestCase):
    """`download()` harus menerjemahkan error SFTP ke bahasa engine."""

    def test_unavailable_becomes_unsupported(self):
        with mock.patch("universedownloader.sftp.download_sftp",
                        side_effect=SftpUnavailable("paramiko tidak terpasang")):
            with self.assertRaises(UnsupportedSource):
                download("sftp://host/remote/file.bin",
                         output_dir=tempfile.mkdtemp(), write_metadata=False)

    def test_cancel_becomes_download_cancelled(self):
        with mock.patch("universedownloader.sftp.download_sftp",
                        side_effect=SftpCancelled("batal")):
            with self.assertRaises(DownloadCancelled) as ctx:
                download("sftp://host/remote/file.bin",
                         output_dir=tempfile.mkdtemp(), write_metadata=False)
            self.assertTrue(ctx.exception.resumable)

    def test_resumed_flag_propagates_to_engine_result(self):
        """Regresi: `resumed` dari adapter harus ikut di DownloadResult."""
        from pathlib import Path

        from universedownloader.sftp import SftpResult

        out = tempfile.mkdtemp()
        payload = b"resume-flag" * 100

        def fake(url, dest, **kw):
            Path(dest).write_bytes(payload)
            return SftpResult(path=Path(dest), total_bytes=len(payload),
                              resumed=True, note="sftp host:22")

        with mock.patch("universedownloader.sftp.download_sftp", side_effect=fake):
            res = download("sftp://host/remote/file.bin", output_dir=out,
                           write_metadata=False)
        self.assertTrue(res.resumed)
        self.assertEqual(res.bytes, len(payload))
        self.assertIn("sftp", res.stream_note)


if __name__ == "__main__":
    unittest.main()
