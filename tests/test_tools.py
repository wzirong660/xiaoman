import sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from infrastructure.tools import run
from infrastructure.tools import weather as w

class T(unittest.TestCase):
    def test_weather_intent_and_result(self):
        with patch.object(w, "fetch", return_value="武汉 11-30：16°C，晴"):
            r = run("武汉今天冷吗", {})
        self.assertEqual(r[0].name, "weather"); self.assertTrue(r[0].ok); self.assertIn("16", r[0].text)
    def test_where_after_stage1(self):
        r = run("你在哪", {"location": "武昌昙华林", "stage": 1})
        self.assertEqual(r[0].name, "where"); self.assertIn("武昌昙华林", r[0].text)
    def test_where_at_stage0_does_not_disclose(self):
        r = run("你在哪", {"location": "武昌昙华林", "stage": 0})
        self.assertTrue(r[0].ok); self.assertNotIn("昙华林", r[0].text)
        self.assertIn("不同城", r[0].text)
    def test_local_place(self):
        r = run("武昌在哪", {})
        self.assertEqual(r[0].name, "map"); self.assertIn("武汉市武昌区", r[0].text)
    def test_weather_failure_does_not_guess(self):
        with patch.object(w, "fetch", return_value=None):
            r = run("武汉天气", {})
        self.assertFalse(r[0].ok); self.assertIn("不要猜", r[0].text)

if __name__ == "__main__": unittest.main()
