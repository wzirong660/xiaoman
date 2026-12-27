"""OpenAI 兼容 provider：智谱/百炼/硅基流动等都能用同一套配置。"""
from __future__ import annotations
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import infrastructure.llm as llm


class T(unittest.TestCase):
    def test_body_uses_env(self):
        with patch.dict(os.environ, {"XIAOMAN_OPENAI_BASE": "https://api.example.com/v1",
                                     "XIAOMAN_OPENAI_MODEL": "glm-4-flash",
                                     "XIAOMAN_OPENAI_KEY": "k"}, clear=False):
            url, body = llm._body("openai", [{"role": "user", "content": "hi"}], 100, 0.3, 0.9)
        self.assertEqual(url, "https://api.example.com/v1/chat/completions")
        self.assertEqual(body["model"], "glm-4-flash")
        self.assertNotIn("thinking", body)

    def test_missing_config_raises(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("XIAOMAN_OPENAI")}
        with patch.dict(os.environ, env, clear=True):
            with self.assertRaises(ValueError):
                llm._openai_config()

    def test_deepseek_key_env(self):
        old = os.environ.get("DEEPSEEK_API_KEY"); old2 = os.environ.get("XIAOMAN_DEEPSEEK_KEY")
        os.environ["DEEPSEEK_API_KEY"] = "sk-local-test"; os.environ.pop("XIAOMAN_DEEPSEEK_KEY", None)
        try:
            self.assertEqual(llm.key("deepseek"), "sk-local-test")
            self.assertEqual(llm.key("deepseek-pro"), "sk-local-test")
        finally:
            if old is None: os.environ.pop("DEEPSEEK_API_KEY", None)
            else: os.environ["DEEPSEEK_API_KEY"] = old
            if old2 is not None: os.environ["XIAOMAN_DEEPSEEK_KEY"] = old2

    def test_key_from_env(self):
        with patch.dict(os.environ, {"XIAOMAN_OPENAI_KEY": "abc"}, clear=False):
            self.assertEqual(llm.key("openai"), "abc")

    def test_default_provider_env(self):
        with patch.dict(os.environ, {"XIAOMAN_LLM": "openai"}, clear=False):
            self.assertEqual(llm.default_provider(), "openai")


if __name__ == "__main__":
    unittest.main()
