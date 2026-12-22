import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from infrastructure.db import connect, ensure_indexes
from _tmpdb import TempDbMixin

class T(TempDbMixin, unittest.TestCase):
    def test_indexes(self):
        c=connect(); ensure_indexes(c)
        names={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        c.close()
        for n in ("idx_entities_stage_kind","idx_triggers_keyword","idx_events_at","idx_state_key"):
            self.assertIn(n,names)
    def test_wal(self):
        c=connect(); mode=c.execute("PRAGMA journal_mode").fetchone()[0]; c.close()
        self.assertEqual(mode.lower(),"wal")
if __name__=="__main__": unittest.main()
