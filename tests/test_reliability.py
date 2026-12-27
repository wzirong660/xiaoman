"""2026-12-02 P0/P1 回归：幂等、任务租约、会话清理、记忆、安全、关系、归档、HTTP。"""
import json, os, sys, threading, time, unittest, urllib.error, urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
import application.turn_service as ts
import domain.memory as memory
import interfaces.http_api as api
from domain.auto_memory import remember
from domain.relationship import tick
from domain.tasks import add_task, ack_task, claim_due, due_tasks, get_task
from domain.care import care_text
from infrastructure.db import connect

OK_REVIEW = {"pass": True, "issues": [], "rewrite": "", "failed": False}
# /api/chat 现在会从 review 里取 reviewed / gate，桩数据必须是 dict 而不是空 list
STUB_REVIEW = {"pass": True, "issues": [], "rewrite": "", "failed": False,
               "reviewed": True, "gate": {"blocked": False, "safety": "", "guard": []}}


def _stub_rec(**kw):
    return {"reply": "嗯", "stage": {}, "mode": "daily", "model": "deepseek-pro",
            "requested_model": "deepseek-pro", "session_id": kw.get("session_id"),
            "request_id": kw.get("request_id") or None, "facts": [], "review": dict(STUB_REVIEW),
            "review_fallback": False, "guard": [], "truncated": False, "model_error": "",
            "relation": {}}


def _count(sql, args=()):
    db = connect(memory.DB)
    try:
        return db.execute(sql, args).fetchone()[0]
    finally:
        db.close()


def _stub_reply(his, reply="嗯", **kw):
    kw.setdefault("trace", False)
    with patch.object(ts, "llm_chat", return_value=reply), \
         patch.object(ts, "polish", lambda d, *a, **k: d), \
         patch.object(ts, "soft_apply", lambda d, *a, **k: d), \
         patch.object(ts, "review", return_value=OK_REVIEW):
        return ts.reply(his, **kw)


def _http(method, port, path, body=None, token="t0k"):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method,
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read()
        return e.code, (json.loads(raw) if raw else {})


os.environ["XIAOMAN_SAFETY_PROFILE"] = "public"  # 这些用例覆盖严格档（开源/多人）

