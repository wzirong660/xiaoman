"""事件过期时间在一轮之内必须钉住。

nightly 会给动态事件设 expires（梦 3 天、日常小结 2 天），而 recent_events 过去在
每次调用时各取一次 time.time()。一轮里 prompt/foundation/review 会各查一次事件，
到点的那条可能在两次查询之间消失——她刚说完昨晚的梦，下一句就否认。
"""
import sys, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _tmpdb import TempDbMixin
import domain.memory as memory


class EventExpiryIsPinnable(TempDbMixin, unittest.TestCase):
    def test_now_can_be_pinned_across_calls(self):
        base = time.time()
        memory.add_event("昨晚梦到画室漏水", kind="梦", source="做梦", session_id="s",
                         at=base - 3 * 86400, expires=base - 1)
        pinned = base - 3600                      # 一小时前，事件还没过期
        first = memory.recent_events(5, include_static=False, session_id="s", now=pinned)
        second = memory.recent_events(5, include_static=False, session_id="s", now=pinned)
        self.assertEqual([e["summary"] for e in first], [e["summary"] for e in second])
        self.assertEqual(len(first), 1)

    def test_unpinned_uses_current_time(self):
        base = time.time()
        memory.add_event("已经过期的小事", kind="日常", source="整理", session_id="s",
                         at=base - 5 * 86400, expires=base - 86400)
        self.assertEqual(memory.recent_events(5, include_static=False, session_id="s"), [])

    def test_static_events_never_expire(self):
        base = time.time()
        memory.add_event("他叫阿泽", kind="身份", source="他说", session_id="s",
                         at=base - 400 * 86400, expires=0, static=True)
        self.assertEqual([e["summary"] for e in
                          memory.recent_events(5, include_static=True, session_id="s", now=base)],
                         ["他叫阿泽"])


if __name__ == "__main__":
    unittest.main()
