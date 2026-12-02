import os
import tempfile
import unittest

from universedownloader.queue import Queue


class TestQueue(unittest.TestCase):
    def test_persistent_add_list_clear(self):
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "queue.json")
        q = Queue(path)
        j = q.add("http://x/a", output_dir=tmp)
        self.assertEqual(j.status, "queued")
        # reload dari disk
        q2 = Queue(path)
        self.assertEqual(len(q2.list()), 1)
        self.assertEqual(q2.list()[0].url, "http://x/a")
        q2.update(j.id, status="completed")
        self.assertEqual(Queue(path).list(status="completed")[0].url, "http://x/a")
        q2.clear()
        self.assertEqual(len(Queue(path).list()), 0)


if __name__ == "__main__":
    unittest.main()
