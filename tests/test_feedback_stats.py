"""Ratings summary: likes and dislikes only, no average scores."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from support import feedback


class Stats(unittest.TestCase):
    def test_only_likes_and_dislikes(self):
        now = time.time()
        rows = [{"id": str(n), "t": now, "score": s, "project": p, "question": "q", "answer": "a"}
                for n, (s, p) in enumerate([(10, "A"), (8, "A"), (1, "A"), (1, "B"), (5, "B"), (None, "B")])]
        rows.append({"id": "old", "t": now - 90 * 86400, "score": 10, "project": "A", "question": "q", "answer": "a"})
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "feedback.json"
            file.write_text(json.dumps({"items": rows}))
            with mock.patch.object(feedback, "FILE", file):
                st = feedback.stats()
                self.assertEqual(len(json.loads(file.read_text())["items"]), 7)      # old scores stay in the file
        self.assertEqual((st["count"], st["likes"], st["dislikes"], st["examples"]), (4, 2, 2, 3))
        self.assertEqual({p["project"]: (p["likes"], p["dislikes"]) for p in st["by_project"]}, {"A": (2, 1), "B": (0, 1)})
        self.assertFalse({"avg", "dist", "good_score"} & set(st))


if __name__ == "__main__":
    unittest.main()
