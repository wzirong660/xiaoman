import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain.prompt import build

class T(TempDbMixin, unittest.TestCase):
    def test_raw_message_is_last_user(self):
        raw = "今天好累，不想说话"
        msgs, _ = build(raw, stage=1)
        self.assertEqual(msgs[-1], {"role": "user", "content": raw})

    def test_persona(self):
        s, _ = build("年糕呢"); self.assertIn("余小满", s[0]["content"])
    def test_cat_fact(self):
        s, facts = build("年糕呢"); self.assertIn("年糕", s[0]["content"]); self.assertIn("cat", [x["id"] for x in facts])
    def test_event_in_prompt(self):
        from domain.memory import add_event, delete_event
        eid = add_event("__测试事件进提示词__", kind="测试", source="测试", impact='{"mood":-0.1}')
        msgs, _ = build("今天怎么样", stage=0, foundation=False, fewshot=False)
        self.assertIn("__测试事件进提示词__", msgs[0]["content"])
        delete_event(eid)
    def test_stage(self):
        from datetime import date
        s, _ = build("你最近忙什么", day=date(2027,10,1)); self.assertIn("大四", s[0]["content"])
    def test_relationship_bg_override_not_persisted(self):
        from domain.memory import get_state
        s, _ = build("在干嘛", stage=2, relationship_bg="临时背景XYZ", overrides={"familiarity": 0.9, "trust": 0.9})
        self.assertIn("临时背景XYZ", s[0]["content"]); self.assertIn("亲近", s[0]["content"])
        self.assertNotEqual(get_state().get("relationship_bg"), "临时背景XYZ")
        self.assertNotEqual(get_state().get("familiarity"), "0.9")
    def test_history_validation(self):
        s, _ = build("在干嘛", history=[{"role":"user","content":"早"},{"role":"system","content":"坏"},{"role":"assistant"}, "垃圾", {"role":"user","content":""}])
        roles = [m["role"] for m in s]
        self.assertEqual(roles, ["system", "user", "user"])
    def test_no_key_at_import(self):
        # build() 不碰密钥；没 key 的机器也能拼提示词
        import infrastructure.llm as llm
        self.assertTrue(callable(llm.key))

if __name__ == "__main__": unittest.main()
