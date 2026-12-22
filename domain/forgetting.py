"""记忆遗忘曲线与到期复习：旧指数模型 + 有论文依据的半衰期/提取练习/间隔扩展。

## 旧模型（兼容保留，行为不改）

旧版：R(t, n) = exp(-t / S(n))，S(n) = 7 * (1 + 2.5n) 天，n = 被提起/复习的次数。
等价写法：H(n) = S(n) * ln 2，R(t, n) = 2 ** (-t / H(n))，H 就是半衰期（天）。
这正是 Settles & Meeder (2016) 的 HLR 形式 p = 2^(-Δ/h)（Δ 为距上次练习的天数），
但旧常数 7 和 2.5 是自设的，不是从数据拟合的；H(n) 只是把旧指数式换个写法，不是新证据。

这不是 SM-2：SM-2 用易度因子 EF 迭代算间隔（I(n) = I(n-1) * EF，EF 随答题质量在 1.3–2.5
之间变化），这里没有 EF、没有答题质量、没有间隔迭代。也不是 FSRS：没有 Difficulty、没有
幂律遗忘曲线、没有学习到的参数或调度优化。别把这里的常数冒充成 SM-2 / FSRS 参数。

旧阈值行为原样保留：R < ARCHIVE_R(0.35) 归档、R < FORGET_R(0.15) 遗忘。
- 归档：infrastructure/sqlite_memory.py 的 recent_events() 读取时按 should_archive() 过滤，
  不是写库删除；domain/prompt.py 检索注入事件时用 bump_event_refs() 递增 events.refs，
  所以 should_archive(age_days, reviews) 现在拿到的是真实 refs。XIAOMAN_FORGET=0 时不过滤。
- 遗忘：infrastructure/sqlite_memory.py 的 forget_events() 按 should_forget() 真删非静态事件，
  由 scripts/nightly.py 夜间调用；静态事件和"他的事实"不自动删。
- 注意语义：refs 是"事件被检索/提起的次数"，不等于受控实验里的"成功回忆"；旧模型把它当复习次数。
- 旧文档里"should_forget 无生产调用点"已过时，现在夜间清理会调用它。

## 论文依据（已核对题名/期刊/DOI；不编 DOI）

- Ebbinghaus (1885), Über das Gedächtnis: Untersuchungen zur experimentellen Psychologie.
  Leipzig: Duncker & Humblot（1913 年英译 Memory: A Contribution to Experimental Psychology）。
  1885 年原书没有 DOI，不要给它编 DOI。他测的是自己一个被试的无意义音节、用节省法（savings），
  那条曲线是对那批数据的经验拟合，对自传体/社会记忆什么都没说；这里只当历史起点与类比。
- Murre & Dros (2015), "Replication and Analysis of Ebbinghaus' Forgetting Curve",
  PLOS ONE 10(7): e0120644, DOI 10.1371/journal.pone.0120644。成功复现：1 名被试、约 70 小时、
  间隔 20 分钟到 31 天，结果与 Ebbinghaus 原数据相近；比较了幂函数、指数、对数等拟合，
  并指出曲线不完全平滑、24 小时附近可能有上跳。它支持"遗忘可用简洁数学曲线近似"，
  但样本仍是无意义音节，不是事件记忆。（任务简介称"预注册复现"，但 OSF 项目 6kfrp 的
  registration=false、论文也未标 preregistered，故这里只写"复现"，不写"预注册"。）
- Pavlik & Anderson (2005), "Practice and Forgetting Effects on Vocabulary Memory: An
  Activation-Based Model of the Spacing Effect", Cognitive Science 29(4):559–586,
  DOI 10.1207/s15516709cog0000_14。ACT-R 激活模型：每次练习留下强度增量，增量按时间幂律衰减；
  每次练习所留痕迹的衰减率取决于练习时的激活水平——紧挨着练习（激活高）留下的痕迹衰减更快，
  隔开练习（激活较低）留下的痕迹衰减更慢；间隔的相对收益随练习次数和保持间隔增大。
  本模块只借"间隔开的提取让后续遗忘变慢"这一方向，没有实现幂律/激活模型。
- Settles & Meeder (2016), "A Trainable Spaced Repetition Model for Language Learning",
  ACL 2016, pp. 1848–1858, DOI 10.18653/v1/P16-1174。Duolingo 的 Half-Life Regression：
  p = 2^(-Δ/h)，h 由词、学习者、练习历史等特征 log-linear 预测，用真实复习日志训练。
  本模块借用"半衰期 + 特征"的表示和 p = 2^(-Δ/h) 形式，但没有训练/拟合任何权重，
  7、2.5、0.5、0.25、0.8 都是工程常数。
- Roediger & Karpicke (2006), "Test-Enhanced Learning: Taking Memory Tests Improves
  Long-Term Retention", Psychological Science 17(3):249–255,
  DOI 10.1111/j.1467-9280.2006.01693.x。提取练习（测试）比重复阅读更利于长期保持：
  5 分钟后重读组更好（SSSS 83% vs STTT 71%），1 周后多次提取组更好（STTT 61% vs SSSS 40%）。
  本模块用 practice / retrieval_practice 表示"主动提取练习"的额外巩固；方向有依据，但
  "每次多算 0.5 次复习"是工程近似，不是该论文测出来的系数。
- FSRS 思路（工程参考，不是本模块的论文依据）：open-spaced-repetition 社区的开源间隔调度器；
  其仓库 CITATION.cff 列有 Ye, Su & Cao (2022), "A Stochastic Shortest Path Algorithm for
  Optimizing Spaced Repetition Scheduling", KDD 2022, pp. 4381–4390,
  DOI 10.1145/3534678.3539081。本模块只借"先算当前可提取性，再按到期缺口排序"的工程分层；
  没有实现 FSRS 的 DSR 参数、难度估计或调度算法，也不是 FSRS 的简化版。

## 论文结论 vs 本模块的工程近似（先说清）

论文给的是方向与形式：
- 遗忘随间隔下降，指数/幂律/对数都能作经验近似（Ebbinghaus；Murre & Dros 2015）；
- 间隔开的练习让后续遗忘变慢，且真实机制是幂律/激活依赖的（Pavlik & Anderson 2005）；
- 用半衰期与特征表示记忆、p = 2^(-Δ/h)（Settles & Meeder 2016）；
- 主动提取比重读更利于长期保持（Roediger & Karpicke 2006）。

本模块的工程近似（都不是论文拟合值，有真实复习日志后应重标定）：
- 旧基线 S = 7(1 + 2.5n) 保留；半衰期 H = S * ln2 只是同一曲线的改写；
- 每次主动提取 practice 在已计入 reviews 的 1 次之外，额外按 0.5 次复习计（PRACTICE_EXTRA_REVIEWS）；
- 最近一次提取的间隔每满 7 天，半衰期 +25%，封顶 +50%（SPACING_*，即 14 天起封顶）；
- 到期目标 R < 0.8（REVIEW_TARGET_R）；优先级 = 低于目标的缺口比例 × importance；
- 没有用真实复习日志训练/校准，也没有做 HLR 的 log-loss 拟合或 FSRS 的参数学习。

## 新增函数（旧函数 stability/retention/should_archive/should_forget 行为不变）

- half_life(reviews, *, practice=0, spacing_days=0.0) -> 半衰期（天）
- retrieval_strength(days, reviews, *, practice=0, spacing_days=0.0) -> 当前可提取性 R（0–1）
- retrieval_practice(reviews, *, practice=0, spacing_days=0.0) -> 一次成功提取练习后的新半衰期
- should_review(days, reviews, *, practice=0, spacing_days=0.0, target=0.8) -> 是否到期
- review_priority(days, reviews, *, practice=0, spacing_days=0.0, importance=1.0, target=0.8)
  -> 到期排序分（0 = 未到期；默认范围 [0, 1]）

为什么 half_life 不把当前滞后天数 days 当输入：半衰期是记忆的性质，必须与当前间隔无关；
若 H 随当前 days 增长，R = 2^(-days / H(days)) 会破坏"时间越久 R 越低"的单调性。
当前 days 只进入 retrieval_strength / should_review / review_priority；spacing_days 是"过去"的
间隔特征（最近一次成功提取距上一次提取/首次编码的天数），不要拿当前 days 重复充当它。
"""
from __future__ import annotations
import math

