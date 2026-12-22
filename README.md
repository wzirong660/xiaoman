# 余小满 · 长期陪伴 AI（QQ 单用户）

> 当前代码/路线入口：[docs/180-减债与演进路线-2026-12-21.md](docs/180-减债与演进路线-2026-12-21.md)（living）；文档索引 [docs/README.md](docs/README.md)。
> 2026-12-21 深夜做过清理：旧文档/脚本/失败训练产物已删；仓库约 105M；备份在 `~/Desktop/小满/清理备份-2026-12-21.tar.gz`。

小满 = 住在 QQ 里的长期陪伴者（21 岁宜昌女生，只服务一个 owner）；不是助手/客服/心理咨询。优先级：**轨道（收发+记忆）稳定 > 人味 > 功能**；记忆在代码、习惯/判断在大脑权重、嘴在表达；硬事实/安全/人工闸不放松。

## 想体验 / 下载

- **下载**：[GitHub Releases](https://github.com/wzirong660/xiaoman/releases)（`Source code (zip)` / `xiaoman-v0.1.1-source.zip`）；或 `git clone https://github.com/wzirong660/xiaoman.git`；
- **最快体验（不接 QQ）**：`pip install -r requirements.txt` → `export DEEPSEEK_API_KEY=... XIAOMAN_LLM=deepseek-flash` → `python beta_chat.py` → 打开 `http://127.0.0.1:8800`；详见 [QUICKSTART.md](QUICKSTART.md)；
- **完整 QQ 版**：需要自备 QQ 小号 + NapCat + 自己的模型 key；参考 [QUICKSTART.md](QUICKSTART.md) 和 `docs/03-运行手册.md`（生产配置需按你的机器改）；
- **没有在线试用站、没有一键安装包、V4 权重/真实数据不随仓库分发**；本地体验走 V3 主轨，用你自己的 API key，聊天只写本机 `lore.db`。

## 现在是什么

- **V3 主轨（生产 4.0.0）**：`interfaces/` → `application/turn_service.py`（状态/日计划/prompt/守卫/记忆）→ DeepSeek → 输出；稳定、fallback、主训练数据。
- **V4 盲盒（2.2g 候选）**：`brain/` 2.2d 大脑（只出决定）+ speaker v1（DeepSeek 嘴）→ 10%/≤2 条/天、未标记、违规/失败回 V3；真实 canary 仅 1 条（12-21 16:30 坏的那条留档，修复待复测）。
- **共享层**：`application/reality.py` + `invariants.py` + `output_chain.py`；V3/V4/任务共用后置一致性；9 条事故回放 + `brain/audit_outbound.py`（04:40）。
- **闭环/RSI**：`application/loop.py` L0 对账 + L1 shadow（只记录，applied=false）；canary 报告/RSI 状态/夜间记忆；2.2h 门槛 canary≥20 或反馈≥10（当前 1/0，未启动）。
- **运维**：API 8787 / adapter 6199 / NapCat 3001 / canary worker 8890 / Web 8899 / dashboards 8797–8799；launchd 定时；`scripts/qq_guard.py` 含 QQ WS 链路自愈（adapter→NapCat）。

## 目录

`interfaces/ application/ domain/ infrastructure/` V3；`brain/` V4（大脑/嘴/canary/loop/life/corpus/eval）；`scripts/` 运维/检查/语料管线；`tests/` 932 项；`docs/` 42 篇 canonical；`data/` 88M（2.2d 模型、事件台账、当前配置/语料统计；真实聊天/记忆/语料正文/权重不进 git）；`ops/` launchd/看门狗；`logs/` 运行日志（gitignore）。

## 常用

```bash
python -m unittest discover -s tests -q      # 932 tests
./scripts/check.sh --full                     # 收口（架构/防偏移/PII/测试等）
python brain/canary_report.py; python brain/loop_report.py; python brain/rsi_status.py
python brain/audit_outbound.py
```

红线：不自动发 QQ；不拿 V4 原始输出自训；大脑不写 DB/硬事实/不改源码；生产可回滚、留痕、人工闸；真实数据只在本机。
