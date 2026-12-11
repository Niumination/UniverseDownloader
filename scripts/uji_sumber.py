#!/usr/bin/env python3
"""Uji live matriks sumber inti UniverseDownloader.

Menjalankan 5 kasus sumber ke direktori sementara dan mencetak PASS/FAIL
dengan bukti (kind, byte, segmen, catatan). Exit code 0 hanya bila semua
hijau. Dijalankan dari venv proyek:

    .venv/bin/python scripts/uji_sumber.py
"""
from __future__ import annotations

import signal
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from universedownloader.download import download  # noqa: E402

CASE_TIMEOUT = 50  # detik per kasus; satu kasus macet tidak memblokir sisanya

CASES = [
    ("archive.org (tautan langsung)",
     "https://archive.org/download/BigBuckBunny_124/Description.txt", {}),
    ("wikimedia (extractor)",
     "https://commons.wikimedia.org/wiki/File:Example.ogg", {"use_extractor": True}),
    ("HLS (Apple sample)",
     "https://devstreaming-cdn.apple.com/videos/streaming/examples/bipbop_4x3/bipbop_4x3_variant.m3u8",
     {"max_segments": 2}),
    ("DASH (akamai bbb)",
     "https://dash.akamaized.net/akamai/bbb_30fps/bbb_30fps.mpd", {"max_segments": 2}),
    ("git (GitHub)",
     "https://github.com/octocat/Hello-World", {}),
]


def _alarm(_sig, _frame):
    raise TimeoutError(f"kasus melebihi {CASE_TIMEOUT} dtk")


def main() -> int:
    results = []
    signal.signal(signal.SIGALRM, _alarm)
    with tempfile.TemporaryDirectory(prefix="uvd-uji-") as tmp:
        for i, (name, url, opts) in enumerate(CASES):
            out = Path(tmp) / f"kasus-{i}"
            t0 = time.time()
            print(f"== {name}", flush=True)
            signal.alarm(CASE_TIMEOUT)
            try:
                res = download(url, output_dir=out, timeout=30, retry=1, **opts)
                ok = True
                detail = (f"kind={res.kind.value} bytes={res.bytes} "
                          f"segments={res.segments} partial={res.partial} "
                          f"note={res.stream_note or '-'}")
            except Exception as e:  # noqa: BLE001 - laporan uji
                ok = False
                detail = f"{e.__class__.__name__}: {e}"
            finally:
                signal.alarm(0)
            dt = time.time() - t0
            results.append(ok)
            print(("PASS " if ok else "FAIL ") + f"{name:<32} {dt:5.1f}s  {detail}",
                  flush=True)
    passed = sum(results)
    print(f"\n{passed}/{len(results)} hijau")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
