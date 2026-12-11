"""Metadata torrent/magnet: bencode, parse .torrent, parse magnet, tanpa jaringan."""
from __future__ import annotations

import base64
import hashlib

import pytest

from universedownloader.torrent import (
    TorrentError, bdecode, bencode, find_torrent_engine, parse_magnet, parse_torrent,
)


def _sample_torrent() -> tuple[bytes, bytes]:
    info = {
        b"name": b"contoh.bin",
        b"piece length": 262144,
        b"pieces": b"\x00" * 20,
        b"length": 123456,
    }
    meta = {
        b"announce": b"http://tracker.example/announce",
        b"announce-list": [[b"http://tracker.example/announce"], [b"udp://t2.example:80"]],
        b"info": info,
    }
    return bencode(meta), bencode(info)


def test_bencode_roundtrip():
    obj = {b"a": [1, b"dua", {b"x": b"y"}], b"n": 42}
    assert bdecode(bencode(obj)) == obj


def test_bdecode_rejects_trailing_data():
    with pytest.raises(TorrentError):
        bdecode(b"i1ei2e")


def test_bdecode_rejects_truncated():
    with pytest.raises(TorrentError):
        bdecode(b"d4:spam")


def test_parse_torrent_single_file():
    data, info = _sample_torrent()
    t = parse_torrent(data)
    assert t.name == "contoh.bin"
    assert t.total_length == 123456
    assert t.files == 1
    assert t.is_dir is False
    assert t.pieces == 1
    assert t.info_hash == hashlib.sha1(info).hexdigest()
    assert t.announce[0].startswith("http://tracker.example")
    assert "udp://t2.example:80" in t.announce


def test_parse_torrent_multi_file():
    info = {
        b"name": b"folder",
        b"piece length": 16384,
        b"pieces": b"\x00" * 40,
        b"files": [{b"length": 10, b"path": [b"a.txt"]},
                   {b"length": 32, b"path": [b"b.txt"]}],
    }
    t = parse_torrent(bencode({b"info": info}))
    assert t.is_dir is True
    assert t.files == 2
    assert t.total_length == 42


def test_parse_torrent_rejects_junk():
    with pytest.raises(TorrentError):
        parse_torrent(b"bukan torrent")


def _magnet(hash_hex: str) -> str:
    return ("magnet:?xt=urn:btih:" + hash_hex
            + "&dn=Contoh&tr=udp%3A%2F%2Ftracker.example%3A80%2Fannounce")


def test_parse_magnet_hex():
    h = "a" * 40
    m = parse_magnet(_magnet(h))
    assert m.info_hash == h
    assert m.name == "Contoh"
    assert m.trackers == ["udp://tracker.example:80/announce"]


def test_parse_magnet_base32():
    raw = bytes(range(20))
    b32 = base64.b32encode(raw).decode()
    m = parse_magnet("magnet:?xt=urn:btih:" + b32)
    assert m.info_hash == raw.hex()


def test_parse_magnet_needs_btih():
    with pytest.raises(TorrentError):
        parse_magnet("magnet:?dn=tanpa-hash")


def test_find_engine_returns_known_name_or_none():
    # Bergantung mesin, tetapi hasilnya harus salah satu kontrak.
    assert find_torrent_engine() in (None, "aria2c", "transmission-cli", "webtorrent")