BASE_DAYS = 7.0
ARCHIVE_R = 0.35
FORGET_R = 0.15

LN2 = math.log(2.0)

# 以下都是工程近似常数（不是论文拟合值）；见模块 docstring 的"工程近似"一节。
PRACTICE_EXTRA_REVIEWS = 0.5  # 一次主动提取练习，除正常 1 次复习外，额外按 0.5 次复习计
SPACING_STEP_DAYS = 7.0       # 每满 7 天间隔……
SPACING_STEP_GAIN = 0.25      # ……半衰期 +25%
SPACING_MAX_GAIN = 0.5        # 封顶 +50%（间隔 >= 14 天）
REVIEW_TARGET_R = 0.8         # 到期复习目标保留率；0.8 是自设阈值，不是论文常数


def stability(reviews: int = 0) -> float:
    """旧稳定度 S（天）：7 * (1 + 2.5n)；保留旧公式以兼容，未被论文拟合。"""
    return BASE_DAYS * (1.0 + 2.5 * max(0, reviews))


def retention(days: float, reviews: int = 0) -> float:
    """旧保留度 R = exp(-t/S)；行为与阈值不变。与 retrieval_strength() 默认参数下等价。"""
    t = max(0.0, float(days))
    return math.exp(-t / stability(reviews))


