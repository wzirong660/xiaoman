"""V4 语料库：小说/论文校验 + 检索 + 风格参考；不碰生产/DB。"""
import sys
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from brain import v4_corpus as vc


def _has() -> bool:
    return (ROOT / "data/v4_corpus/novels/excerpts.jsonl").exists() and (ROOT / "data/v4_corpus/papers/papers.jsonl").exists()


@unittest.skipUnless(_has(), "V4 语料库为私有数据（不随开源版分发）")
class T(unittest.TestCase):
    def test_validate(self):
        self.assertEqual(vc.validate(), [])

    def test_counts_and_categories(self):
        s = vc.stats()
        self.assertGreaterEqual(s["novels"], 60)
        for c in ("character", "psychology", "scene"):
            self.assertGreaterEqual(s["novel_categories"].get(c, 0), 15)
        self.assertGreaterEqual(s["papers"], 20)
        self.assertEqual(s["with_abstract"], s["papers"])
        self.assertGreaterEqual(s["classics"], 5)

    def test_search_and_style(self):
        ns = vc.search_novels("雨 夜", k=3)
        self.assertTrue(ns)
        js = vc.search_novels("", category="psychology", k=2)
        self.assertTrue(all(x["category"] == "psychology" for x in js))
        ps = vc.search_papers("自我表露 回应", k=3)
        self.assertTrue(ps)
        style = vc.style_reference("scene", k=2)
        self.assertEqual(len(style), 2)
        self.assertIn("不照抄", style[0]["technique"])


if __name__ == "__main__":
    unittest.main()
