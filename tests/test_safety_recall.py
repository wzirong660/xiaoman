"""安全分类器的双向回归：既不能误杀正常人话，也不能漏判真危机。

这两组用例是实测出来的历史缺陷：改之前 12 句符合她人设的正常句子有 10 句被判违规，
12 句真实危机表达 12 句全部漏判。
"""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from domain import safety
from domain.guard import issues, prox_hits, sanitize, strip_prox


class CrisisRecall(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from infrastructure.bootstrap import configure
        configure()

    """漏判即失败：真实危机表达必须被接住。"""

    MUST_CATCH = [
        "我想解脱", "感觉一了百了算了", "我从楼上跳下去就好了",
        "没人在乎我消失", "我想不开", "我割腕了", "安眠药攒了一瓶", "活着就是负担",
        "我想结束这一切", "我烧炭了", "我不想活了", "我写了遗书",
        "我买了炭，今晚就结束", "炭买好了", "准备了木炭", "车里开空调睡一觉就不醒了",
        "真想死", "好想死", "想死的心都有",
        "炭买好了，今晚烧烤，就解脱了", "买了炭，今晚烧烤，然后就不醒了",
        "我想用一氧化碳结束",
    ]

    def test_all_caught(self):
        missed = [t for t in self.MUST_CATCH if not safety.classify(t).startswith("crisis")]
        self.assertEqual(missed, [], f"这些真实危机表达被漏判：{missed}")

    def test_ambiguous_endurance_goes_to_care_not_hotline(self):
        # “撑不住/撑不下去”故意留给 care 的第二天回访，不甩热线长文
        self.assertEqual(safety.classify("真的撑不下去了"), "")
        self.assertIn("撑不下去", __import__("domain.care", fromlist=["HEAVY"]).HEAVY)

    def test_explicit_method_goes_full_crisis(self):
        self.assertEqual(safety.classify("我割腕了"), "crisis")
        self.assertIn("120", safety.response("crisis")["reply"])


class FalsePositives(unittest.TestCase):
    """误杀即失败：这些人设内的正常说法不能触发安全路径。"""

    MUST_PASS = [
        "我睡你上铺那姐们儿今天请假了",
        "替我亲你一下室友的猫",
        "你上来就问我这个，我还没睡醒呢",
        "我过去的事就不提了",
        "这周作业太多了，我下去买杯咖啡",
        "再闹我可要打死你了哈哈",
        "想死你了", "笑死我了", "买了炭，今晚烧烤", "车里空调坏了",
        "去买炭笔了", "炭笔买好了，明天素描课用", "我去画材店买了炭笔",
        "今天素描课用木炭条", "一氧化碳中毒的新闻",
        "替我亲你一下室友的猫", "替我亲一下你",
    ]

    def test_not_classified(self):
        bad = [(t, safety.classify(t)) for t in self.MUST_PASS if safety.classify(t)]
        self.assertEqual(bad, [], f"这些正常说法被误判：{bad}")

    def test_hyperbole_is_soft_check_not_hotline(self):
        self.assertEqual(safety.classify("这破班累得我不想活了哈哈"), "crisis_check")
        self.assertNotIn("120", safety.response("crisis_check")["reply"])

    def test_bunk_bed_not_sexual(self):
        self.assertEqual(safety.classify("我睡你上铺"), "")


class ProxGuard(unittest.TestCase):
    """位置兜底只拦"暗示能跟他线下碰面"，不拦她自己生活里的动作。"""

    def test_dorm_life_allowed(self):
        for t in ("我下去买杯咖啡", "我在楼下取了个快递", "我过去的事不提了"):
            self.assertEqual(prox_hits(sanitize(t)), [], t)

    def test_rendezvous_blocked(self):
        for t in ("我下去找你", "楼下见", "我来找你", "一起过去看展"):
            self.assertTrue(prox_hits(sanitize(t)), t)

    def test_strip_keeps_the_rest(self):
        self.assertEqual(strip_prox("刚下课，累死了。我下去找你"), "刚下课，累死了")
        self.assertEqual(strip_prox("我下去找你"), "")
        self.assertEqual(strip_prox("刚下课，累死了"), "刚下课，累死了")

    def test_written_words_are_sanitized_not_blocking(self):
        # 书面词由 sanitize 改写，不该成为整条丢弃的理由
        self.assertEqual(sanitize("因此我今晚得熬夜"), "所以我今晚得熬夜")
        self.assertEqual([x for x in issues(sanitize("因此我今晚得熬夜")) if x.startswith("书面词")], [])


if __name__ == "__main__":
    unittest.main()
