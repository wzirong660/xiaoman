"""双栈隔离：8787 只能配 lore.db，8788 只能配 lore_test.db。"""
from __future__ import annotations
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from interfaces.http_api import check_db_port


class T(unittest.TestCase):
    def test_match(self):
        self.assertEqual(check_db_port(8787, "/x/lore.db"), "")
        self.assertEqual(check_db_port(8788, "/x/lore_test.db"), "")

    def test_mismatch(self):
        self.assertIn("必须配 lore.db", check_db_port(8787, "/x/lore_test.db"))
        self.assertIn("必须配 lore_test.db", check_db_port(8788, "/x/lore.db"))

    def test_other_ports_ignored(self):
        self.assertEqual(check_db_port(9999, "/x/whatever.db"), "")


if __name__ == "__main__":
    unittest.main()
