import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain.memory import add_message, recent_messages, clear_messages

class T(TempDbMixin, unittest.TestCase):
    def test_order_and_isolation(self):
        add_message("a","user","一")
        add_message("a","assistant","二")
        add_message("b","user","别的")
        self.assertEqual([x["content"] for x in recent_messages("a")], ["一","二"])
        self.assertEqual([x["content"] for x in recent_messages("b")], ["别的"])
    def test_clear(self):
        add_message("a","user","一")
        clear_messages("a")
        self.assertEqual(recent_messages("a"), [])
if __name__=="__main__": unittest.main()
