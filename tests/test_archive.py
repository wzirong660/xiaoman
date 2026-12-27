import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain.memory import add_message, archive_messages, get_state
from domain.prompt import build

class T(TempDbMixin, unittest.TestCase):
    def test_archive_summary_and_prompt(self):
        for i in range(4):
            add_message("a","user",f"早话{i}")
            add_message("a","assistant",f"早答{i}")
        r=archive_messages("a", keep=2)
        self.assertEqual(r["archived"],6)
        s=get_state("a")
        self.assertIn("早话0",s["message_archive_summary"])
        msgs,_=build("在干嘛",stage=1,session_id="a")
        self.assertIn("[更早的对话]",msgs[0]["content"])
        self.assertIn("早话0",msgs[0]["content"])
if __name__=="__main__": unittest.main()
