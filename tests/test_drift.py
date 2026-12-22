"""防偏移：指纹变更能被发现；周趋势能追加和预警。"""
from __future__ import annotations
import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R))


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, R / rel)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


class DriftTest(unittest.TestCase):
    def test_change_detected_and_update(self):
        drift = load("drift", "scripts/check_drift.py")
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            drift.R = tmp
            drift.ANCHOR = tmp / "anchor.json"
            drift.WATCH = ("a.txt",)
            (tmp / "a.txt").write_text("hello", encoding="utf-8")
            drift.save_anchor(drift.fingerprint(), "t", [])
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(drift.check(), 0)
            (tmp / "a.txt").write_text("hello2", encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(drift.check(), 1)
            drift.save_anchor(drift.fingerprint(), "t",
                              [{"when": "x", "reason": "test", "changed": ["a.txt"]}])
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(drift.check(), 0)

    def test_weekly_trend(self):
        tr = load("weekly_trend", "scripts/weekly_trend.py")
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            tr.TREND = tmp / "trend.jsonl"
            rep = tmp / "compare-judges-x.json"
            rep.write_text(json.dumps({"mean_a": 4.35, "mean_b": 4.1, "agree": 12, "ok": 20}))
            row = tr.append(rep)
            self.assertEqual(row["mean_local"], 4.1)
            rows = tr.load()
            self.assertEqual(len(rows), 1)
            text = "\n".join(tr.summarize(rows))
            self.assertIn("DeepSeek", text)


if __name__ == "__main__":
    unittest.main()
