import json, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from domain import style_bank

class T(unittest.TestCase):
    def test_scene(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"cards.jsonl"
            p.write_text(json.dumps({"id":"x","scene":"greeting","stage":0,"his":"hello","her":"嗨，怎么啦","usage":"curated","use":["rhythm"]},ensure_ascii=False)+"\n",encoding="utf-8")
            style_bank._cache.clear()
            with patch.object(style_bank,"CARDS",p):
                self.assertEqual(style_bank.pick("hello",stage=1), [("hello","嗨，怎么啦")])
if __name__=="__main__": unittest.main()
