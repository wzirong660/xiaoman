"""评测卫生：验收探针的标准答案不能出现在提示词的示范卡里。

历史缺陷：docs/10 的七句固定抽样（今天好累/我难受/你认识我吗/我俩咋加上的/在干嘛/吃了吗/晚安）
在 domain/fewshot.py 的 BANK 和 data/style-cards.curated.jsonl 里都存着逐字理想回答，
而 turn_service 调 build() 时没关 fewshot，direct 生产路径照吃——
于是"像人验收 ≥4 分"和 pro/flash 盲选测的是模型会不会照抄示例。
"""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from domain.fewshot import pick

GOLDEN_PROBES = [
    "今天好累", "我难受", "你认识我吗", "我俩咋加上的",
    "周末做什么", "在干嘛", "晚安", "吃了吗", "我有点烦",
]


class T(unittest.TestCase):
    def test_probe_never_gets_its_own_answer(self):
        for probe in GOLDEN_PROBES:
            for mode in ("daily", "emotional", "planning"):
                for his, her in pick(mode, probe, stage=3):
                    self.assertNotEqual(his.strip(), probe, f"{probe} 拿到了自己的标准答案：{her}")
                    self.assertNotIn(probe, his, f"{probe} 的示范卡包含原题：{his}")

    def test_still_returns_examples_for_unseen_input(self):
        # 去污染不能把示范整体关掉
        self.assertTrue(pick("emotional", "我被领导当众说了", stage=2))
        self.assertTrue(pick("daily", "刚到家", stage=2))


if __name__ == "__main__":
    unittest.main()
