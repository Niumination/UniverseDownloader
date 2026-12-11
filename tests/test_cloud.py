"""Sumber cloud: deteksi provider + normalisasi tautan langsung (tanpa jaringan)."""
from __future__ import annotations

import pytest

from universedownloader.cloud import detect_cloud_provider, normalize_cloud_url
from universedownloader.download import UnsupportedSource
from universedownloader.cloud import download_cloud


def test_detect_provider():
    assert detect_cloud_provider("https://www.dropbox.com/s/abc/file.zip") == "dropbox"
    assert detect_cloud_provider("https://drive.google.com/file/d/abc/view") == "google-drive"
    assert detect_cloud_provider("https://mega.nz/file/abc") == "mega"
    assert detect_cloud_provider("https://example.com/file.bin") is None


def test_normalize_gdrive():
    got = normalize_cloud_url("https://drive.google.com/file/d/1AbCdEfGhIjK/view?usp=sharing")
    assert got == "https://drive.google.com/uc?export=download&id=1AbCdEfGhIjK"


def test_normalize_dropbox():
    got = normalize_cloud_url("https://www.dropbox.com/s/abc/file.zip?dl=0")
    assert got == "https://www.dropbox.com/s/abc/file.zip?dl=1"
    same = "https://www.dropbox.com/s/abc/file.zip?dl=1"
    assert normalize_cloud_url(same) == same


def test_normalize_onedrive():
    got = normalize_cloud_url("https://1drv.ms/u/s!abc")
    assert got.endswith("download=1")
    already = "https://onedrive.live.com/download?cid=1&resid=2"
    assert normalize_cloud_url(already) == already


def test_normalize_unknown_is_none():
    assert normalize_cloud_url("https://example.com/file.bin") is None


def test_mega_reports_missing_client(tmp_path):
    with pytest.raises(UnsupportedSource) as ei:
        download_cloud("https://mega.nz/file/abc", tmp_path)
    assert "mega" in str(ei.value).lower()
