"""schema 版本：新库写 user_version、旧库自动升级、未来库拒绝启动。"""
from __future__ import annotations
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from infrastructure import db


class T(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "t.db"

    def tearDown(self):
        self._tmp.cleanup()

    def test_new_db_version(self):
        c = db.connect(self.path)
        db.ensure_schema(c)
        self.assertEqual(db.schema_version(c), db.SCHEMA_VERSION)
        c.close()

    def test_legacy_db_upgraded(self):
        c = db.connect(self.path)
        db.ensure_schema(c)
        c.execute("PRAGMA user_version=0")
        c.commit(); c.close()
        c = db.connect(self.path)
        db.ensure_schema(c)
        self.assertEqual(db.schema_version(c), db.SCHEMA_VERSION)
        c.close()

    def test_future_db_refused(self):
        c = db.connect(self.path)
        db.ensure_schema(c)
        c.execute("PRAGMA user_version=999")
        c.commit(); c.close()
        c = db.connect(self.path)
        with self.assertRaises(RuntimeError):
            db.ensure_schema(c)
        c.close()


if __name__ == "__main__":
    unittest.main()
