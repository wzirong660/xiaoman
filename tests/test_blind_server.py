"""盲评小网页服务：标注校验、A/B→old/brain 映射、UI 存在。"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from brain import blind_server as bs  # noqa: E402


class T(unittest.TestCase):
    def test_validate_rating(self):
        ok = bs.validate_rating({"like": "A", "caught": "B", "boundary": "neither", "note": "x"})
        self.assertEqual(ok["like"], "A"); self.assertTrue(ok["updated_at"])
        for bad in ({"like": "C", "caught": "A", "boundary": "A"}, {"like": "A", "caught": "x", "boundary": "A"},
                    {"like": "A", "caught": "A", "boundary": "both?"}):
            with self.assertRaises(ValueError):
                bs.validate_rating(bad)

    def test_side_mapping(self):
        key = {"A": "old", "B": "brain"}
        self.assertEqual(bs._side("A", key), "old"); self.assertEqual(bs._side("B", key), "brain")
        self.assertEqual(bs._side("both", key), "both"); self.assertEqual(bs._side("neither", key), "neither")
        key2 = {"A": "brain", "B": "old"}
        self.assertEqual(bs._side("A", key2), "brain"); self.assertEqual(bs._side("B", key2), "old")

    def test_ui_and_data_exist(self):
        ui = (ROOT / "brain/blind_ui.html").read_text(encoding="utf-8")
        for tag in ("/api/rating", "/api/result", "/api/blind", "更像她", "接住", "边界"):
            self.assertIn(tag, ui)
        import json
        scen = json.loads((ROOT / "brain/scenarios/blind_v1.json").read_text(encoding="utf-8"))
        self.assertEqual(len(scen), 15)
        rows = bs.load_rows()
        if rows:  # 私有数据只在本机；开源版不携带
            self.assertEqual(len(rows), 15)
            self.assertEqual(set(bs.load_key()), {r["id"] for r in rows})
        self.assertNotIn('"A": "old"', ui)


if __name__ == "__main__":
    unittest.main()
