"""Pembatas laju unduhan (token bucket) + pembatas per host (M5).

Dipakai untuk menahan laju permintaan ke satu host tanpa mematikan paralelisme
antar host. Thread-safe; clock bisa diinjeksi untuk uji deterministik.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable

__all__ = ["TokenBucket", "HostLimiter"]


class TokenBucket:
    """Bucket token klasik: `rate_per_sec` token/detik, kapasitas `burst`."""

    def __init__(self, rate_per_sec: float, burst: int | None = None, *,
                 clock: Callable[[], float] = time.monotonic):
        if rate_per_sec <= 0:
            raise ValueError("rate_per_sec harus > 0")
        self.rate = float(rate_per_sec)
        self.capacity = int(burst if burst is not None else max(1, int(rate_per_sec)))
        if self.capacity <= 0:
            raise ValueError("burst harus >= 1")
        self._clock = clock
        self._tokens = float(self.capacity)
        self._last = clock()
        self._lock = threading.Lock()

    def _refill_locked(self) -> None:
        now = self._clock()
        dt = now - self._last
        if dt > 0:
            self._tokens = min(float(self.capacity), self._tokens + dt * self.rate)
            self._last = now

    @property
    def tokens(self) -> float:
        with self._lock:
            self._refill_locked()
            return self._tokens

    def try_acquire(self, n: int = 1) -> bool:
        """Ambil `n` token bila tersedia; tidak pernah memblokir."""
        if n <= 0:
            return True
        with self._lock:
            self._refill_locked()
            if self._tokens >= n:
                self._tokens -= n
                return True
            return False

    def acquire(self, n: int = 1, timeout: float | None = None) -> bool:
        """Tunggu sampai `n` token tersedia; False bila `timeout` habis."""
        if n <= 0:
            return True
        if n > self.capacity:
            return False
        deadline = None if timeout is None else self._clock() + timeout
        while True:
            with self._lock:
                self._refill_locked()
                if self._tokens >= n:
                    self._tokens -= n
                    return True
                need = (n - self._tokens) / self.rate
            if deadline is not None:
                left = deadline - self._clock()
                if left <= 0:
                    return False
                need = min(need, left)
            time.sleep(max(0.001, min(need, 0.05)))


class HostLimiter:
    """Satu TokenBucket per host, dibuat malas dan dibagi antar thread."""

    def __init__(self, default_rate: float = 5.0, burst: int | None = None, *,
                 clock: Callable[[], float] = time.monotonic):
        if default_rate <= 0:
            raise ValueError("default_rate harus > 0")
        if burst is not None and burst < 1:
            raise ValueError("burst harus >= 1")
        self.default_rate = float(default_rate)
        self.burst = burst
        self._clock = clock
        self._buckets: dict[str, TokenBucket] = {}
        self._lock = threading.Lock()

    def bucket(self, host: str) -> TokenBucket:
        with self._lock:
            b = self._buckets.get(host)
            if b is None:
                b = TokenBucket(self.default_rate, self.burst, clock=self._clock)
                self._buckets[host] = b
            return b

    def wait(self, host: str, timeout: float | None = None) -> bool:
        return self.bucket(host).acquire(1, timeout)

    def forget(self, host: str) -> bool:
        with self._lock:
            return self._buckets.pop(host, None) is not None
