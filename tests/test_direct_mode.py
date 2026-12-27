import sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
import application.turn_service as ts

class T(TempDbMixin, unittest.TestCase):
    def test_direct_skips_rewrite(self):
        def boom(*a,**k): raise AssertionError("should not rewrite")
        with patch.object(ts,"llm_chat",return_value="直出这句。") as mc, \
             patch.object(ts,"polish",side_effect=boom), \
             patch.object(ts,"review",side_effect=boom):
            r=ts.reply("今天好累",history=[],trace=False,session_id="s",direct=True)
        self.assertEqual(r["reply"],"直出这句。")
        self.assertEqual(r["final_mode"],"direct")
        # 第一次调用（原始输入）；"直出这句。"会被半步检查判成死胡同再调一次，所以看 call_args_list[0]
        self.assertEqual(mc.call_args_list[0][0][0][-1],{"role":"user","content":"今天好累"})
if __name__=="__main__": unittest.main()
