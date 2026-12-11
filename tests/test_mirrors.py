import threading
import unittest

from universedownloader.mirrors import MirrorPool


class TestMirrorPool(unittest.TestCase):
    def test_pick_empty(self):
        self.assertIsNone(MirrorPool([]).pick())
        self.assertEqual(MirrorPool([]).healthy(), [])

    def test_pick_fastest_ewma(self):
        p = MirrorPool(["a", "b", "c"], cooldown=60)
        p.report("a", True, latency=0.5, now=0)
        p.report("b", True, latency=0.1, now=0)
        p.report("c", True, latency=0.3, now=0)
        self.assertEqual(p.pick(now=0), "b")

    def test_ewma_smooths_not_last_value(self):
        # a: 10.0 lalu 0.1 -> EWMA masih jauh di atas 2.0; nilai terakhir saja akan menang.
        p = MirrorPool(["a", "b"])
        p.report("a", True, latency=10.0, now=0)
        p.report("a", True, latency=0.1, now=0)
        p.report("b", True, latency=2.0, now=0)
        self.assertEqual(p.pick(now=0), "b")

    def test_unsampled_mirror_gets_probed_once(self):
        p = MirrorPool(["a", "b"])
        p.report("a", True, latency=0.01, now=0)
        # b belum punya sampel: diberi kesempatan sekali, bukan kelaparan.
        self.assertEqual(p.pick(now=0), "b")
        p.report("b", True, latency=1.0, now=0)
        self.assertEqual(p.pick(now=0), "a")

    def test_failure_cooldown_and_recovery(self):
        p = MirrorPool(["a", "b"], cooldown=60)
        p.report("a", False, now=100)
        self.assertEqual(p.healthy(now=100), ["b"])
        self.assertEqual(p.healthy(now=159), ["b"])
        self.assertEqual(p.healthy(now=160), ["a", "b"])
        self.assertEqual(p.pick(now=100), "b")

    def test_success_clears_cooldown(self):
        p = MirrorPool(["a"], cooldown=60)
        p.report("a", False, now=0)
        self.assertEqual(p.healthy(now=0), [])
        p.report("a", True, latency=0.2, now=1)
        self.assertEqual(p.healthy(now=1), ["a"])

    def test_fallback_round_robin_when_all_cooling(self):
        p = MirrorPool(["a", "b"], cooldown=60)
        p.report("a", False, now=0)
        p.report("b", False, now=0)
        self.assertEqual(p.healthy(now=0), [])
        self.assertEqual([p.pick(now=0) for _ in range(4)], ["a", "b", "a", "b"])

    def test_unknown_mirror_rejected(self):
        with self.assertRaises(ValueError):
            MirrorPool(["a"]).report("z", True, latency=1.0)

    def test_thread_safe(self):
        names = [f"m{i}" for i in range(4)]
        p = MirrorPool(names)

        def worker(n):
            for i in range(200):
                p.report(f"m{n}", True, latency=float(i % 7 + 1))
                p.pick()

        threads = [threading.Thread(target=worker, args=(n,)) for n in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(p.healthy()), sorted(names))


if __name__ == "__main__":
    unittest.main()