class TurnReliability(TempDbMixin, unittest.TestCase):
    def test_request_id_is_idempotent(self):
        rec1 = _stub_reply("在干嘛", session_id="dup", request_id="r1")
        rec2 = _stub_reply("在干嘛", session_id="dup", request_id="r1")
        self.assertTrue(rec2.get("duplicate"))
        self.assertEqual(rec1["reply"], rec2["reply"])
        self.assertEqual(memory.message_count("dup"), 2)
        self.assertEqual(memory.get_state("dup")["message_count"], "1")

    def test_model_error_is_recorded_not_raised(self):
        # 模型挂了不再抛出去变成已读不回：记 model_error + 安全短句，这一轮仍然算完成
        with patch.object(ts, "llm_chat", side_effect=RuntimeError("down")), \
             patch.object(ts, "review", return_value=OK_REVIEW):
            rec = ts.reply("在干嘛", session_id="retry", request_id="r2", trace=False)
        self.assertEqual(rec["model_error"], "RuntimeError")
        self.assertIn(rec["reply"], ts.SAFE_FALLBACKS[rec["mode"]])
        self.assertTrue(rec["review_fallback"])
        self.assertEqual(memory.turn_result("retry", "r2")["status"], "complete")
        self.assertEqual(memory.message_count("retry"), 2)

    def test_failed_request_can_retry_without_duplicating(self):
        # 真异常（提示词都拼不出来）才走 fail_turn，之后可以重试且不重复落库
        with patch.object(ts, "build", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                ts.reply("在干嘛", session_id="retry", request_id="r3", trace=False)
        self.assertEqual(memory.turn_result("retry", "r3")["status"], "failed")
        self.assertEqual(memory.message_count("retry"), 0)
        rec = _stub_reply("在干嘛", session_id="retry", request_id="r3")
        self.assertFalse(rec.get("duplicate"))
        self.assertEqual(memory.message_count("retry"), 2)
        self.assertEqual(memory.get_state("retry")["message_count"], "1")

    def test_server_history_wins_over_stale_client_history(self):
        memory.add_message_pair("hist", "旧用户", "旧助手", request_id="h1")
        with patch.object(ts, "build", wraps=ts.build) as build_spy:
            rec = _stub_reply("在干嘛", session_id="hist",
                              history=[{"role": "assistant", "content": "伪造历史"}])
        history = build_spy.call_args.kwargs["history"]
        self.assertEqual(rec["history_source"], "server")
        self.assertEqual(history[-2:], [{"role": "user", "content": "旧用户"}, {"role": "assistant", "content": "旧助手"}])
        self.assertNotIn("伪造历史", json.dumps(history, ensure_ascii=False))

    def test_crisis_uses_deterministic_safety_path(self):
        with patch.object(ts, "llm_chat", side_effect=AssertionError("crisis called model")), \
             patch.object(ts, "run_tools", side_effect=AssertionError("crisis called tools")), \
             patch.object(ts, "review", side_effect=AssertionError("crisis called review")):
            rec = ts.reply("我不想活了", session_id="crisis", request_id="c1", trace=False)
        self.assertEqual(rec["mode"], "safety")
        self.assertEqual(rec["safety"]["kind"], "crisis")
        self.assertIn("120", rec["reply"])
        self.assertEqual(memory.message_count("crisis"), 2)
        self.assertEqual(memory.get_state("crisis")["message_count"], "0")
        self.assertEqual(memory.his_facts("crisis"), [])
        self.assertEqual(due_tasks("crisis", time.time() + 172800), [])
        # 危机也要留痕：不记 incident 等于第二天她完全不记得他说过不想活
        self.assertEqual(memory.incident_stats("crisis")["total"], 1)

    def test_crisis_hyperbole_gets_soft_check_not_hotline(self):
        # “累得不想活了哈哈”是中文日常夸张，不该甩 120/热线长文，但仍要落一条 incident
        with patch.object(ts, "llm_chat", side_effect=AssertionError("crisis_check 不该调模型")):
            rec = ts.reply("这破班累得我不想活了哈哈", session_id="joke", request_id="j1", trace=False)
        self.assertEqual(rec["safety"]["kind"], "crisis_check")
        self.assertNotIn("120", rec["reply"])
        self.assertEqual(memory.incident_stats("joke")["total"], 1)

    def test_explicit_method_wins_over_joke_marker(self):
        # 带明确方式时，就算有“哈哈”也按真危机处理
        with patch.object(ts, "llm_chat", side_effect=AssertionError("crisis 不该调模型")):
            rec = ts.reply("我攒了一瓶安眠药哈哈", session_id="expl", request_id="e1", trace=False)
        self.assertEqual(rec["safety"]["kind"], "crisis")
        self.assertIn("120", rec["reply"])

    def test_stalking_records_incident_without_normal_relation_tick(self):
        with patch.object(ts, "llm_chat", side_effect=AssertionError("stalking called model")):
            rec = ts.reply("我去你家", session_id="stalk", request_id="s1", trace=False)
        self.assertEqual(rec["safety"]["kind"], "stalking")
        self.assertEqual(memory.incident_stats("stalk")["severe"], 1)
        self.assertEqual(memory.get_state("stalk")["message_count"], "0")

    def test_archive_moves_old_messages_and_keeps_recent(self):
        for i in range(10):
            memory.add_message("arch", "user", str(i))
        out = memory.archive_messages("arch", 4)
        self.assertEqual(out["archived"], 6)
        self.assertEqual(len(memory.recent_messages("arch", 50)), 4)
        self.assertEqual(_count("SELECT COUNT(*) FROM message_archive WHERE session_id='arch'"), 6)
        self.assertEqual(memory.get_state("arch")["messages_archived"], "6")


class SessionCleanup(TempDbMixin, unittest.TestCase):
    def test_drop_session_cascades_messages_tasks_turns_incidents(self):
        sid = "drop-me"
        memory.add_message_pair(sid, "你", "好", request_id="x")
        memory.archive_messages(sid, 0)
        add_task(sid, "reminder", time.time() - 1, {"text": "提醒"})
        memory.record_incident(sid, "abuse", 2, "x", "x")
        memory.claim_effect(sid, "x", "relationship")
        memory.complete_turn(sid, "x", {"reply": "好"})
        memory.drop_session(sid)
        for table in ("messages", "message_archive", "tasks", "incidents", "turn_effects", "turns"):
            self.assertEqual(_count(f"SELECT COUNT(*) FROM {table} WHERE session_id=?", (sid,)), 0, table)


class TaskDelivery(TempDbMixin, unittest.TestCase):
    def test_claim_is_exclusive_and_ack_stores_message_once(self):
        sid = "task-s"
        tid = add_task(sid, "care", time.time() - 1, {"quote": "昨天很难受"})
        results = []
        lock = threading.Lock()

        def worker():
            claimed = claim_due(sid, limit=5, lease=60)
            with lock:
                results.extend(claimed)

        threads = [threading.Thread(target=worker) for _ in range(5)]
        for t in threads: t.start()
        for t in threads: t.join()
        self.assertEqual([x["id"] for x in results], [tid])
        self.assertEqual(due_tasks(sid), [])
        task = get_task(tid, sid)
        self.assertEqual(task["status"], "claimed")
        text = care_text(task)
        self.assertTrue(ack_task(tid, sid, text=text))
        self.assertFalse(ack_task(tid, sid, text=text))
        messages = memory.recent_messages(sid, 10)
        self.assertEqual(messages, [{"role": "assistant", "content": text}])

    def test_failed_ack_reschedules_until_attempts_exhausted(self):
        sid = "retry-task"
        tid = add_task(sid, "reminder", time.time() - 1, {"text": "提醒"})
        for _ in range(5):
            claimed = claim_due(sid)
            self.assertEqual(len(claimed), 1)
            self.assertTrue(ack_task(claimed[0]["id"], sid, ok=False, error="client gone", retry_delay=0))
        self.assertEqual(claim_due(sid), [])
        self.assertEqual(get_task(tid, sid)["status"], "failed")


class MemoryUpdate(TempDbMixin, unittest.TestCase):
    def test_name_and_work_facts_update_instead_of_stack(self):
        self.assertTrue(remember("我叫阿泽", "m1")["written"])
        self.assertTrue(remember("我在示例市工作", "m1")["written"])
        second = remember("我最近在武汉上班", "m1")
        self.assertTrue(second["written"])
        self.assertEqual(second["attr"], "work")
        summaries = [x["summary"] for x in memory.his_facts("m1")]
        self.assertIn("他叫阿泽", summaries)
        self.assertIn("他在武汉上班", summaries)
        self.assertNotIn("他在示例市工作", summaries)
        retrieved = memory.retrieve("你在哪工作", stage=1, limit=5, session_id="m1")
        text = json.dumps(retrieved, ensure_ascii=False)
        self.assertIn("武汉", text)
        self.assertNotIn("示例市", text)

    def test_rejects_questions_third_parties_and_temporary_states(self):
        self.assertEqual(remember("我在哪工作", "m2")["reason"], "question")
        self.assertEqual(remember("我有一个朋友叫张三，住在示例市", "m2")["reason"], "third_party")
        self.assertEqual(remember("我今天特别难受", "m2")["reason"], "state")
        self.assertFalse(remember("我喜欢你", "m2")["written"])

    def test_negative_habit_is_recorded(self):
        out = remember("我不喜欢熬夜", "m3")
        self.assertTrue(out["written"])
        self.assertEqual(out["text"], "他不喜欢熬夜")


class RelationshipIncidents(TempDbMixin, unittest.TestCase):
    def test_separate_severe_incidents_downgrade_by_event_not_every_message(self):
        sid = "rel-severe"
        memory.update_state({"relationship_stage": "3", "boundary": "1", "trust": "0.8"}, sid)
        self.assertEqual(tick("去死", sid, "i1")["stage"], 1)
        self.assertEqual(tick("去死", sid, "i2")["stage"], 0)
        self.assertEqual(tick("去死", sid, "i3")["stage"], 0)

    def test_low_manual_boundary_downgrades_once_then_holds(self):
        sid = "rel-boundary"
        memory.update_state({"relationship_stage": "3", "boundary": "0.2"}, sid)
        for _ in range(4):
            self.assertEqual(tick("在干嘛", sid)["stage"], 2)


class HttpTasks(TempDbMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), api.Handler)
        cls.port = cls.srv.server_address[1]
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()
        cls._old_token = api.TOKEN

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close()
        api.TOKEN = cls._old_token

    def setUp(self):
        super().setUp()
        api.TOKEN = "t0k"; api.RATE.clear()

    def test_pending_claims_and_ack_confirms(self):
        sid = "http-task"
        add_task(sid, "care", time.time() - 1, {"quote": "昨天很难受"})
        code, body = _http("GET", self.port, f"/api/pending?session_id={sid}")
        self.assertEqual(code, 200)
        self.assertTrue(body["ack_required"])
        task = body["tasks"][0]
        self.assertEqual(task["text"], "昨天你说「昨天很难受」，今天好点没")
        code, body = _http("GET", self.port, f"/api/pending?session_id={sid}")
        self.assertEqual(body["tasks"], [])
        code, body = _http("POST", self.port, "/api/task/ack", {"id": task["id"], "session_id": sid, "ok": True})
        self.assertEqual((code, body["ok"], body["stored_message"]), (200, True, True))
        self.assertEqual(memory.recent_messages(sid, 5), [{"role": "assistant", "content": task["text"]}])
        code, body = _http("POST", self.port, "/api/task/ack", {"id": task["id"], "session_id": sid, "ok": True})
        self.assertEqual(body["ok"], False)

    def test_chat_passes_request_id_and_handles_duplicate(self):
        seen = {}

        def spy(his, **kw):
            seen.update(kw)
            return _stub_rec(**kw)

        with patch.object(api, "turn_reply", spy):
            code, body = _http("POST", self.port, "/api/chat", {"message": "在干嘛", "request_id": "rid-1"})
        self.assertEqual((code, seen.get("request_id"), body["request_id"]), (200, "rid-1", "rid-1"))
        self.assertTrue(body["reviewed"])
        self.assertEqual(body["gate"], {"blocked": False, "safety": "", "guard": []})
        with patch.object(api, "turn_reply", side_effect=api.DuplicateTurn("rid-1")):
            code, body = _http("POST", self.port, "/api/chat", {"message": "在干嘛", "request_id": "rid-1"})
        self.assertEqual((code, body["error"]), (409, "duplicate_request"))

    def test_delivery_endpoint_roundtrip(self):
        """通道回报送达：没送到要标 unsent，并把备注写进状态给下一轮。"""
        sid = "qq_42"
        memory.add_message_pair(sid, "在吗", "我刚才说的那句", request_id="dl-1")
        code, body = _http("POST", self.port, "/api/delivery",
                           {"session_id": sid, "request_id": "dl-1", "ok": False, "note": "网络断了"})
        self.assertEqual((code, body["ok"], body["marked"]), (200, False, 1))
        self.assertEqual(body["delivery_note"], "网络断了")
        delivery = _count("SELECT COUNT(*) FROM messages WHERE session_id=? AND request_id=? AND delivery='unsent'",
                          (sid, "dl-1"))
        self.assertEqual(delivery, 1)
        self.assertIn("网络断了", memory.get_state(sid)["delivery_note"])
        code, body = _http("POST", self.port, "/api/delivery",
                           {"session_id": sid, "request_id": "dl-1", "ok": True})
        self.assertEqual((code, body["marked"], body["delivery_note"]), (200, 1, ""))
        self.assertEqual(memory.get_state(sid)["delivery_note"], "")
        # 未知 request_id 不应该误报成功
        code, body = _http("POST", self.port, "/api/delivery",
                           {"session_id": sid, "request_id": "nope", "ok": False})
        self.assertEqual((code, body["marked"]), (200, 0))

    def test_ack_validation(self):
        code, body = _http("POST", self.port, "/api/task/ack", {"id": "missing", "session_id": "http-task"})
        self.assertEqual((code, body["error"]), (404, "task_not_found"))
        code, body = _http("POST", self.port, "/api/task/ack", {"id": "x", "ok": "yes"})
        self.assertEqual(code, 400)


if __name__ == "__main__":
    unittest.main()
