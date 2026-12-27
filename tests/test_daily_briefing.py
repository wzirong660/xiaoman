"""每日 QQ 简报：按日期取日课、渲染出「我今天的活/你今天要做的/拍板」；不联网。"""
from __future__ import annotations
import importlib.util, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("daily_briefing", ROOT / "scripts/daily_briefing.py")
db = importlib.util.module_from_spec(spec); spec.loader.exec_module(db)


class T(unittest.TestCase):
    def test_plan_has_14_days_from_dec22(self):
        rows = db.plans()
        self.assertEqual(len(rows), 14)
        self.assertEqual(rows[0]["date"], "2026-12-22"); self.assertEqual(rows[0]["day"], 1)
        self.assertEqual(rows[-1]["date"], "2027-01-04"); self.assertEqual(rows[-1]["day"], 14)
        self.assertIsNotNone(db.entry_for("2026-12-23"))
        self.assertIsNone(db.entry_for("2030-01-01"))

    def test_render_sections(self):
        e = db.entry_for("2026-12-24")
        t = db.render(e, "2026-12-24")
        for s in ("今日简报 12-24", "修复第 3 天", "我今天的活：", "对你的影响：", "你今天要做的：", "需要你拍板：", "V4 先关着"):
            self.assertIn(s, t)
        t2 = db.render(db.entry_for("2026-12-23"), "2026-12-23")
        self.assertIn("需要你拍板：今天没有", t2)

    def test_dry_run_outputs_without_sending(self):
        rc = db.main(["--date", "2026-12-23", "--dry"])
        self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
