import sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain.review import review, _parse
from domain.prompt import REL_RULES

class T(TempDbMixin, unittest.TestCase):
    def test_failed_on_bad_provider(self):
        # 不触网：非法 provider 会在读密钥前抛错
        r = review("累就别硬撑", "今天好累", 0, provider="no-such-model")
        self.assertTrue(r["failed"]); self.assertEqual(r["rewrite"], "")
    def test_failed_on_unparsable(self):
        r = _parse("我觉得不错")
        self.assertTrue(r["failed"])
    def test_issues_coerced_to_list(self):
        r = _parse('{"pass":false,"issues":"echo","rewrite":"咋了"}')
        self.assertEqual(r["issues"], ["echo"]); self.assertEqual(r["rewrite"], "咋了")
    def test_dict_issues_flattened(self):
        r = _parse('{"pass":false,"issues":[{"type":"fake_memory","detail":"说记得老师"}],"rewrite":"x"}')
        self.assertEqual(r["issues"], ["fake_memory:说记得老师"])
    def test_ok(self):
        r = _parse('前言 {"pass":true,"issues":[],"rewrite":""} 后缀')
        self.assertFalse(r["failed"]); self.assertTrue(r["pass"])

    def _system_for(self, stage):
        seen = {}
        def fake_chat(msgs, **kw):
            seen["s"] = msgs[0]["content"]
            return '{"pass":true,"issues":[],"rewrite":""}'
        with patch("domain.review.chat", fake_chat):
            review("我陪你", "在吗", stage)
        return seen["s"]

    def test_intimacy_rule_follows_stage(self):
        low = self._system_for(0); high = self._system_for(3)
        self.assertIn("stage 0/1", low); self.assertIn("stage 2/3", high)
        self.assertIn(REL_RULES[0], low); self.assertIn(REL_RULES[3], high)

if __name__ == "__main__": unittest.main()
