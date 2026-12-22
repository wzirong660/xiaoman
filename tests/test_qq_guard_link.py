"""QQ 链路看门狗纯决策：NapCat 在线但 6199 无 ESTABLISHED 时，观察→重启 adapter→重启 NapCat。"""
from __future__ import annotations
import importlib.util, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("qq_guard_under_test", ROOT / "scripts/qq_guard.py")
qg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qg)


class T(unittest.TestCase):
    def test_online_and_link_ok_clears(self):
        a, s = qg.link_decision(1000, True, True, {"down_since": 900, "restarts": 2})
        self.assertEqual((a, s), ("clear", {}))

    def test_unknown_or_offline_does_not_touch(self):
        self.assertEqual(qg.link_decision(1000, None, True, {})[0], "wait")
        a, s = qg.link_decision(1000, False, False, {"down_since": 900})
        self.assertEqual((a, s), ("clear", {}))

    def test_observe_then_restart_adapter_then_napcat(self):
        t = 1000.0
        a, s = qg.link_decision(t, False, True, {})
        self.assertEqual(a, "observe"); self.assertEqual(s["down_since"], t)
        a, s = qg.link_decision(t + 30, False, True, s)
        self.assertEqual(a, "wait")
        a, s = qg.link_decision(t + 50, False, True, s, down_sec=45)
        self.assertEqual(a, "restart_adapter"); self.assertEqual(s["restarts"], 1)
        # 冷却中不重复重启
        a, s = qg.link_decision(t + 100, False, True, s, down_sec=45, cooldown=180)
        self.assertEqual(a, "wait")
        a, s = qg.link_decision(t + 240, False, True, s, down_sec=45, cooldown=180)
        self.assertEqual(a, "restart_adapter"); self.assertEqual(s["restarts"], 2)
        a, s = qg.link_decision(t + 430, False, True, s, down_sec=45, cooldown=180, napcat_after=2)
        self.assertEqual(a, "restart_napcat"); self.assertEqual(s["restarts"], 0); self.assertEqual(s["napcat_restarts"], 1)

    def test_current_link_probe(self):
        v = qg.link_up()
        self.assertIn(v, (True, False, None))   # 只验证探测不抛异常；环境可能无连接


if __name__ == "__main__":
    unittest.main()
