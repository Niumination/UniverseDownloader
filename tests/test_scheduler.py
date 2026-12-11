import json
import tempfile
import unittest
from pathlib import Path

from universedownloader.scheduler import ScheduleEntry, Scheduler, parse_interval


class TestParseInterval(unittest.TestCase):
    def test_units(self):
        self.assertEqual(parse_interval("90s"), 90)
        self.assertEqual(parse_interval("30m"), 1800)
        self.assertEqual(parse_interval("2h"), 7200)
        self.assertEqual(parse_interval("1d"), 86400)

    def test_rejects_malformed(self):
        for bad in ("", "30", "m30", "-5m", "0s", "1.5h", "30x", " 30m", "30m ", None, 30):
            with self.assertRaises(ValueError, msg=repr(bad)):
                parse_interval(bad)


class TestScheduler(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = Path(self.tmp) / "sched" / "scheduler.json"
        self.s = Scheduler(self.path)

    def test_add_persists_and_creates_parent(self):
        e = self.s.add("http://x/a", "30m", output="/out", mode="http", now=1000.0)
        self.assertIsInstance(e, ScheduleEntry)
        self.assertTrue(e.id)
        self.assertEqual(e.interval, 1800)
        self.assertEqual(e.next_run, 2800.0)
        self.assertTrue(e.enabled)
        self.assertIsNone(e.last_run)
        self.assertEqual(e.mode, "http")
        self.assertTrue(self.path.exists())
        # reload dari disk
        s2 = Scheduler(self.path)
        got = s2.list()
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0].url, "http://x/a")
        self.assertEqual(got[0].output, "/out")
        self.assertEqual(got[0].next_run, 2800.0)

    def test_list_due_and_disabled(self):
        a = self.s.add("http://x/a", "1h", now=0.0)
        b = self.s.add("http://x/b", "10m", now=0.0)
        c = self.s.add("http://x/c", "10m", now=0.0)
        self.s.enable(c.id, False)
        self.assertEqual(len(self.s.list(now=300.0)), 3)
        self.assertEqual([e.id for e in self.s.due(now=600.0)], [b.id])
        self.assertEqual([e.id for e in self.s.list(due_only=True, now=3600.0)], [a.id, b.id])
        self.assertNotIn(c.id, [e.id for e in self.s.due(now=3600.0)])

    def test_due_equals_list_due_only(self):
        self.s.add("http://x/a", "1m", now=0.0)
        self.assertEqual([e.id for e in self.s.due(now=61.0)],
                         [e.id for e in self.s.list(due_only=True, now=61.0)])

    def test_mark_done_advances_and_persists(self):
        e = self.s.add("http://x/a", "10m", now=0.0)
        self.assertIsNone(self.s.mark_done("tidak-ada", now=5.0))
        done = self.s.mark_done(e.id, now=400.0)
        self.assertEqual(done.last_run, 400.0)
        self.assertEqual(done.next_run, 1000.0)
        reload = Scheduler(self.path).list()[0]
        self.assertEqual(reload.last_run, 400.0)
        self.assertEqual(reload.next_run, 1000.0)

    def test_remove_and_enable(self):
        e = self.s.add("http://x/a", "5m", now=0.0)
        self.assertIsNone(self.s.enable("tidak-ada", False))
        self.assertFalse(self.s.enable(e.id, False).enabled)
        self.assertTrue(Scheduler(self.path).list()[0].enabled is False)
        self.assertTrue(self.s.remove(e.id))
        self.assertFalse(self.s.remove(e.id))
        self.assertEqual(Scheduler(self.path).list(), [])

    def test_atomic_save_leaves_no_tmp(self):
        self.s.add("http://x/a", "1m", now=0.0)
        self.s.add("http://x/b", "1m", now=0.0)
        self.s.remove(self.s.list()[0].id)
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(len(raw), 1)
        self.assertEqual(list(self.path.parent.glob("*.tmp")), [])

    def test_corrupt_file_recovers_empty(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("{bukan json", encoding="utf-8")
        self.assertEqual(Scheduler(self.path).list(), [])


if __name__ == "__main__":
    unittest.main()
