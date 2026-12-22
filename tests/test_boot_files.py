"""运行所需的“非代码文件”不能被清理误删：brain/VERSION、prompt、配置等（worker/API 启动会读）。"""
from __future__ import annotations
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = [
    "brain/VERSION", "brain/prompts/loop_control_v0.md", "brain/prompts/speaker_v1.md",
    "brain/prompts/decision_v1.md", "data/model.json", "data/world.json",
    "data/canary/config.json", "data/incidents/incidents.jsonl", "docs/182-用户判断表-2026-12-22.md",
]


class T(unittest.TestCase):
    def test_required_runtime_files_exist(self):
        missing = [p for p in REQUIRED if not (ROOT / p).is_file()]
        self.assertEqual(missing, [], f"清理误删了运行文件：{missing}")

    def test_brain_version_readable(self):
        v = (ROOT / "brain/VERSION").read_text(encoding="utf-8").strip()
        self.assertTrue(v, "brain/VERSION 为空")


if __name__ == "__main__":
    unittest.main()
