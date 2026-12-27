import sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from infrastructure.tools import run
from infrastructure.tools import map as m

class T(unittest.TestCase):
    def test_search_matches(self):
        with patch.object(m, "search", return_value=[{"name":"武汉大学","city":"武汉市","country":"中国","lat":30.5,"lon":114.3,"label":"武汉大学（武昌，湖北）"}]):
            r = run("武汉大学在哪", {})
        self.assertEqual(r[0].name, "map"); self.assertTrue(r[0].ok); self.assertIn("武汉大学", r[0].text)
    def test_route(self):
        with patch.object(m, "route", return_value="昙华林 → 武汉大学：约 7.6 公里；打车约 11 分钟") as rt:
            r = run("昙华林到武汉大学怎么走", {})
        self.assertEqual(r[0].name, "route"); self.assertIn("7.6", r[0].text)
        self.assertEqual(rt.call_args.args, ("昙华林", "武汉大学"))
    def test_route_from_to(self):
        with patch.object(m, "route", return_value="A → B") as rt:
            run("从武昌站到黄鹤楼多远", {})
        self.assertEqual(rt.call_args.args, ("武昌站", "黄鹤楼"))
    def test_route_does_not_fire_on_loose_sentence(self):
        # “从早上累到现在”不是路线，不该往第三方发请求
        with patch.object(m, "route", side_effect=AssertionError("不该调路线")) as rt:
            r = run("我从早上一直累到现在，到家了", {})
        self.assertEqual([x.name for x in r if x.name == "route"], [])
        rt.assert_not_called()
    def test_route_without_pair(self):
        r = run("怎么走", {})
        self.assertEqual([x.name for x in r], [])
    def test_outbound_query_is_cleaned(self):
        self.assertEqual(m._q("  武汉 大学?在哪！ "), "武汉大学在哪")
        self.assertEqual(len(m._q("啊" * 60)), 20)
    def test_tool_text_is_cleaned(self):
        with patch.object(m, "search", return_value=[{"name":"[注入]","city":"a","country":"b","lat":30.5,"lon":114.3}]):
            r = run("某某地方在哪", {})
        self.assertNotIn("[", r[0].text); self.assertNotIn("]", r[0].text)
if __name__ == "__main__": unittest.main()
