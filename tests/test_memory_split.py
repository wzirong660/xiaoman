"""记忆拆分第一刀（docs/77）：state/session 从 sqlite_memory 抽到 infrastructure.memory.state。

验证：
- 旧入口（infrastructure.sqlite_memory / domain.memory）与新模块是同一批函数，读写同步；
- 新模块能直接在 facade 之前 import，不循环；
- tests/_tmpdb 改 sqlite_memory.DB 切临时库对 state 模块继续生效（不能把 DB 快照绑定）。
"""
from __future__ import annotations
import datetime, os, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
import infrastructure.db as db
import infrastructure.sqlite_memory as facade
from infrastructure.db import connect
from infrastructure.memory import state
from domain import memory as domain_memory

R = Path(__file__).resolve().parents[1]
MOVED = ("owner_of", "session_lock", "_ts", "get_state", "set_state", "_update_state",
         "update_state", "sessions", "drop_session", "drop_owner_profile", "merge_owner_profile")


class T(TempDbMixin, unittest.TestCase):
    def test_facade_reexports_same_objects(self):
        # 旧入口必须还能拿到同名函数，而且是 state 里同一对象（不是重复实现）
        for name in MOVED:
            self.assertIs(getattr(facade, name), getattr(state, name), name)
        self.assertIs(facade.STATE_DEFAULTS, state.STATE_DEFAULTS)
        self.assertIs(domain_memory.get_state, state.get_state)
        self.assertIs(domain_memory.set_state, state.set_state)
        self.assertIs(domain_memory.sessions, state.sessions)
        self.assertIs(domain_memory.drop_session, state.drop_session)

    def test_facade_and_state_read_write_same_state(self):
        # 新模块写 → 旧入口读
        state.set_state("mood", "低", "split")
        self.assertEqual(facade.get_state("split")["mood"], "低")
        self.assertEqual(domain_memory.get_state("split")["mood"], "低")
        # 旧入口写 → 新模块读
        facade.set_state("mood", "挺好", "split")
        self.assertEqual(state.get_state("split")["mood"], "挺好")
        # default 会话也走同一张 state 表
        facade.set_state("location", "画室")
        self.assertEqual(state.get_state()["location"], "画室")
        # 多 key 事务写入
        state.update_state({"mood": "平静", "trust": "0.3"}, "split")
        got = facade.get_state("split")
        self.assertEqual((got["mood"], got["trust"]), ("平静", "0.3"))
        # 新会话从默认值起步，不继承 default 会话
        fresh = state.get_state("split-new")
        self.assertEqual(fresh["mood"], state.STATE_DEFAULTS["mood"])
        self.assertEqual(fresh["trust"], state.STATE_DEFAULTS["trust"])

    def test_update_state_accepts_facade_connection(self):
        # set_delivery / archive_messages 仍从 facade 传同一个连接给 _update_state
        conn = facade._db()
        try:
            state._update_state(conn, {"delivery_note": "没送到", "mood": "低"}, "split-conn")
            conn.commit()
        finally:
            conn.close()
        got = state.get_state("split-conn")
        self.assertEqual((got["delivery_note"], got["mood"]), ("没送到", "低"))

    def test_sessions_and_drop_session_via_state(self):
        state.update_state({"mood": "低", "message_count": "3", "relationship_stage": "2"}, "split-a")
        rows = {x["session_id"]: x for x in state.sessions()}
        self.assertIn("split-a", rows)
        self.assertEqual((rows["split-a"]["messages"], rows["split-a"]["stage"]), (3, 2))
        # 会话的 events/messages 一起清；他的资料跨会话保留
        facade.add_event("split-a 的事件", session_id="split-a")
        facade.add_message("split-a", "user", "在吗")
        fid = facade.add_his_fact("他在成都工作", ["成都"], session_id="split-a")
        facade.drop_session("split-a")
        self.assertNotIn("split-a", [x["session_id"] for x in state.sessions()])
        self.assertEqual(facade.recent_events(20, session_id="split-a"), [])
        self.assertEqual(facade.recent_messages("split-a"), [])
        self.assertEqual(state.get_state("split-a")["mood"], state.STATE_DEFAULTS["mood"])
        self.assertEqual([x["id"] for x in facade.his_facts("split-a")], [fid])
        with self.assertRaises(ValueError):
            state.drop_session("default")

    def test_owner_profile_helpers_via_state(self):
        mine = facade.add_his_fact("他在成都工作", ["成都"], session_id="split-o")
        theirs = facade.add_his_fact("另一个人在北京", ["北京"], session_id="split-o", owner_id="other")
        self.assertEqual(state.drop_owner_profile(), 1)
        self.assertEqual(facade.his_facts("split-o"), [])
        self.assertEqual([x["id"] for x in facade.his_facts("split-o", owner_id="other")], [theirs])
        self.assertNotIn(mine, [x["id"] for x in facade.his_facts("split-o", owner_id="other")])
        # 遗留按会话存的资料收回 canonical owner：补 owner、同属性留最新、不删行
        old = facade.add_his_fact("他在示例市工作", ["示例市"], session_id="s1", attr="work")
        new = facade.add_his_fact("他在武汉上班", ["武汉"], session_id="s2", attr="work")
        conn = connect(facade.DB)
        try:
            conn.execute("UPDATE entities SET owner_id='', fact_status='current', superseded_by='', updated=1.0 WHERE id=?", (old,))
            conn.execute("UPDATE entities SET owner_id='', fact_status='current', superseded_by='', updated=2.0 WHERE id=?", (new,))
            conn.commit()
        finally:
            conn.close()
        self.assertEqual(state.merge_owner_profile(), 2)
        self.assertEqual([x["id"] for x in facade.his_facts("session")], [new])
        self.assertEqual(state.merge_owner_profile(), 0)

    def test_state_follows_current_facade_db(self):
        # 当前临时库：写入并确认落在这个文件里
        first_db = Path(facade.DB)
        state.set_state("split_marker", "first-db")
        self.assertTrue(first_db.exists())
        conn = connect(first_db)
        try:
            row = conn.execute("SELECT value FROM state WHERE key='split_marker'").fetchone()
        finally:
            conn.close()
        self.assertEqual(row[0], "first-db")
        # 按 _tmpdb 的方式切到第二个临时库：state 必须跟着 facade.DB 当前值走
        with tempfile.TemporaryDirectory() as d2:
            second_db = Path(d2) / "second.db"
            try:
                facade.DB = second_db; db.DB_PATH = second_db
                facade.build()
                self.assertNotIn("split_marker", state.get_state())
                state.set_state("split_marker", "second-db")
                self.assertEqual(facade.get_state()["split_marker"], "second-db")
                conn = connect(second_db)
                try:
                    row = conn.execute("SELECT value FROM state WHERE key='split_marker'").fetchone()
                finally:
                    conn.close()
                self.assertEqual(row[0], "second-db")
                # 切回第一个临时库，旧数据还在；两个库互不污染
                facade.DB = first_db; db.DB_PATH = first_db
                self.assertEqual(state.get_state()["split_marker"], "first-db")
                self.assertNotEqual(first_db, second_db)
            finally:
                facade.DB = first_db; db.DB_PATH = first_db

    def test_owner_ts_and_lock_from_state(self):
        self.assertEqual(state.owner_of("whatever"), "him")
        with patch.dict(os.environ, {"XIAOMAN_OWNER_ID": "  qq-10001  "}):
            self.assertEqual(state.owner_of(), "qq-10001")
        with patch.dict(os.environ, {"XIAOMAN_OWNER_ID": "   "}):
            self.assertEqual(state.owner_of(), "him")
        self.assertEqual(state._ts(1000), 1000.0)
        at = datetime.datetime(2026, 12, 16, 12, 0)
        self.assertAlmostEqual(state._ts(at), at.timestamp())
        # 旧测试 patch memory.time.time 时，state 里的时间函数也要跟着被钉住
        with patch.object(facade.time, "time", return_value=1000.5):
            self.assertEqual(state._ts(), 1000.5)
        self.assertIs(state.session_lock("a"), facade.session_lock("a"))
        self.assertIs(state.session_lock("a"), state.session_lock("a"))
        self.assertIsNot(state.session_lock("a"), state.session_lock("b"))

    def test_state_module_imports_before_facade(self):
        # 先 import 新模块再 import facade：不能循环 import，懒加载仍能自动建库读写
        with tempfile.TemporaryDirectory() as td:
            env = dict(os.environ, XIAOMAN_DB=str(Path(td) / "sub.db"))
            code = (
                "from infrastructure.memory.state import get_state, set_state, sessions, drop_session\n"
                "import infrastructure.sqlite_memory as facade\n"
                "set_state('mood', 'ok')\n"
                "print(get_state()['mood'])\n"
                "print(facade.get_state is get_state, facade.set_state is set_state)\n"
            )
            r = subprocess.run([sys.executable, "-c", code], cwd=R, env=env,
                               capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip().splitlines(), ["ok", "True True"])


if __name__ == "__main__": unittest.main()
