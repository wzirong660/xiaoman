"""QQ 通道（OneBot v11）：合并、气泡、以及这一轮新加的安全/可靠性边界。

不连 NapCat、不连 HTTP API、不出网：所有 IO 都打桩。
"""
import asyncio, os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

try:
    import interfaces.qq_adapter as qq
    QQ_UNAVAILABLE = ""
except ImportError as exc:      # 系统 3.9 没装 websockets：整组用例跳过，不算失败
    qq = None
    QQ_UNAVAILABLE = f"interfaces.qq_adapter 不可用：{exc}"


def run(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


def _quiet(fn, *a, **k):
    """跑一遍 adapter 逻辑，但别把它的 stderr 日志喷进测试输出。"""
    with patch.object(qq, "_log", lambda *x: None):
        return fn(*a, **k)


@unittest.skipIf(qq is None, QQ_UNAVAILABLE)
class T(unittest.TestCase):
    def test_text(self):
        self.assertEqual(qq._text({"message":"晚安"}),"晚安")
        self.assertEqual(qq._text({"message":[{"type":"text","data":{"text":"你"}}]}),"你")
        self.assertEqual(qq._text({"message":[{"type":"at","data":{"qq":"1"}}]}),"@1")
    def test_bubbles(self):
        with patch.object(qq, "_log", lambda *a: None):     # 截断会打日志，别喷到测试输出里
            self.assertEqual(qq._bubbles("嗯\n\n我在\n第三行\n第四行"),["嗯","我在","第三行第四行"])
            self.assertEqual(qq._bubbles("短句"),["短句"])
            self.assertLessEqual(len(qq._bubbles("一"*120)),3)
            self.assertEqual(qq._bubbles("   "),[])
    def test_merge(self):
        self.assertEqual(qq._merge_text(["在吗","在吗",""]),"在吗")
        self.assertEqual(qq._merge_text(["在吗","看看这个"]),"在吗\n看看这个")

    def test_delay(self):
        self.assertLess(qq._delay("晚安"),3.5)
        self.assertGreaterEqual(qq._delay("晚安"),0)

    def test_ok_is_strict(self):
        # 只有明确成功才算成功；缺字段/failed 一律当失败，不能把“没发出去”当“发出去了”
        for good in ({"status":"ok","retcode":0}, {"retcode":0}, {"status":"ok"}):
            self.assertTrue(qq._ok(good), good)
        for bad in ({"status":"failed","retcode":-1,"error":"timeout"}, {"status":"failed"},
                    {"retcode":-1}, {"retcode":100}, {}, {"status":"async"}, None, "ok", [], 0):
            self.assertFalse(qq._ok(bad), bad)

    def test_onebot_failure_carries_retcode(self):
        # 发送异常时必须返回带 retcode 的 dict，交给 _ok 判失败
        with patch.object(qq.urllib.request, "urlopen", side_effect=OSError("connection refused")):
            r = _quiet(qq._onebot, "send_private_msg", {"user_id": 1, "message": "x"})
        self.assertFalse(qq._ok(r))
        self.assertEqual((r["status"], r["retcode"]), ("failed", -1))
        self.assertIn("connection refused", r["error"])

    def test_env_or_file_precedence(self):
        without = {k: v for k, v in os.environ.items() if k != "QQ_X"}
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "token.txt"
            path.write_text("  文件里的值  ", encoding="utf-8")
            missing = Path(td) / "nope.txt"
            # 环境变量优先，而且两边都要 strip
            with patch.dict(os.environ, {"QQ_X": "  环境里的值  "}):
                self.assertEqual(qq._env_or_file("QQ_X", path), "环境里的值")
                # 文件不在也不能把环境变量的值吞掉
                self.assertEqual(qq._env_or_file("QQ_X", missing), "环境里的值")
            # 没有环境变量才读文件
            with patch.dict(os.environ, without, clear=True):
                self.assertEqual(qq._env_or_file("QQ_X", path), "文件里的值")
                self.assertEqual(qq._env_or_file("QQ_X", missing), "")
            # 环境变量是空串/空白等于没给，仍然回落到文件
            for blank in ("", "   "):
                with patch.dict(os.environ, {"QQ_X": blank}):
                    self.assertEqual(qq._env_or_file("QQ_X", path), "文件里的值")

    def test_authed_requires_matching_bearer_token(self):
        class Req:
            def __init__(self, headers): self.headers = headers
        class WS:
            def __init__(self, headers): self.request = Req(headers)
        with patch.object(qq, "ONEBOT_TOKEN", "s3cret"):
            self.assertTrue(qq._authed(WS({"Authorization": "Bearer s3cret"})))
            for bad in ("Bearer wrong", "Bearer s3cretx", "s3cret", "Bearer ", "", None):
                self.assertFalse(qq._authed(WS({"Authorization": bad})), bad)
            self.assertFalse(qq._authed(WS({})))                  # 完全没带 header
            self.assertFalse(qq._authed(WS(None)))                # 连 request 都没有
        # 没配 token 时不拦（由 _preflight 决定是否允许启动）
        with patch.object(qq, "ONEBOT_TOKEN", ""):
            self.assertTrue(qq._authed(WS({})))

    def test_handler_closes_ws_on_bad_token(self):
        class WS:
            def __init__(self): self.request = type("R", (), {"headers": {"Authorization": "Bearer nope"}})()
            self.closed = None
            async def close(self, code=None, reason=None): self.closed = (code, reason)
            def __aiter__(self): raise AssertionError("鉴权失败就不该开始收消息")
        ws = WS()
        with patch.object(qq, "ONEBOT_TOKEN", "s3cret"), patch.object(qq, "_log", lambda *a: None):
            run(qq.handler(ws))
        self.assertEqual(ws.closed, (4401, "unauthorized"))

    def test_preflight_is_fail_close(self):
        # 三样都齐了才让启动
        with patch.object(qq, "API_TOKEN", "t"), patch.object(qq, "OWNER", "10001"), \
             patch.object(qq, "ONEBOT_TOKEN", "o"), patch.object(qq, "_log", lambda *a: None):
            self.assertTrue(qq._preflight())
        # 白名单为空 = 对全 QQ 开放，必须拒绝启动
        for missing in ({"API_TOKEN": ""}, {"OWNER": ""}, {"ONEBOT_TOKEN": ""}):
            with patch.object(qq, "API_TOKEN", "t"), patch.object(qq, "OWNER", "10001"), \
                 patch.object(qq, "ONEBOT_TOKEN", "o"), patch.dict(qq.__dict__, missing), \
                 patch.object(qq, "_log", lambda *a: None):
                self.assertFalse(qq._preflight(), missing)
        # 显式打开 ONEBOT_ALLOW_NO_TOKEN 才允许无 token 启动
        with patch.object(qq, "API_TOKEN", "t"), patch.object(qq, "OWNER", "10001"), \
             patch.object(qq, "ONEBOT_TOKEN", ""), patch.object(qq, "ALLOW_NO_ONEBOT_TOKEN", True), \
             patch.object(qq, "_log", lambda *a: None):
            self.assertTrue(qq._preflight())

    def test_main_async_refuses_to_serve_when_preflight_fails(self):
        with patch.object(qq, "_preflight", return_value=False), \
             patch.object(qq, "_wait_api", side_effect=AssertionError("不该去连 API")), \
             patch.object(qq.websockets, "serve", side_effect=AssertionError("不该起 WS")):
            run(qq.main_async(0))       # 直接返回，不抛

    def test_handler_ignores_everyone_but_owner(self):
        seen = []
        async def fake_queue(uid, ev): seen.append(uid)
        events = [
            '{"post_type":"message","message_type":"private","user_id":10001,"message":"在吗","message_id":1}',
            '{"post_type":"message","message_type":"private","user_id":99999,"message":"在吗","message_id":2}',
            '{"post_type":"message","message_type":"group","user_id":10001,"message":"在吗","message_id":3}',
            '{"post_type":"notice","user_id":10001}',
            '不是 JSON',
        ]
        class WS:
            """假反向 WS：只喂事件，不真连 NapCat。"""
            def __init__(self, token="Bearer o"):
                self.request = type("R", (), {"headers": {"Authorization": token}})()
            def __aiter__(self):
                async def gen():
                    for e in events:
                        yield e
                return gen()
        with patch.object(qq, "ONEBOT_TOKEN", "o"), patch.object(qq, "OWNER", "10001"), \
             patch.object(qq, "_queue", fake_queue):
            run(qq.handler(WS()))
        self.assertEqual(seen, ["10001"])
        # 白名单为空时 fail-close：谁都不回
        seen.clear()
        with patch.object(qq, "ONEBOT_TOKEN", "o"), patch.object(qq, "OWNER", ""), \
             patch.object(qq, "_queue", fake_queue):
            run(qq.handler(WS()))
        self.assertEqual(seen, [])

    def test_turn_lock_is_per_uid(self):
        qq._turn_locks.clear()
        a1, a2, b1 = qq._turn_lock("1"), qq._turn_lock("1"), qq._turn_lock("2")
        self.assertIs(a1, a2)
        self.assertIsNot(a1, b1)
        self.assertIsInstance(a1, asyncio.Lock)
        qq._turn_locks.clear()

    def test_running_batch_is_never_cancelled(self):
        """合并批次一旦进入 running，后到的消息不能取消它——否则已经在路上的回复会被丢掉。"""
        async def scenario():
            qq._batches.clear(); qq._turn_locks.clear()
            delivered = []
            async def fake_deliver(uid, batch): delivered.append(list(batch["texts"]))
            with patch.object(qq, "_deliver", fake_deliver), \
                 patch.object(qq, "MERGE_SECONDS", 0.05), patch.object(qq, "MAX_WAIT", 5.0):
                await qq._queue("7", {"message": [{"type": "text", "data": {"text": "第一句"}}], "message_id": "m1"})
                first = qq._batches["7"]["task"]
                await asyncio.sleep(0.08)                       # 等它进 running
                self.assertEqual(qq._batches.get("7"), None)    # 批次已出队
                self.assertFalse(first.cancelled())
                await qq._queue("7", {"message": [{"type": "text", "data": {"text": "第二句"}}], "message_id": "m2"})
                second = qq._batches["7"]["task"]
                self.assertIsNot(second, first)                 # 新一轮，另起批次
                self.assertFalse(first.cancelled())             # 老批次没被取消
                await asyncio.gather(first, second)
            return delivered
        delivered = run(scenario())
        self.assertEqual(delivered, [["第一句"], ["第二句"]])
        qq._batches.clear(); qq._turn_locks.clear()

    def test_waiting_batch_merges_and_cancels_previous_timer(self):
        """还在 waiting 的批次：后到的消息应该并进来，只回一次。"""
        async def scenario():
            qq._batches.clear(); qq._turn_locks.clear()
            delivered = []
            async def fake_deliver(uid, batch): delivered.append(list(batch["texts"]))
            with patch.object(qq, "_deliver", fake_deliver), \
                 patch.object(qq, "MERGE_SECONDS", 0.2), patch.object(qq, "MAX_WAIT", 5.0):
                await qq._queue("7", {"message": [{"type": "text", "data": {"text": "在吗"}}], "message_id": "m1"})
                first = qq._batches["7"]["task"]
                await asyncio.sleep(0.02)
                await qq._queue("7", {"message": [{"type": "text", "data": {"text": "在不在"}}], "message_id": "m2"})
                try:
                    await first                                 # 等取消真的落地
                except asyncio.CancelledError:
                    pass
                self.assertTrue(first.cancelled())              # waiting 阶段的旧定时器可以被取消
                batch = qq._batches["7"]
                self.assertEqual(batch["texts"], ["在吗", "在不在"])
                self.assertEqual(batch["ids"], ["m1", "m2"])
                await batch["task"]
            return delivered
        delivered = run(scenario())
        self.assertEqual(delivered, [["在吗", "在不在"]])
        qq._batches.clear(); qq._turn_locks.clear()

    def test_deliver_reports_failure_when_send_fails(self):
        reported = []
        async def scenario():
            with patch.object(qq, "_mark_read", lambda mid: asyncio.sleep(0)), \
                 patch.object(qq, "_reply", return_value="我在"), \
                 patch.object(qq, "_send", return_value=(False, 0)), \
                 patch.object(qq, "_report_delivery", lambda *a: reported.append(a)), \
                 patch.object(qq, "_log", lambda *a: None):
                await qq._deliver("7", {"texts": ["在吗"], "images": [], "hints": [], "ids": ["m1"]})
        run(scenario())
        self.assertEqual(reported, [("7", "qq:m1-m1", False, "我在")])

    def test_deliver_skips_empty_reply(self):
        reported = []
        async def scenario():
            with patch.object(qq, "_mark_read", lambda mid: asyncio.sleep(0)), \
                 patch.object(qq, "_reply", return_value=""), \
                 patch.object(qq, "_send", side_effect=AssertionError("空回复不该发送")), \
                 patch.object(qq, "_report_delivery", lambda *a: reported.append(a)), \
                 patch.object(qq, "_log", lambda *a: None):
                await qq._deliver("7", {"texts": ["在吗"], "images": [], "hints": [], "ids": ["m1"]})
        run(scenario())
        self.assertEqual(reported, [])

    def test_proactive_never_resends_a_task_it_already_sent(self):
        """ack 没到但消息已经发出去了：只能补 ack，绝不重发。"""
        sent, acked = [], []

        async def fake_send(uid, text):
            sent.append((uid, text)); return True, 1

        async def scenario():
            qq._sent_tasks.clear()
            with patch.object(qq, "OWNER", "10001"), patch.object(qq, "POLL_SECONDS", 0.02), \
                 patch.object(qq, "_api", return_value={"tasks": [{"id": "t1", "text": "早安"}]}), \
                 patch.object(qq, "_send", fake_send), \
                 patch.object(qq, "_ack", lambda tid, sid, ok, error="": acked.append((tid, ok, error)) or True):
                task = asyncio.ensure_future(qq.proactive())
                await asyncio.sleep(0.12)      # 足够轮询好几圈
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

        run(scenario())
        self.assertEqual(sent, [("10001", "早安")])       # 消息只发了一次
        self.assertGreaterEqual(len(acked), 1)            # 后续几圈只补 ack，不重发
        self.assertEqual(set(acked), {("t1", True, "")})
        qq._sent_tasks.clear()


if __name__=="__main__": unittest.main()
