"""全链路监管：测试标记扫描/公开仓库泄漏检查/本地仓库跟踪 最小回归。"""
from __future__ import annotations
import importlib.util, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


sv = _load("supervise", "scripts/supervise.py")
gs = _load("github_sync", "scripts/github_sync.py")


class T(unittest.TestCase):
    def test_marker_regex(self):
        self.assertTrue(sv.MARKER_RE.search("session_id=qq_1234567890"))
        self.assertTrue(sv.MARKER_RE.search("session_id=pending-live"))
        self.assertTrue(sv.MARKER_RE.search("session_id=http-task"))
        self.assertFalse(sv.MARKER_RE.search("session_id=qq_1000000000"))

    def test_local_files_has_no_runtime_logs(self):
        files = gs.local_files(ROOT)
        self.assertIn("README.md", files)
        bad = [f for f in files if f.startswith(("logs/", "traces/")) and f != "logs/eval/judge-baseline.json"]
        self.assertEqual(bad, [])
        self.assertNotIn("lore.db", files)
        self.assertNotIn("data/rsi/outbound-audit.md", files)

    def test_public_leaks_clean_now(self):
        self.assertEqual(sv.public_leaks(), [])


if __name__ == "__main__":
    unittest.main()
