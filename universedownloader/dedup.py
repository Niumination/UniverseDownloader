"""Indeks dedup URL persisten (M5).

Menyimpan URL yang sudah pernah diunduh/diantrekan agar tidak diambil dua kali.
JSON di disk, simpan atomik, aman dari berkas rusak, thread-safe.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

__all__ = ["DedupIndex"]


class DedupIndex:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._items: dict[str, dict] = {}
        self._load()

    # ------------------------------------------------------------ disk
    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return
        items = raw.get("items") if isinstance(raw, dict) else None
        if isinstance(items, dict):
            self._items = {str(k): v if isinstance(v, dict) else {}
                           for k, v in items.items()}

    def _save_locked(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        try:
            with tmp.open("w", encoding="utf-8") as fh:
                fh.write(json.dumps({"items": self._items},
                                    ensure_ascii=False, indent=1))
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, self.path)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise

    # ------------------------------------------------------------ api
    def is_duplicate(self, url: str) -> bool:
        with self._lock:
            return url in self._items

    def record(self, url: str, path: str | None = None, size: int | None = None) -> bool:
        """Catat URL; True bila baru, False bila sudah ada."""
        with self._lock:
            if url in self._items:
                return False
            self._items[url] = {"path": path, "size": size, "at": time.time()}
            self._save_locked()
            return True

    def forget(self, url: str) -> bool:
        with self._lock:
            if url not in self._items:
                return False
            del self._items[url]
            self._save_locked()
            return True

    def list(self) -> list[dict]:
        with self._lock:
            return [{**meta, "url": u} for u, meta in self._items.items()]

    def clear(self) -> None:
        with self._lock:
            self._items = {}
            self._save_locked()

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)
