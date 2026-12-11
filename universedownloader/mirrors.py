"""Pemilihan mirror berbasis health + latensi EWMA.

Mirror yang gagal masuk cooldown; di luar itu dipilih mirror dengan EWMA
latensi terkecil. Bila semua sedang cooldown, jatuh ke round-robin supaya
tak ada mirror yang kelaparan. Satu lock menjaga state tetap konsisten saat
dilaporkan dari banyak thread sekaligus.
"""
from __future__ import annotations

import threading
import time

__all__ = ["MirrorPool"]

_ALPHA = 0.3  # bobot sampel baru pada EWMA


class MirrorPool:
    """Kumpulan mirror dengan laporan health/latency yang thread-safe."""

    def __init__(self, mirrors: list[str], *, cooldown: float = 60.0):
        self._mirrors = list(dict.fromkeys(mirrors))  # buang duplikat, jaga urutan
        self._cooldown = float(cooldown)
        self._lock = threading.Lock()
        self._ewma: dict[str, float] = {}
        self._cooldown_until: dict[str, float] = {}
        self._rr = 0

    def report(
        self,
        mirror: str,
        ok: bool,
        latency: float | None = None,
        now: float | None = None,
    ) -> None:
        """Catat hasil satu percobaan.

        Sukses memperbarui EWMA (bila ``latency`` diberi) dan membersihkan
        cooldown. Gagal memasang cooldown ``now + cooldown``.
        """
        now = time.time() if now is None else float(now)
        with self._lock:
            if mirror not in self._mirrors:
                raise ValueError(f"mirror tidak dikenal: {mirror!r}")
            if ok:
                self._cooldown_until.pop(mirror, None)
                if latency is not None:
                    sample = float(latency)
                    prev = self._ewma.get(mirror)
                    self._ewma[mirror] = (
                        sample if prev is None else _ALPHA * sample + (1 - _ALPHA) * prev
                    )
            else:
                self._cooldown_until[mirror] = now + self._cooldown

    def healthy(self, now: float | None = None) -> list[str]:
        """Mirror yang tidak sedang cooldown, urutan asli dipertahankan."""
        now = time.time() if now is None else float(now)
        with self._lock:
            return [m for m in self._mirrors if self._cooldown_until.get(m, 0.0) <= now]

    def pick(self, now: float | None = None) -> str | None:
        """Pilih mirror tercepat yang sehat; ``None`` bila pool kosong.

        Mirror tanpa sampel EWMA dianggap paling cepat sekali supaya sempat
        di-probe, lalu EWMA yang menentukan. Bila semua cooldown, round-robin
        atas seluruh mirror.
        """
        now = time.time() if now is None else float(now)
        with self._lock:
            if not self._mirrors:
                return None
            candidates = [m for m in self._mirrors if self._cooldown_until.get(m, 0.0) <= now]
            if not candidates:
                chosen = self._mirrors[self._rr % len(self._mirrors)]
                self._rr += 1
                return chosen
            best = min(self._ewma.get(m, 0.0) for m in candidates)
            tied = [m for m in candidates if self._ewma.get(m, 0.0) == best]
            chosen = tied[self._rr % len(tied)]
            self._rr += 1
            return chosen
