# v4.0 变更摘要（2026-12-19）

> 用户视角 5 条 + 技术视角 5 条；详细见 `docs/129-v4.0.0-发布说明.md`、`docs/05-决策记录.md`。

## 用户能感觉到的

1. **她会“先想再选”了**：生活判断改名生活思考，v0.2 新增 thinking / 犹豫 / 最想要 / 最怕 / 考虑了哪几个 / 选完会怎样 / 像不像她，不再只给一个结论和顺滑理由。
2. **真实聊天旁边有“影子”**：每条消息在回复之外异步想一遍，记录“若按思考会怎么回”；只记录，不改回复；App 思考页能对照“他发 / 实际回了 / 若按思考会怎么说”。
3. **夜里会自己整理**：04:20 自动 curation；聊天里点过的好/差评进候选（差评→reject，近期好评仍留出），只写不训。
4. **说话有边界，也会认错**：教唆自杀、攻击用户、极端脏话会拦；玩笑语境、普通脏话、她自己的崩溃表达放行；修了“9:44 已收拾、10:04 说刚睡醒”“下午问早饭”这类前后对不上。
5. **一个 App 装下全部**：`~/Applications/小满.app`，总览 / 聊天 / 思考 / 数据四个页；自动拉起 API、QQ adapter、Web、数据台、思考台；数据台“自检失败”超时误报修掉。

## 技术上

1. **生活思考 v0.2**：`scripts/thinking_sim.py`；A/B/O/S/W/π + 3 场景；输出 `thinking/pull/considered/expected/identity_check/value_conflict`；`data/thinking`、`logs/thinking`；旧 `judgment_sim` 兼容；18 次输出（v0.1 12 + v0.2 6）。
2. **⑤ 影子思考**：`application/chat_shadow.py`；`reply()` 末尾异步钩子；5 种回复方式 + draft；不锚定实际回复；`XIAOMAN_SHADOW=1`（默认关）；`logs/thinking/shadow-*.jsonl`；回放脚本 `scripts/shadow_backfill.py`；App/检测台展示。
3. **夜间 + 反馈**：`nightly.py` 接 `maybe_curate()`（`XIAOMAN_CURATION=1`，launchd 已配）；`curate_rsi.py` 读聊天好/差评（bad→reject、good→标签/置信、近期 holdout）；117 行（66/41/10）。
4. **护栏 + 巡检**：`safety.classify_outbound(his=)` 玩笑语境；`_awake_fix` / `_own_it_fix`；情绪 `need` 按实际放松来源；生产 13:25 重启修 bug。
5. **App + 工程**：`dashboard/app_server.py`（8797 统一控制台）+ Swift/WKWebView `小满.app`；iframe embed；数据台测试超时 30→180s；831（私有）/ 832（开源）测试；`check.sh --full` 通过。

> 边界：**不是“RSI 已闭合”**。4.0 是流程大更新；正式 SFT/DPO、盲评、上线/回滚、影子影响回复、周循环都还没跑；RSI 仍 L0.5。
