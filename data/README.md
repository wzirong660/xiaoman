# data/：分类与边界（2026-12-23 起）

> 完整分类、链路和监管见 [`docs/186-数据分类与链路监管-2026-12-23.md`](../docs/186-数据分类与链路监管-2026-12-23.md)。
> 一句话：**这里只放配置/夹具/参考；真实聊天、记忆库、模型、日志、密钥都不在这里（或已被 gitignore）。**

## 进 git 的（可公开，经 PII 扫描）

| 路径 | 内容 |
|---|---|
| `model.json`、`world.json`、`prices.json` | 模型/世界/价格配置 |
| `her-life.jsonl`、`life/`、`thinking/scenarios.jsonl` | 人设生活/思考夹具（非真实聊天） |
| `incidents/incidents.jsonl` | 事故回放夹具（人工整理；10 条） |
| `rsi/*.json`（pilot/approvals/boundary_scenarios） | RSI 配置/场景；**不含**真实池/反馈 |
| `daily/briefs.json` | 每日 QQ 简报文案 |
| `reference/`、`legacy-sandbox/golden-baseline.json`、`style-cards.curated.jsonl`、`drift/anchor.json`、`corpus-manifest.json` | 参考/基线/锚点 |

## 不进 git（真实数据/运行产物/模型）

| 路径 | 说明 |
|---|---|
| `../lore.db`、`../logs/`、`../traces/` | 真实消息/事件/任务、出站/成本/主动/日更/审计等运行数据 |
| `data/rsi/outbound-audit.md`、`data/canary/report-latest.*` | 运行审计产物（含真实摘录）；已 ignore，不留 git |
| `data/human-chat/`（37M）、`data/voice/`（5.9M）、`data/brain/`（42M）、`data/v4_corpus/`、`data/eval/`、`data/curation/`、`data/finetune/` | 真实/原始语料、训练/评测数据、模型产物 |
| `data/legacy-chat.jsonl`、`data/private/`、`data/examples/` | 旧真实聊天/私档/旧语气例子；永不入库/不外发 |
| `data/rsi/pool/`、`data/rsi/feedback.jsonl`、`data/rsi/status.*`、`data/rsi/boundary_eval.json` | 真实候选池/反馈/状态；已 ignore |

## 规则

- **测试只写临时目录**：`tests/_tmpdb.py` 的 `ISOLATED_ENV`（cost/rewrite/daily-chat/chat-bank/life/studio/nightly/outbox/sent_tasks + outbound/cases）；`tests/test_output_isolation.py` 防回归。
- **真实聊天/记忆/模型/密钥永不进公开仓库、审查包、Release**；确需外发先过 `scripts/check_pii.py` + 人工看。
- **清洗/删除**：先备份到 `~/dafeiyu/quarantine/`，再改；`python scripts/supervise.py` 应显示“生产日志无测试污染 / DB 无测试 session / 公开仓库无运行产物”。
- **旧数据参考**：旧 `legacy-chat/legacy-sandbox` 只做风格/回归参考，不迁移为记忆、不自动注入、不训练；见 `legacy-sandbox/README.md`。
- **旧数据迁移已移入废纸篓**；当前只保留这份分类与必要夹具。
