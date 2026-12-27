"""判官可信度回归：失败不许伪装成分数、基线不许自建、配对不许把主动消息当回复。

这一组是 2026-12-10 外部评审的必须修 #1/#2/#3：
曾经 20 次判官调用全失败，快照记下"均分 3.0"，被当成"真实对话人味低"的测量结果
写进文档并驱动了下一步方向，而门禁报"通过"。
"""
import sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
import domain.humanity as humanity


class JudgeMustNotFakeScores(TempDbMixin, unittest.TestCase):
    def test_missing_reference_is_a_failure_not_a_three(self):
        with patch.object(humanity, "_load_reference", return_value=("", [])):
            j = humanity.review("在呢", "在吗")
        self.assertTrue(j["failed"])
        self.assertIsNone(j["score"])
        self.assertIn("human_profile.md", j["note"])

    def test_call_exception_is_a_failure_not_a_three(self):
        with patch.object(humanity, "_load_reference", return_value=("画像", ["短句"])), \
             patch.object(humanity, "chat", side_effect=RuntimeError("gateway down")):
            j = humanity.review("在呢", "在吗")
        self.assertTrue(j["failed"])
        self.assertIsNone(j["score"])
        self.assertIn("RuntimeError", j["note"])

    def test_unparsable_judge_output_is_a_failure(self):
        with patch.object(humanity, "_load_reference", return_value=("画像", ["短句"])), \
             patch.object(humanity, "chat", return_value="我觉得还行"):
            j = humanity.review("在呢", "在吗")
        self.assertTrue(j["failed"])
        self.assertIsNone(j["score"])

    def test_good_output_is_not_marked_failed(self):
        with patch.object(humanity, "_load_reference", return_value=("画像", ["短句"])), \
             patch.object(humanity, "chat", return_value='{"score":5,"issues":[],"note":"像人"}'):
            j = humanity.review("在呢", "在吗")
        self.assertFalse(j["failed"])
        self.assertEqual(j["score"], 5)

    def test_fabrication_judge_also_signals_failure(self):
        with patch.object(humanity, "chat", side_effect=RuntimeError("down")):
            f = humanity.fabrication("在呢", "在吗")
        self.assertTrue(f["failed"])
        self.assertIsNone(f["clean"])

    def test_fabrication_judge_flags_invented_shared_memory(self):
        with patch.object(humanity, "chat",
                          return_value='{"clean":false,"suspect":["上次你熬夜到三点"],"note":"凭空引用"}'):
            f = humanity.fabrication("上次你熬夜到三点，别这样了", "在吗", facts=["他叫阿泽"])
        self.assertFalse(f["failed"])
        self.assertFalse(f["clean"])
        self.assertEqual(f["suspect"], ["上次你熬夜到三点"])


class SummaryMustExcludeFailures(TempDbMixin, unittest.TestCase):
    def _jg(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "judge_gate", Path(__file__).resolve().parents[1] / "scripts/judge_gate.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_all_failed_yields_no_mean(self):
        jg = self._jg()
        rows = [{"score": None, "failed": True} for _ in range(20)]
        s = jg._summary(rows)
        self.assertEqual(s["failed"], 20)
        self.assertIsNone(s["mean"])      # 以前这里会是 3.0
        self.assertEqual(s["ones"], 0)    # ones=0 曾经让门禁"通过"

    def test_partial_failure_excludes_failed_from_mean(self):
        jg = self._jg()
        rows = [{"score": 5, "failed": False}, {"score": 3, "failed": False},
                {"score": None, "failed": True}]
        s = jg._summary(rows)
        self.assertEqual(s["mean"], 4.0)
        self.assertEqual(s["failed"], 1)
        self.assertEqual(s["n"], 3)

    def test_pairing_drops_assistant_only_messages(self):
        jg = self._jg()
        rows = [
            ("user", "我有点撑不住", "r1", "qq_1", 100.0),
            ("assistant", "我在呢，别自己扛", "r1", "qq_1", 101.0),
            # care 回访罐头：只有 assistant 一条，没有 user 那一半
            ("assistant", "昨天你说「我有点撑不住」，今天好点没", None, "qq_1", 200.0),
            ("user", "在吗", "r2", "qq_1", 300.0),
        ]
        pairs = jg._pair_by_request(rows)
        self.assertEqual([p["reply"] for p in pairs], ["我在呢，别自己扛"])
        self.assertNotIn("昨天你说", str(pairs))

    def test_pairing_needs_both_halves(self):
        jg = self._jg()
        self.assertEqual(jg._pair_by_request([("user", "在吗", "r1", "s", 1.0)]), [])
        self.assertEqual(jg._pair_by_request([("assistant", "在", "r1", "s", 1.0)]), [])
        self.assertEqual(jg._pair_by_request([("user", "在吗", None, "s", 1.0)]), [])

    def test_missing_reference_is_detected(self):
        jg = self._jg()
        with patch.object(jg, "REFERENCE", [Path("/nonexistent/human_profile.md")]):
            self.assertEqual(jg._missing_reference(), ["/nonexistent/human_profile.md"])


if __name__ == "__main__":
    unittest.main()
