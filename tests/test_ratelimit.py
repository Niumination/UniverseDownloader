"""Token bucket & host limiter dengan clock palsu (tanpa sleep panjang)."""
from __future__ import annotations

import threading
import time

import pytest

from universedownloader.ratelimit import HostLimiter, TokenBucket


class FakeClock:
    def __init__(self) -> None:
        self.t = 100.0

    def __call__(self) -> float:
        return self.t

    def advance(self, dt: float) -> None:
        self.t += dt


def test_validation():
    with pytest.raises(ValueError):
        TokenBucket(0)
    with pytest.raises(ValueError):
        TokenBucket(1, 0)


def test_bucket_refill_and_try_acquire():
    clk = FakeClock()
    b = TokenBucket(2, 2, clock=clk)
    assert b.try_acquire() and b.try_acquire()
    assert not b.try_acquire()
    clk.advance(0.5)                      # setengah detik -> 1 token
    assert b.try_acquire()
    assert not b.try_acquire()


def test_bucket_caps_at_burst():
    clk = FakeClock()
    b = TokenBucket(10, 2, clock=clk)
    clk.advance(100)
    assert b.tokens == 2


def test_acquire_timeout_real_clock():
    b = TokenBucket(50, 1)
    assert b.acquire(1, timeout=0.5)
    t0 = time.monotonic()
    assert b.acquire(1, timeout=0.5)
    assert time.monotonic() - t0 < 0.6


def test_acquire_impossible_n():
    b = TokenBucket(1, 1)
    assert b.acquire(2, timeout=0.01) is False


def test_host_limiter_isolated_per_host():
    clk = FakeClock()
    hl = HostLimiter(default_rate=1, burst=1, clock=clk)
    # timeout=0: cek non-blocking, supaya clock palsu tak membuat tes menggantung.
    assert hl.wait("a.example", timeout=0)
    assert not hl.wait("a.example", timeout=0)
    assert hl.wait("b.example", timeout=0)   # host lain punya bucket sendiri
    clk.advance(1)
    assert hl.wait("a.example", timeout=0)
    assert hl.forget("a.example")
    assert not hl.forget("a.example")


def test_threaded_bucket_never_exceeds_capacity():
    b = TokenBucket(1000, 5, clock=FakeClock())   # clock beku: tanpa refill di tengah tes
    got: list[bool] = []
    lock = threading.Lock()

    def work():
        ok = b.try_acquire()
        with lock:
            got.append(ok)

    threads = [threading.Thread(target=work) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(got) <= 5
