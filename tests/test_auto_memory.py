import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
from domain.auto_memory import remember
from domain.memory import his_facts, retrieve, delete_his_fact

class T(TempDbMixin, unittest.TestCase):
    def test_explicit_fact(self):
        r=remember("我在示例市工作", "s1")
        self.assertTrue(r["written"])
        self.assertIn("示例市", "".join(x["summary"] for x in his_facts("s1")))
        self.assertIn(r["id"], [x["id"] for x in retrieve("示例市", stage=1, session_id="s1")])
    def test_daily_not_written(self):
        self.assertFalse(remember("今天好累", "s1")["written"])
    def test_question_not_written(self):
        self.assertFalse(remember("我住哪", "s1")["written"])
    def test_sensitive_not_written(self):
        self.assertFalse(remember("我前女友昨天找我", "s1")["written"])
    def test_duplicate(self):
        self.assertTrue(remember("我喜欢拍照", "s1")["written"])
        self.assertFalse(remember("我喜欢拍照", "s1")["written"])
    def test_shared_by_owner_and_delete(self):
        r=remember("我喜欢拍照", "s1")
        # 他的资料跨会话共享：s2 也看得见，并记下是从哪个会话写进来的
        self.assertEqual([x["id"] for x in his_facts("s2")], [r["id"]])
        self.assertEqual(his_facts("s2")[0]["session_id"], "s1")
        self.assertIn(r["id"], [x["id"] for x in retrieve("拍照", stage=1, session_id="s2")])
        # owner 才是隔离边界：别的 owner 既看不到也删不掉
        self.assertEqual(his_facts("s1", owner_id="other"), [])
        self.assertFalse(delete_his_fact(r["id"], "s1", owner_id="other"))
        self.assertTrue(delete_his_fact(r["id"], "s1"))
        self.assertFalse(delete_his_fact(r["id"], "s1"))
        self.assertEqual(his_facts("s2"), [])
if __name__=="__main__": unittest.main()
