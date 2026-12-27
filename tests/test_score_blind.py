"""盲评计分：old/brain/same/neither 映射与未标完不编结论。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from brain import score_blind as sb  # noqa: E402


class T(unittest.TestCase):
    def _dir(self, labels):
        d = Path(tempfile.mkdtemp())
        rows = [{"id": "b01", "A": "x", "B": "y"}, {"id": "b02", "A": "x", "B": "y"}]
        key = {"b01": {"A": "old", "B": "brain"}, "b02": {"A": "brain", "B": "old"}}
        (d / "blind_15.json").write_text(json.dumps(rows), encoding="utf-8")
        (d / "key.json").write_text(json.dumps(key), encoding="utf-8")
        (d / "labels_user.json").write_text(json.dumps(labels), encoding="utf-8")
        return d

    def test_summary_mapping(self):
        d = self._dir({"b01": {"like": "B", "caught": "A", "boundary": "neither"},
                       "b02": {"like": "same", "caught": "both", "boundary": "A"}})
        r = sb.summarize(d)
        self.assertTrue(r["ready"]); self.assertEqual(r["brain_wins"], 1); self.assertEqual(r["ties"], 1)
        self.assertEqual(r["summary"]["caught"], {"old": 1, "both": 1})
        self.assertEqual(r["summary"]["boundary"], {"neither": 1, "brain": 1})

    def test_partial_not_ready(self):
        d = self._dir({"b01": {"like": "A", "caught": "both", "boundary": "neither"}})
        r = sb.summarize(d)
        self.assertFalse(r["ready"]); self.assertEqual(r["done"], 1); self.assertEqual(r["total"], 2)
        self.assertEqual(r["old_wins"], 1)


if __name__ == "__main__":
    unittest.main()