def should_archive(days: float, reviews: int = 0) -> bool:
    """旧归档判断：R < ARCHIVE_R(0.35)。行为不变；新逻辑不要改这个阈值。"""
    return retention(days, reviews) < ARCHIVE_R


def should_forget(days: float, reviews: int = 0) -> bool:
    """旧遗忘判断：R < FORGET_R(0.15)。行为不变；夜间 forget_events() 按它删非静态事件。"""
    return retention(days, reviews) < FORGET_R


# ---- 半衰期 / 提取练习 / 间隔 / 到期排序（新增；旧函数行为不变） ----

def _stability_at(reviews: float) -> float:
    """旧公式的连续版，供有效复习次数（可带 0.5 权重）使用；stability() 保持原样。"""
    return BASE_DAYS * (1.0 + 2.5 * max(0.0, float(reviews)))


def _spacing_factor(spacing_days: float, effective_reviews: float) -> float:
    """间隔增益：每满 7 天 +25%，封顶 +50%；没有复习/提取时不计（无间隔可言）。"""
    if effective_reviews <= 0.0:
        return 1.0
    d = float(spacing_days)
    if not d > 0.0:  # 含负数与 NaN
        return 1.0
    gain = min(SPACING_MAX_GAIN, SPACING_STEP_GAIN * (d / SPACING_STEP_DAYS))
    return 1.0 + gain


def _target_or_raise(target: float) -> float:
    t = float(target)
    if not (0.0 < t <= 1.0):
        raise ValueError("target 必须在 (0, 1] 内")
    return t


def half_life(reviews: int = 0, *, practice: int = 0, spacing_days: float = 0.0) -> float:
    """估计半衰期 H（天）：R(t) = 2 ** (-t / H)。

    默认（practice=0, spacing_days=0）时 H = stability(reviews) * ln2，与旧指数曲线
    exp(-t/S) 数学等价；这只是同一曲线的半衰期写法，不是新证据，旧稳定性常数未变。

    参数（都是已有/可补记的特征，类似 HLR 的"用特征预测半衰期"，但权重未拟合）：
    - reviews：已成功提取/被提起的次数（events.refs）。
    - practice：其中属于"主动提取练习"的次数（默认 0 = 不知道/未区分）。每次在 reviews
      已计的 1 次之外，额外按 PRACTICE_EXTRA_REVIEWS(0.5) 次复习计。方向来自 Roediger &
      Karpicke (2006) 的测试效应；"多算 0.5 次"是工程近似。
    - spacing_days：最近一次成功提取距上一次提取（或首次编码）的间隔天数；隔开提取让后续
      遗忘变慢（Pavlik & Anderson 2005 的间隔效应），这里简化为每满 7 天 +25%、封顶 +50%。
      只有 reviews + practice > 0 时才生效；负值/NaN 忽略。
    - 当前已过天数不在这里：半衰期必须与当前滞后无关，当前 days 见 retrieval_strength()。

    边界：负 reviews/practice 按 0 处理；reviews=0 时 H = 7*ln2 ≈ 4.852 天；
    大量复习（如 10000 次）时 H 线性增长、仍为有限值；没有封顶（旧 stability 也没有）。
    这不是 HLR/FSRS/SM-2：没有从数据拟合的权重、难度或调度策略。
    """
    r = max(0.0, float(reviews))
    p = max(0.0, float(practice))
    effective = r + PRACTICE_EXTRA_REVIEWS * p
    h = _stability_at(effective) * LN2
    return h * _spacing_factor(spacing_days, effective)


