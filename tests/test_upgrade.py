"""换模型对照的纯函数：指标、盲选、默认模型优先级。"""
from __future__ import annotations
import importlib.util
import os
import sys
import unittest
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R))
spec = importlib.util.spec_from_file_location("upgrade_script", R / "scripts/upgrade.py")
up = importlib.util.module_from_spec(spec)
spec.loader.exec_module(up)
import infrastructure.llm as llm


def row(q="在吗", golden="在呢", reply="在呢，刚起", guards=None, err="", lat=1.0):
    return {"q": q, "golden": golden, "reply": reply, "latency": lat,
            "guards": guards or [], "error": err, "sample": 0}


class T(unittest.TestCase):
    def test_metrics(self):
        rows = [row(reply="在呢，刚起"), row(reply="在呢"), row(reply="__ERROR__ Timeout", err="x"),
                row(reply="你说呢？")]
        m = up.metrics(rows)
        self.assertEqual(m["n"], 4)
        self.assertEqual(m["errors"], 1)
        self.assertEqual(m["copy_v1"], 1)          # "在呢" 与黄金答案一致
        self.assertEqual(m["ask_rate"], 0.33)
        self.assertGreater(m["avg_len"], 0)

    def test_blind_deterministic_and_reversible(self):
        cur = [row(q=f"q{i}", reply=f"cur{i}") for i in range(6)]
        can = [row(q=f"q{i}", reply=f"cand{i}") for i in range(6)]
        pairs, key = up.blind(cur, can, seed=7)
        pairs2, key2 = up.blind(cur, can, seed=7)
        self.assertEqual(pairs, pairs2)
        self.assertEqual(key, key2)
        for i, k in key.items():
            idx = int(i)
            first = pairs[idx]["j_first"]
            self.assertEqual(first, can[idx]["reply"] if k["甲"] == "candidate" else cur[idx]["reply"])

    def test_default_provider_env(self):
        old = os.environ.get("XIAOMAN_LLM")
        os.environ["XIAOMAN_LLM"] = "deepseek-flash"
        try:
            self.assertEqual(llm.default_provider(), "deepseek-flash")
        finally:
            if old is None:
                os.environ.pop("XIAOMAN_LLM", None)
            else:
                os.environ["XIAOMAN_LLM"] = old

    def test_default_provider_fallback(self):
        old = os.environ.pop("XIAOMAN_LLM", None)
        try:
            self.assertEqual(llm.default_provider(), "deepseek-pro")
        finally:
            if old is not None:
                os.environ["XIAOMAN_LLM"] = old


if __name__ == "__main__":
    unittest.main()
