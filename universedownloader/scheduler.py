"""Jadwal unduhan ringan yang persisten di JSON.

Interval ditulis ramah dibaca ("30m", "2h", "1d", "90s"), semua waktu
lewat parameter ``now`` (detik epoch) supaya clock bisa diinjeksi dan tes
deterministik. Penyimpanan atomik: tulis ke ``*.tmp`` lalu ``os.replace``.
"""
from __future__ import annotations

import json
import os
import re
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

__all__ = ["parse_interval", "ScheduleEntry", "Scheduler"]

_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}
_INTERVAL_RE = re.compile(r"(\d+)([smhd])")


def parse_interval(text: str) -> int:
    """Ubah "90s" / "30m" / "2h" / "1d" menjadi detik.

    Format salah (kosong, tanpa satuan, satuan tak dikenal, pecahan,
    negatif, nol) -> ``ValueError``.
    """
    match = _INTERVAL_RE.fullmatch(text) if isinstance(text, str) else None
    if match is None:
        raise ValueError(f"interval tidak valid: {text!r} (contoh: 30m, 2h, 1d, 90s)")
    seconds = int(match.group(1)) * _UNITS[match.group(2)]
    if seconds <= 0:
        raise ValueError("interval harus lebih dari 0 detik")
    return seconds


def _normalize_interval(interval: str | int | float) -> int:
    if isinstance(interval, str):
        return parse_interval(interval)
    if isinstance(interval, bool) or not isinstance(interval, (int, float)):
        raise ValueError(f"interval tidak valid: {interval!r}")
    seconds = int(interval)
    if seconds <= 0:
        raise ValueError("interval harus lebih dari 0 detik")
    return seconds


@dataclass
class ScheduleEntry:
    """Satu baris jadwal: unduh ``url`` ke ``output`` tiap ``interval`` detik."""

    id: str
    url: str
    output: str
    interval: int
    next_run: float
    enabled: bool = True
    mode: str | None = None
    last_run: float | None = None


class Scheduler:
    """Daftar jadwal persisten; tak menyimpan secret, hanya metadata job."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._entries: list[ScheduleEntry] = []
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self._entries = [ScheduleEntry(**item) for item in raw]
        except (json.JSONDecodeError, TypeError, OSError):
            self._entries = []

    def _save(self) -> None:
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(
            json.dumps([asdict(e) for e in self._entries], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp, self.path)

    def add(
        self,
        url: str,
        interval: str | int | float,
        output: str = ".",
        mode: str | None = None,
        now: float | None = None,
    ) -> ScheduleEntry:
        """Tambah jadwal; ``next_run`` = ``now`` + interval. Kembalikan entri."""
        now = time.time() if now is None else float(now)
        seconds = _normalize_interval(interval)
        entry = ScheduleEntry(
            id=uuid.uuid4().hex[:12],
            url=url,
            output=str(output),
            interval=seconds,
            next_run=now + seconds,
            mode=mode,
        )
        self._entries.append(entry)
        self._save()
        return entry

    def list(self, due_only: bool = False, now: float | None = None) -> list[ScheduleEntry]:
        """Semua entri, atau hanya yang enabled dan ``next_run <= now``."""
        if not due_only:
            return list(self._entries)
        now = time.time() if now is None else float(now)
        return [e for e in self._entries if e.enabled and e.next_run <= now]

    def due(self, now: float | None = None) -> list[ScheduleEntry]:
        """Entri yang siap dijalankan sekarang (lihat ``list(due_only=True)``)."""
        return self.list(due_only=True, now=now)

    def mark_done(self, entry_id: str, now: float | None = None) -> ScheduleEntry | None:
        """Catat ``last_run`` dan majukan ``next_run`` sebesar interval."""
        now = time.time() if now is None else float(now)
        for entry in self._entries:
            if entry.id == entry_id:
                entry.last_run = now
                entry.next_run = now + entry.interval
                self._save()
                return entry
        return None

    def remove(self, entry_id: str) -> bool:
        """Hapus entri; ``True`` bila ada yang terhapus."""
        before = len(self._entries)
        self._entries = [e for e in self._entries if e.id != entry_id]
        changed = len(self._entries) != before
        if changed:
            self._save()
        return changed

    def enable(self, entry_id: str, enabled: bool) -> ScheduleEntry | None:
        """Nyalakan/matikan entri tanpa mengubah ``next_run``."""
        for entry in self._entries:
            if entry.id == entry_id:
                entry.enabled = bool(enabled)
                self._save()
                return entry
        return None