def retrieval_strength(days: float, reviews: int = 0, *, practice: int = 0,
                       spacing_days: float = 0.0) -> float:
    """当前可提取性（retrievability）R ∈ [0, 1]：R = 2 ** (-Δ / H)。

    Δ = 距上次成功提取/编码的天数（负值按 0）；H = half_life(reviews, practice=..., spacing_days=...)。
    默认 practice=0、spacing_days=0 时与旧 retention(days, reviews) 等价（仅浮点误差），
    所以旧 should_archive/should_forget 的阈值含义不变；新函数不参与旧阈值判断。

    性质：Δ=0 时 R=1；Δ 越大 R 越低；复习/主动提取/间隔越多，H 越长、R 越高。
    与 HLR 的关系：采用 Settles & Meeder (2016) 的 p = 2^(-Δ/h) 形式，但 H 未经日志拟合。
    注意：spacing_days 是"过去"的间隔特征，不要把当前 Δ 再传进来（会重复计时）。
    """
    t = max(0.0, float(days))
    h = half_life(reviews, practice=practice, spacing_days=spacing_days)
    return 2.0 ** (-t / h)


def retrieval_practice(reviews: int = 0, *, practice: int = 0,
                       spacing_days: float = 0.0) -> float:
    """一次成功提取练习之后的新半衰期（天）；不是新的 reviews 计数。

    输入是练习之前的计数：reviews = 之前的成功提取次数；practice = 其中之前的主动提取
    练习次数（默认 0）；spacing_days = 这次练习距上次提取/首次编码的间隔（越久越 spaced）。
    等价于 half_life(reviews + 1, practice=practice + 1, spacing_days=spacing_days)：
    这次练习先按 1 次复习计，再按主动提取练习额外加 PRACTICE_EXTRA_REVIEWS(0.5) 次。
    因此默认情况下 retrieval_practice(n) > half_life(n + 1) > half_life(n)——"提取练习比
    普通再提一次更稳"，方向来自 Roediger & Karpicke (2006)；幅度是工程近似。

    本函数只做估计，不改任何计数/数据库：调用方要自己把 refs/practice 写回。
    现有 bump_event_refs() 是"事件被注入上下文就 +1"，不等于验证过的成功回忆，
    所以默认 practice=0；只有确实记录到主动提取（例如她主动想起/说出）才加 practice。
    """
    r = max(0.0, float(reviews))
    p = max(0.0, float(practice))
    return half_life(r + 1.0, practice=p + 1.0, spacing_days=spacing_days)


def should_review(days: float, reviews: int = 0, *, practice: int = 0,
                  spacing_days: float = 0.0, target: float = REVIEW_TARGET_R) -> bool:
    """是否到期复习：当前可提取性 R < target（默认 0.8）。

    target 是工程目标（REVIEW_TARGET_R），不是论文常数；0 < target <= 1，否则 ValueError。
    0 天时 R=1，必为 False；R 低于 target 才到期。target 默认高于 ARCHIVE_R(0.35)，
    所以会在被归档前先标记到期；但已经低于 FORGET_R 的事件是否还值得复习，由调用方决定
    （本函数仍按 R < target 返回 True；可先用 retrieval_strength 过滤）。
    这是"到期判断"，不是调度策略；参考 FSRS/HLR 的"按当前可提取性排序"的工程思路，
    没有实现 FSRS/SM-2。
    """
    tgt = _target_or_raise(target)
    return retrieval_strength(days, reviews, practice=practice, spacing_days=spacing_days) < tgt


def review_priority(days: float, reviews: int = 0, *, practice: int = 0,
                    spacing_days: float = 0.0, importance: float = 1.0,
                    target: float = REVIEW_TARGET_R) -> float:
    """到期复习排序分：0 = 未到期；越该先复习分越高；默认范围 [0, importance]。

    定义：R = retrieval_strength(...)；若 R >= target 返回 0；否则
    priority = importance * (target - R) / target。
    于是：越老（R 越低）分越高；复习/提取练习/间隔越多（H 越长）分越低；
    importance 可传事件的 impact/confidence 等显著度（工程权重，未拟合；负值按 0，0 则返回 0）。
    排序：按 priority 降序即可；分数相同时调用方可按天数等自行破平。
    0 天/未复习/大量复习等边界都稳定（0 天必为 0；大量复习+年龄不大时也可能为 0）。
    target 默认 0.8 是自设复习目标（不是论文常数），可传 (0, 1] 内其他值；越界 ValueError。
    这只是"到期缺口"排序，不是最优间隔/调度算法；借鉴 FSRS 的到期排序分层，不实现 FSRS/SM-2。
    """
    tgt = _target_or_raise(target)
    w = max(0.0, float(importance))
    if w == 0.0:
        return 0.0
    r = retrieval_strength(days, reviews, practice=practice, spacing_days=spacing_days)
    if r >= tgt:
        return 0.0
    return w * (tgt - r) / tgt
