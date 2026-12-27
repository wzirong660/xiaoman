"""真实聊天 · 影子思考：不锚定实际回复、withhold 清空 draft、开关默认关、落盘只写日志。"""
import datetime, json, os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from application import chat_shadow as sh

STATE = {"day_plan": json.dumps({"morning": "睡到九点多", "lunch": "食堂", "afternoon": "画室", "evening": "回宿舍", "mood": "闷"}, ensure_ascii=False),
         "energy_state": json.dumps({"energy": 48, "energy_level": "低", "sleep_debt": 5.3}, ensure_ascii=False),
         "emotion_state": json.dumps({"label": "闷，但松了点", "cause": "小组拖", "need": "想松一下", "valence": 0.1, "arousal": 40, "control": 50}, ensure_ascii=False),
         "agency_state": json.dumps({"chosen": {"label": "回宿舍歇着", "when": "下午"}}, ensure_ascii=False),
         "relationship_stage": 2}

class T(unittest.TestCase):
    def test_prompt_has_layers_and_does_not_anchor_actual(self):
        st = sh._read_stable()
        msgs = sh.build_prompt(st, STATE, "歇会儿", [{"role": "assistant", "content": "上一条"}], datetime.datetime(2026, 12, 19, 13, 47))
        u = msgs[1]["content"]
        for tag in ("【A 稳定自己", "【B 现在的自己", "【O 客观事实", "【S 身体/情绪", "【W 我们的最近", "【π 此刻什么更重", "他刚发的话", "【选项"):
            self.assertIn(tag, u, tag)
        self.assertIn("歇会儿", u); self.assertIn("画室", u); self.assertIn("不要管实际回了什么", u)
        self.assertIn("reply_short", u); self.assertIn("withhold", u); self.assertIn("draft", u)
        self.assertIn("影子思考", msgs[0]["content"]); self.assertIn("只输出一个 JSON", msgs[0]["content"])

    def test_normalize_modes_and_withhold(self):
        d = sh.normalize({"choice": "withhold", "draft": "算了不说", "thinking": "不想回", "confidence": 2})
        self.assertEqual(d["choice"], "withhold"); self.assertEqual(d["draft"], ""); self.assertEqual(d["confidence"], 1.0)
        d2 = sh.normalize({"choice": "whatever", "draft": "x", "confidence": "a"})
        self.assertEqual(d2["choice_raw"], "whatever"); self.assertIsNone(d2["confidence"])
        self.assertEqual(d2["pull"], {"toward": "", "afraid": "", "hesitation": ""})

    def test_schedule_off_and_never_writes_db(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("XIAOMAN_SHADOW", None)
            self.assertFalse(sh.maybe_schedule("歇会儿", "好", session_id="s"))
        with tempfile.TemporaryDirectory() as td, patch.dict(os.environ, {"XIAOMAN_SHADOW_LOG_DIR": td}):
            class _Mem:
                @staticmethod
                def get_state(session_id="default"): return STATE
                @staticmethod
                def recent_messages(session_id="default", limit=20): return [{"role": "user", "content": "歇会儿"}, {"role": "assistant", "content": "好"}]
            with patch("infrastructure.llm.chat", return_value='{"thinking":"不想动","choice":"reply_short","draft":"好","why":"累","confidence":0.6}'), \
                 patch("domain.ports.memory", return_value=_Mem()):
                rec = sh.run_shadow("歇会儿", "好", session_id="s", now_dt=datetime.datetime(2026, 12, 19, 13, 47), source="live")
            self.assertEqual(rec["shadow"]["choice"], "reply_short"); self.assertEqual(rec["shadow"]["draft"], "好")
            files = list(Path(td).glob("shadow-*.jsonl")); self.assertEqual(len(files), 1)
            row = json.loads(files[0].read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(row["actual"], "好"); self.assertEqual(row["source"], "live")



    def test_state_snapshot_and_source(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td, patch.dict(os.environ, {"XIAOMAN_SHADOW_LOG_DIR": td}):
            with patch("infrastructure.llm.chat", return_value='{"thinking":"有点累","choice":"reply_short","draft":"嗯，先歇会儿","why":"低电","confidence":0.5}'):
                rec = sh.run_shadow("在干嘛", "", session_id="cf", now_dt=datetime.datetime(2026, 12, 19, 20, 0),
                                    context=[{"role": "user", "content": "在干嘛"}], state_override=STATE,
                                    source="counterfactual")
            snap = rec.get("state_snapshot") or {}
            self.assertEqual(rec["source"], "counterfactual")
            self.assertEqual(snap["source"], "counterfactual")
            self.assertTrue(snap.get("stable_self", {}).get("hash"))
            self.assertEqual(snap["day_plan"]["morning"], "睡到九点多")
            self.assertEqual(snap["energy"]["energy"], 48)
            self.assertEqual(snap["emotion"]["label"], "闷，但松了点")
            self.assertIn("state_hash", snap)


if __name__ == "__main__":
    unittest.main()
