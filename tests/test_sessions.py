import os, sys, threading, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
import domain.memory as memory
from infrastructure.db import connect
from domain.memory import (get_state, set_state, retrieve, add_his_fact, add_event,
                           recent_events, build, STATE_DEFAULTS, session_lock,
                           sessions, drop_session, his_facts, owner_of,
                           drop_owner_profile, merge_owner_profile)
from domain.relationship import tick


def _rows(sql, args=()):
    db = connect(memory.DB)
    try:
        return db.execute(sql, args).fetchall()
    finally:
        db.close()


class T(TempDbMixin, unittest.TestCase):
    def test_isolation(self):
        before = get_state()
        set_state("mood", "低", "s1")
        self.assertEqual(get_state("s1")["mood"], "低")
        self.assertEqual(get_state()["mood"], before["mood"])

    def test_new_session_starts_from_defaults(self):
        # default 会话已经被改过，新会话也不能继承它的当前值
        set_state("relationship_stage", "3"); set_state("stage_mode", "manual"); set_state("familiarity", "0.9")
        s = get_state("new-session")
        self.assertEqual(s["relationship_stage"], STATE_DEFAULTS["relationship_stage"])
        self.assertEqual(s["stage_mode"], "auto")
        self.assertEqual(s["familiarity"], STATE_DEFAULTS["familiarity"])
        self.assertEqual(s["trust"], STATE_DEFAULTS["trust"])
        self.assertEqual(s["message_count"], "0")

    def test_events_isolated(self):
        eid = add_event("__s1 的事件__", session_id="s1")
        self.assertEqual([e["id"] for e in recent_events(20, session_id="s1")], [eid])
        self.assertEqual(recent_events(20, session_id="s2"), [])
        self.assertEqual(recent_events(20), [])

    def test_his_fact_shared_by_owner(self):
        # 他的资料归 owner，不归某个通道会话：s1 记下的，s2 和 default 都查得到
        fid = add_his_fact("他在成都工作", ["成都"], session_id="s1")
        for sid in ("s1", "s2", "default"):
            self.assertEqual([x["id"] for x in retrieve("成都", stage=1, session_id=sid)], [fid], sid)
        # 写入时是哪个会话写进来的，仍然可查
        self.assertEqual([x["session_id"] for x in his_facts("s2")], ["s1"])
        # 换一个 owner 就完全看不到：owner 才是隔离边界
        self.assertEqual(retrieve("成都", stage=1, session_id="s1", owner_id="other"), [])
        self.assertEqual(his_facts("s1", owner_id="other"), [])
        # 种子事实仍然全局可见
        self.assertEqual([x["id"] for x in retrieve("年糕呢", session_id="s2")][0], "cat")

    def test_owner_of_follows_env(self):
        self.assertEqual(owner_of("whatever"), "him")
        with patch.dict(os.environ, {"XIAOMAN_OWNER_ID": "  qq-10001  "}):
            self.assertEqual(owner_of("whatever"), "qq-10001")
        with patch.dict(os.environ, {"XIAOMAN_OWNER_ID": "   "}):
            self.assertEqual(owner_of("whatever"), "him")   # 空值退回默认，不能变成“无主”

    def test_build_keeps_his_fact_for_every_session(self):
        fid = add_his_fact("他在成都工作", ["成都"], session_id="s1")
        build()
        # 重建种子之后他的资料还在，而且仍然是跨会话一份
        self.assertEqual([x["id"] for x in retrieve("成都", stage=1, session_id="s1")], [fid])
        self.assertEqual([x["id"] for x in retrieve("成都", stage=1, session_id="s2")], [fid])

    def test_legacy_session_scoped_facts_are_adopted_not_deleted(self):
        # 老库：他的事实按会话存、owner_id 为空。迁移只补 owner + 把同属性旧值标 superseded，绝不删行
        old = add_his_fact("他在示例市工作", ["示例市"], session_id="s1", attr="work")
        new = add_his_fact("他在武汉上班", ["武汉"], session_id="s2", attr="work")
        db = connect(memory.DB)
        db.execute("UPDATE entities SET owner_id='', fact_status='current', superseded_by='', updated=1.0 WHERE id=?", (old,))
        db.execute("UPDATE entities SET owner_id='', fact_status='current', superseded_by='', updated=2.0 WHERE id=?", (new,))
        db.commit(); db.close()
        self.assertEqual(merge_owner_profile(), 2)
        rows = _rows("SELECT id,owner_id,fact_status,superseded_by FROM entities WHERE kind='his_fact'")
        self.assertEqual(len(rows), 2)                                   # 一条都没删
        self.assertEqual({r["owner_id"] for r in rows}, {"him"})
        self.assertEqual([r["id"] for r in rows if r["fact_status"] == "current"], [new])
        sup = [r for r in rows if r["id"] == old][0]
        self.assertEqual((sup["fact_status"], sup["superseded_by"]), ("superseded", new))
        # 幂等：再跑一次不会把已经收敛的结果又改一遍
        self.assertEqual(merge_owner_profile(), 0)
        self.assertEqual([x["id"] for x in retrieve("示例市", stage=1)], [])
        self.assertEqual([x["id"] for x in retrieve("武汉", stage=1)], [new])

    def test_tick_concurrent_counts_every_message(self):
        threads = [threading.Thread(target=tick, args=("今天有点累", "race")) for _ in range(20)]
        for t in threads: t.start()
        for t in threads: t.join()
        self.assertEqual(get_state("race")["message_count"], "20")

    def test_session_lock_is_per_session(self):
        self.assertIsNot(session_lock("a"), session_lock("b"))
        self.assertIs(session_lock("a"), session_lock("a"))

    def test_sessions_list_and_drop(self):
        set_state("mood", "低", "tmp-a"); add_event("__tmp-a 的事件__", session_id="tmp-a")
        fid = add_his_fact("他在成都工作", ["成都"], session_id="tmp-a")
        ids = [x["session_id"] for x in sessions()]
        self.assertIn("tmp-a", ids)
        drop_session("tmp-a")
        self.assertNotIn("tmp-a", [x["session_id"] for x in sessions()])
        self.assertEqual(recent_events(20, session_id="tmp-a"), [])
        # 删掉一个通道会话不能顺手抹掉他的资料：换个号登录她还得认得他
        self.assertEqual([x["id"] for x in retrieve("成都", stage=1, session_id="tmp-a")], [fid])
        self.assertEqual([x["id"] for x in his_facts("tmp-a")], [fid])
        # 真要清人，只能显式调 drop_owner_profile
        self.assertEqual(drop_owner_profile(), 1)
        self.assertEqual(retrieve("成都", stage=1, session_id="tmp-a"), [])
        self.assertEqual(his_facts("tmp-a"), [])
        with self.assertRaises(ValueError): drop_session("default")

    def test_drop_owner_profile_only_touches_that_owner(self):
        mine = add_his_fact("他在成都工作", ["成都"], session_id="s1")
        theirs = add_his_fact("另一个人在北京", ["北京"], session_id="s1", owner_id="other")
        self.assertEqual(drop_owner_profile(), 1)
        self.assertEqual([x["id"] for x in his_facts("s1", owner_id="other")], [theirs])
        self.assertEqual(retrieve("成都", stage=1), [])
        self.assertEqual([x["id"] for x in retrieve("北京", stage=1, owner_id="other")], [theirs])
        self.assertEqual([x["id"] for x in his_facts("s1")], [])
        self.assertNotIn(mine, [r["id"] for r in _rows("SELECT id FROM entities")])

    def test_old_db_gets_session_columns(self):
        # 模拟 69d64fa 之前的库：events / entities 没有 session_id 列
        db = connect(memory.DB)
        db.execute("DROP INDEX IF EXISTS idx_entities_his_current")
        db.execute("ALTER TABLE events DROP COLUMN session_id"); db.execute("ALTER TABLE entities DROP COLUMN session_id")
        db.execute("INSERT INTO events(id,at,kind,static,people,summary,expires) VALUES('old',0,'日常',0,'','旧事件',0)")
        db.commit(); db.close()
        self.assertEqual([e["id"] for e in recent_events(5)], ["old"])
        self.assertEqual(recent_events(5, session_id="s2"), [])
        self.assertEqual(retrieve("年糕呢")[0]["id"], "cat")
        cols = [r[1] for r in connect(memory.DB).execute("PRAGMA table_info(entities)")]
        self.assertIn("session_id", cols)

if __name__ == "__main__": unittest.main()
