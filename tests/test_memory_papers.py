"""记忆衰减的论文落地：半衰期、提取练习、间隔、到期排序；旧 API 与阈值行为不变。

文献与"论文结论 / 工程近似"的边界见 domain/forgetting.py 模块 docstring。这里只测行为：
- 旧 stability/retention/should_archive/should_forget 的公式与 0.35/0.15 阈值不回归；
- Settles & Meeder (2016) 的 p = 2^(-Δ/h) 半衰期表示与旧 retention 一致；
- 复习/主动提取练习/间隔越多，半衰期越长、忘得越慢；
- Roediger & Karpicke (2006) 测试效应的方向：提取练习比多一次普通复习更稳；
- Pavlik & Anderson (2005) 间隔效应的方向：隔开的提取比挨着的更稳；
- 到期判断与优先级排序、0 天/无复习/大量复习等边界。
"""
from __future__ import annotations
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from domain import forgetting as f


class T(unittest.TestCase):
    def test_legacy_formula_and_thresholds_unchanged(self):
        # 旧公式与常数原样保留
        self.assertEqual((f.BASE_DAYS, f.ARCHIVE_R, f.FORGET_R), (7.0, 0.35, 0.15))
        self.assertEqual(f.stability(), 7.0)
        self.assertEqual(f.stability(0), 7.0)
        self.assertEqual(f.stability(1), 24.5)
        self.assertEqual(f.stability(3), 59.5)
        self.assertEqual(f.stability(-2), 7.0)
        self.assertAlmostEqual(f.retention(0), 1.0)
        self.assertAlmostEqual(f.retention(0, 5), 1.0)
        self.assertAlmostEqual(f.retention(7), math.exp(-1.0))
        self.assertAlmostEqual(f.retention(30, 2), math.exp(-30 / 42.0))
        self.assertLess(f.retention(7), f.retention(1))
        # 旧归档/遗忘阈值：0.35 / 0.15 对应的天数边界不变（约 7.35 天 / 13.28 天）
        self.assertFalse(f.should_archive(7.3))
        self.assertTrue(f.should_archive(7.4))
        self.assertFalse(f.should_forget(13.2))
        self.assertTrue(f.should_forget(13.3))
        self.assertTrue(f.should_forget(60))
        self.assertFalse(f.should_forget(1))
        # reviews 仍然推迟两个阈值
        self.assertFalse(f.should_archive(30, 5))
        self.assertTrue(f.should_archive(30, 0))
        self.assertFalse(f.should_forget(40, 1))
        self.assertTrue(f.should_forget(50, 1))

    def test_half_life_is_exact_reencoding_of_legacy_curve(self):
        for reviews in (0, 1, 2, 5, 10, 100):
            # 默认参数下 H = S * ln2，R = 2^(-t/H) = exp(-t/S)：换写法，不是新证据
            self.assertAlmostEqual(f.half_life(reviews), f.stability(reviews) * math.log(2), places=12)
            self.assertAlmostEqual(f.retrieval_strength(f.half_life(reviews), reviews), 0.5, places=12)
        self.assertAlmostEqual(f.half_life(0), 7.0 * math.log(2), places=12)
        self.assertAlmostEqual(f.half_life(-3), f.half_life(0), places=12)
        self.assertAlmostEqual(f.half_life(0, practice=-2, spacing_days=-5), f.half_life(0), places=12)

    def test_more_reviews_means_longer_half_life_and_slower_forgetting(self):
        hls = [f.half_life(n) for n in range(11)]
        self.assertTrue(all(b > a for a, b in zip(hls, hls[1:])))
        self.assertGreater(f.half_life(20), f.half_life(3))
        self.assertGreater(f.retention(30, 3), f.retention(30, 0))
        self.assertGreater(f.retrieval_strength(30, 10), f.retrieval_strength(30, 3))
        # 复习多了，同一时刻还没到归档线
        self.assertFalse(f.should_archive(30, 5))
        self.assertTrue(f.should_archive(30, 0))

    def test_half_life_boundaries_and_massive_reviews(self):
        self.assertGreater(f.half_life(0), 0.0)
        # 0 天 / 无复习：仍有正的基线半衰期；大量复习：线性增长、有限、不炸
        big = f.half_life(10000)
        self.assertTrue(math.isfinite(big))
        self.assertGreater(big, f.half_life(100))
        self.assertGreater(f.half_life(10 ** 6), big)
        self.assertGreater(f.retrieval_strength(365, 10000), 0.99)
        self.assertGreater(f.retrieval_strength(30, 10000), 0.999)
        # 无复习 + 已过很久：接近 0 但非负；旧阈值判归档/遗忘
        self.assertGreater(f.retrieval_strength(365, 0), 0.0)
        self.assertLess(f.retrieval_strength(365, 0), 1e-6)
        self.assertTrue(f.should_archive(365, 0))
        self.assertTrue(f.should_forget(365, 0))

    def test_retrieval_strength_matches_legacy_retention(self):
        for days in (0, 0.25, 1, 3.5, 7, 14, 30, 100, 365):
            for reviews in (0, 1, 3, 10):
                self.assertAlmostEqual(f.retrieval_strength(days, reviews),
                                       f.retention(days, reviews), places=12)
                self.assertAlmostEqual(f.retrieval_strength(days, reviews),
                                       2.0 ** (-days / f.half_life(reviews)), places=12)
        # 当前可提取性：0 天为 1；时间越久越低；负天数按 0
        self.assertEqual(f.retrieval_strength(0, 0), 1.0)
        self.assertEqual(f.retrieval_strength(-5, 0), 1.0)
        self.assertAlmostEqual(f.retrieval_strength(0, 3, practice=2, spacing_days=14), 1.0, places=12)
        self.assertGreater(f.retrieval_strength(1, 0), f.retrieval_strength(7, 0))
        self.assertGreater(f.retrieval_strength(7, 0), f.retrieval_strength(30, 0))
        self.assertGreater(f.retrieval_strength(7, 5), 0.9)

    def test_retrieval_practice_testing_effect(self):
        for n in (0, 1, 2, 5, 10):
            # 提取练习后比练习前更稳，也比"再多被提一次"更稳（测试效应方向）
            self.assertGreater(f.retrieval_practice(n), f.half_life(n))
            self.assertGreater(f.retrieval_practice(n), f.half_life(n + 1))
            self.assertAlmostEqual(f.retrieval_practice(n),
                                   f.half_life(n + 1, practice=1), places=12)
            self.assertAlmostEqual(f.retrieval_practice(n), f.half_life(n + 1.5), places=12)
        self.assertAlmostEqual(f.retrieval_practice(0), f.half_life(1.5), places=12)
        self.assertGreater(f.retrieval_practice(5), f.retrieval_practice(2))
        # 之前已有主动提取练习时，累计计入；练习后的可提取性 = 2^(-t/新半衰期)
        self.assertAlmostEqual(f.retrieval_practice(2, practice=1),
                               f.half_life(3, practice=2), places=12)
        self.assertGreater(f.retrieval_practice(2, practice=1), f.retrieval_practice(2))
        self.assertGreater(f.retrieval_strength(30, 3, practice=1), f.retrieval_strength(30, 2))
        self.assertAlmostEqual(f.retrieval_strength(30, 3, practice=1),
                               2.0 ** (-30.0 / f.retrieval_practice(2)), places=12)
        # 间隔开的一次提取练习更稳；边界：负 reviews 按 0，大量练习不炸
        self.assertGreater(f.retrieval_practice(2, spacing_days=14), f.retrieval_practice(2))
        self.assertGreater(f.retrieval_practice(0, spacing_days=7), f.retrieval_practice(0))
        self.assertAlmostEqual(f.retrieval_practice(-5), f.retrieval_practice(0), places=12)
        self.assertTrue(math.isfinite(f.retrieval_practice(1000)))
        self.assertGreater(f.retrieval_practice(1000), f.half_life(1000))

    def test_spacing_effect_and_practice_weight(self):
        base = f.half_life(2)
        # Pavlik & Anderson (2005) 间隔效应方向：间隔越长，后续遗忘越慢；这里按工程近似封顶
        self.assertAlmostEqual(f.half_life(2, spacing_days=1), base * (1.0 + 0.25 / 7.0), places=12)
        self.assertAlmostEqual(f.half_life(2, spacing_days=7), base * 1.25, places=12)
        self.assertAlmostEqual(f.half_life(2, spacing_days=14), base * 1.5, places=12)
        self.assertAlmostEqual(f.half_life(2, spacing_days=30), base * 1.5, places=12)
        self.assertGreater(f.half_life(2, spacing_days=14), f.half_life(2, spacing_days=7))
        self.assertGreater(f.half_life(2, spacing_days=7), f.half_life(2, spacing_days=1))
        self.assertGreater(f.retrieval_strength(30, 2, spacing_days=14),
                           f.retrieval_strength(30, 2))
        # 没有复习/提取就没有"间隔"可言；负值/NaN 忽略；inf 按封顶
        self.assertEqual(f.half_life(0, spacing_days=14), f.half_life(0))
        self.assertEqual(f.half_life(2, spacing_days=-7), f.half_life(2))
        self.assertEqual(f.half_life(2, spacing_days=float("nan")), f.half_life(2))
        self.assertAlmostEqual(f.half_life(2, spacing_days=float("inf")), base * 1.5, places=12)
        # practice 在 reviews 已计的 1 次之外，额外按 0.5 次复习计
        self.assertAlmostEqual(f.half_life(2, practice=2), f.half_life(3.0), places=12)
        self.assertGreater(f.half_life(2, practice=1), f.half_life(2))
        self.assertGreater(f.half_life(2, practice=2), f.half_life(2, practice=1))
        self.assertEqual(f.half_life(2, practice=-1), f.half_life(2))
        self.assertGreater(f.retrieval_strength(30, 2, practice=1), f.retrieval_strength(30, 2))

    def test_should_review_and_priority(self):
        # 未到期：0 天、刚过 1 天、复习足够多
        self.assertFalse(f.should_review(0, 0))
        self.assertEqual(f.review_priority(0, 0), 0.0)
        self.assertFalse(f.should_review(1, 0))
        self.assertEqual(f.review_priority(1, 0), 0.0)
        self.assertFalse(f.should_review(7, 5))
        self.assertEqual(f.review_priority(7, 5), 0.0)
        # 到期：越老越急；复习/练习/间隔越多越不急
        self.assertTrue(f.should_review(2, 0))
        self.assertTrue(f.should_review(7, 0))
        self.assertGreater(f.review_priority(2, 0), 0.0)
        self.assertGreater(f.review_priority(30, 0), f.review_priority(7, 0))
        self.assertGreater(f.review_priority(30, 0), f.review_priority(30, 3))
        self.assertGreater(f.review_priority(30, 2), f.review_priority(30, 2, practice=1))
        self.assertGreater(f.review_priority(30, 2), f.review_priority(30, 2, spacing_days=14))
        self.assertAlmostEqual(f.review_priority(10, 0),
                               (0.8 - f.retrieval_strength(10, 0)) / 0.8, places=12)
        # 同一 age 下，复习多 → 优先级不升；30 天时 8 次复习已不到期
        prios = [f.review_priority(30, n) for n in range(11)]
        self.assertTrue(all(b <= a for a, b in zip(prios, prios[1:])))
        self.assertGreater(prios[0], prios[5])
        self.assertGreater(prios[5], 0.0)
        self.assertEqual(prios[8], 0.0)
        # 同一 reviews 下，age 越大优先级越高
        due = [f.review_priority(d, 0) for d in (2, 3, 5, 7, 10, 13, 20, 30, 60)]
        self.assertTrue(all(b > a for a, b in zip(due, due[1:])))
        # 默认 importance=1 时在 [0, 1]；importance 线性放大/清零
        for days in (0, 1, 2, 7, 30, 100, 1000, 10 ** 6):
            for reviews in (0, 1, 5, 100, 10 ** 6):
                p = f.review_priority(days, reviews)
                self.assertGreaterEqual(p, 0.0)
                self.assertLessEqual(p, 1.0)
                self.assertEqual(p > 0.0, f.should_review(days, reviews))
        p30 = f.review_priority(30, 0)
        self.assertAlmostEqual(f.review_priority(30, 0, importance=2.0), 2.0 * p30, places=12)
        self.assertEqual(f.review_priority(30, 0, importance=0), 0.0)
        self.assertEqual(f.review_priority(30, 0, importance=-1), 0.0)
        # 大量复习 + 不算老：不到期；大量天数：到期、不溢出
        self.assertEqual(f.review_priority(365, 1000), 0.0)
        self.assertFalse(f.should_review(365, 1000))
        self.assertTrue(f.should_review(10 ** 6, 0))
        self.assertGreaterEqual(f.review_priority(10 ** 6, 0), 0.999)

    def test_review_target_boundary_and_validation(self):
        # target 默认 0.8；1 天时 R≈0.867 不到期，0.9 目标下到期
        self.assertGreater(f.review_priority(1, 0, target=0.9), 0.0)
        self.assertTrue(f.should_review(1, 0, target=0.9))
        self.assertFalse(f.should_review(1, 0))
        self.assertEqual(f.review_priority(0, 0, target=1.0), 0.0)
        self.assertFalse(f.should_review(0, 0, target=1.0))
        # R 恰好等于 target 时不算到期
        r7 = f.retrieval_strength(7, 0)
        self.assertEqual(f.review_priority(7, 0, target=r7), 0.0)
        self.assertFalse(f.should_review(7, 0, target=r7))
        # 越界 target 明确报错
        for bad in (0, 0.0, -0.5, 1.5, float("nan")):
            with self.assertRaises(ValueError):
                f.review_priority(1, 0, target=bad)
            with self.assertRaises(ValueError):
                f.should_review(1, 0, target=bad)

    def test_due_review_sorting(self):
        events = [
            {"id": "old", "days": 30, "reviews": 0},                # 最急
            {"id": "mid", "days": 10, "reviews": 0},
            {"id": "practiced", "days": 30, "reviews": 2, "practice": 1},
            {"id": "reviewed", "days": 30, "reviews": 5},
            {"id": "fresh", "days": 0.2, "reviews": 0},             # 未到期
        ]
        ranked = sorted(
            events,
            key=lambda e: f.review_priority(e["days"], e["reviews"], practice=e.get("practice", 0)),
            reverse=True,
        )
        self.assertEqual([e["id"] for e in ranked], ["old", "mid", "practiced", "reviewed", "fresh"])
        for e in ranked[:-1]:
            self.assertTrue(f.should_review(e["days"], e["reviews"], practice=e.get("practice", 0)))
        self.assertFalse(f.should_review(ranked[-1]["days"], ranked[-1]["reviews"]))

    def test_default_retrieval_strength_keeps_legacy_thresholds(self):
        # 新函数默认参数不改变旧阈值语义：归档/遗忘仍等价于 R 与 ARCHIVE_R/FORGET_R 比较
        for days, reviews in ((0, 0), (7, 0), (8, 0), (13, 0), (14, 0), (30, 0), (30, 5),
                              (60, 5), (365, 0), (365, 1000)):
            r = f.retrieval_strength(days, reviews)
            self.assertEqual(f.should_archive(days, reviews), r < f.ARCHIVE_R)
            self.assertEqual(f.should_forget(days, reviews), r < f.FORGET_R)
            self.assertAlmostEqual(r, f.retention(days, reviews), places=12)


if __name__ == "__main__":
    unittest.main()
