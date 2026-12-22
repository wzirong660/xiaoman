"""写回→检索闭环：夜间回写的事实必须真的能被检索到。

历史缺陷：nightly 传 triggers=[]，而 retrieve() 是 entities JOIN triggers（INNER），
零 trigger 的事实永远查不到——生产库跑了 5 天，夜间回写事实 0 条、threads 0 条。
"""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain.memory import retrieve, add_his_fact
from infrastructure.sqlite_memory import auto_triggers


class T(TempDbMixin, unittest.TestCase):
    def test_auto_triggers_extracts_keywords(self):
        self.assertIn("成都", auto_triggers("他在成都工作"))
        self.assertIn("喜欢", auto_triggers("他喜欢猫"))
        self.assertTrue(auto_triggers("他"))       # 退化输入也不能返回空

    def test_fact_without_explicit_triggers_is_retrievable(self):
        add_his_fact("他在成都工作", session_id="s1")
        got = retrieve("成都最近冷不冷", stage=3, session_id="s1")
        self.assertTrue(any("成都" in (x["summary"] or "") for x in got), got)

    def test_night_writeback_roundtrip(self):
        # 完全照 nightly.writeback_facts 的调用形状
        add_his_fact("他养了一只叫团子的猫", triggers=[], source="夜间回写", session_id="s2")
        got = retrieve("团子今天乖不乖", stage=3, session_id="s2")
        self.assertTrue(any("团子" in (x["summary"] or "") for x in got), got)

    def test_no_silent_unretrievable_facts(self):
        """任何写进去的他的事实都必须至少有一个检索词，否则等于只写不读。"""
        fid = add_his_fact("他下周三要考英语", session_id="s3")
        got = retrieve("下周三考什么来着", stage=3, session_id="s3")
        self.assertTrue(any(x["id"] == fid for x in got), got)


if __name__ == "__main__":
    unittest.main()
