"""Indeks dedup URL: persistensi, berkas rusak, dan keamanan thread."""
from __future__ import annotations

import threading

from universedownloader.dedup import DedupIndex


def test_record_and_persist(tmp_path):
    p = tmp_path / "dedup.json"
    idx = DedupIndex(p)
    assert not idx.is_duplicate("https://a/1")
    assert idx.record("https://a/1", path="/x/1.bin", size=10)
    assert not idx.record("https://a/1")
    assert idx.is_duplicate("https://a/1")
    idx2 = DedupIndex(p)                 # reload dari disk
    assert idx2.is_duplicate("https://a/1")
    assert len(idx2) == 1
    assert idx2.list()[0]["size"] == 10


def test_corrupt_file_is_empty(tmp_path):
    p = tmp_path / "dedup.json"
    p.write_text("{bukan json", encoding="utf-8")
    idx = DedupIndex(p)
    assert len(idx) == 0
    assert idx.record("https://a/2")


def test_forget_and_clear(tmp_path):
    idx = DedupIndex(tmp_path / "d.json")
    idx.record("https://a/1")
    idx.record("https://a/2")
    assert idx.forget("https://a/1")
    assert not idx.forget("https://a/1")
    idx.clear()
    assert len(idx) == 0


def test_threaded_record_only_one_wins(tmp_path):
    idx = DedupIndex(tmp_path / "d.json")
    wins: list[bool] = []

    def work():
        wins.append(idx.record("https://same/url"))

    threads = [threading.Thread(target=work) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert wins.count(True) == 1
