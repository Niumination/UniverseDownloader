"""Test adapter git: clone repo lokal sungguhan + routing engine.

Repo sumber dibuat di direktori sementara (bukan jaringan), jadi test ini
membuktikan `git clone` benar-benar berjalan tanpa bergantung GitHub.
Routing `download()` diuji dengan mem-patch `download_git` supaya tidak
menyentuh internet sama sekali.
"""
import os
import subprocess
import tempfile
import unittest
from unittest import mock

from universedownloader.download import DownloadError, download, download_git
from universedownloader.source import SourceKind, detect_kind_from_url


def _git(*args, cwd):
    return subprocess.run(
        ["git", "-c", "user.email=test@example.invalid", "-c", "user.name=Uji",
         *args],
        cwd=cwd, capture_output=True, text=True, check=True,
    )


class TestGitAdapter(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.src = os.path.join(self.root, "repo-sumber")
        os.makedirs(self.src)
        _git("init", "-q", cwd=self.src)
        with open(os.path.join(self.src, "README.md"), "w", encoding="utf-8") as fh:
            fh.write("# repo uji\n")
        with open(os.path.join(self.src, "data.bin"), "wb") as fh:
            fh.write(b"x" * 4096)
        _git("add", "-A", cwd=self.src)
        _git("commit", "-q", "-m", "awal", cwd=self.src)
        self.out = os.path.join(self.root, "out")
        os.makedirs(self.out)

    def test_download_git_clones_local_repo(self):
        res = download_git(f"file://{self.src}", self.out, write_metadata=False)
        self.assertEqual(res.kind, SourceKind.GIT)
        self.assertEqual(res.filename, "repo-sumber")
        self.assertTrue(os.path.isdir(os.path.join(res.path, ".git")))
        with open(os.path.join(res.path, "README.md"), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "# repo uji\n")
        # Byte dihitung dari isi kerja, bukan objek .git.
        self.assertGreaterEqual(res.bytes, 4096)

    def test_existing_repo_is_pulled_not_recloned(self):
        first = download_git(f"file://{self.src}", self.out, write_metadata=False)
        with open(os.path.join(self.src, "baru.txt"), "w", encoding="utf-8") as fh:
            fh.write("tambahan\n")
        _git("add", "-A", cwd=self.src)
        _git("commit", "-q", "-m", "tambahan", cwd=self.src)
        second = download_git(f"file://{self.src}", self.out, write_metadata=False)
        self.assertEqual(first.path, second.path)
        self.assertTrue(os.path.exists(os.path.join(second.path, "baru.txt")),
                        "repo lama harus di-pull, bukan dilewati")

    def test_git_failure_raises_download_error(self):
        with self.assertRaises(DownloadError):
            download_git(f"file://{os.path.join(self.root, 'tidak-ada')}",
                         self.out, write_metadata=False)

    def test_engine_routes_github_url_to_git(self):
        fake = mock.Mock()
        fake.return_value = mock.Mock(path="/tmp/x", bytes=1, kind=SourceKind.GIT,
                                      filename="repo", segments=1,
                                      to_json=lambda: {})
        with mock.patch("universedownloader.download.download_git", fake):
            download("https://github.com/Niumination/UniverseDownloader",
                     output_dir=self.out, write_metadata=False)
        fake.assert_called_once()
        self.assertEqual(fake.call_args[0][0],
                         "https://github.com/Niumination/UniverseDownloader")

    def test_detect_kind_git_only_on_real_hosts(self):
        self.assertEqual(detect_kind_from_url("https://github.com/a/b"), SourceKind.GIT)
        self.assertEqual(detect_kind_from_url("https://contoh.dev/a/b.git"), SourceKind.GIT)
        # Jebakan lama: ".git" sebagai bagian nama bukan repo.
        self.assertNotEqual(
            detect_kind_from_url("https://raw.githubusercontent.com/u/r/main/.github/ci.yml"),
            SourceKind.GIT,
        )


if __name__ == "__main__":
    unittest.main()
