# 余小满 · 长期陪伴 AI（QQ 单用户）

> 当前代码/路线入口：[docs/180-减债与演进路线-2026-12-21.md](docs/180-减债与演进路线-2026-12-21.md)（living）；文档索引 [docs/README.md](docs/README.md)。
> **GitHub 开源仓库**：<https://github.com/wzirong660/xiaoman>（代码/文档/测试/配置；真实聊天、记忆、模型权重、日志不在此仓库）。私人主编仓库私有、不公开；连接修复见 [docs/184](docs/184-GitHub仓库与连接修复-2026-12-22.md)。
> 本仓库是清理后的开源版（约 16M）；旧文档/脚本/失败训练产物已删，**旧历史不推到公开仓库**（本地 `local-history` 分支保留）。

小满 = 住在 QQ 里的长期陪伴者（21 岁宜昌女生，只服务一个 owner）；不是助手/客服/心理咨询。优先级：**轨道（收发+记忆）稳定 > 人味 > 功能**；记忆在代码、习惯/判断在大脑权重、嘴在表达；硬事实/安全/人工闸不放松。

## 现在是什么

- **V3 主轨（生产 4.0.0）**：`interfaces/` → `application/turn_service.py`（状态/日计划/prompt/守卫/记忆）→ DeepSeek → 输出；稳定、fallback、主训练数据。
- **V4 盲盒（2.2g 候选）**：`brain/` 2.2d 大脑（只出决定）+ speaker v1（DeepSeek 嘴）→ 10%/≤2 条/天、未标记、违规/失败回 V3；真实 canary 仅 1 条（12-21 16:30 坏的那条留档）；修复期 canary 暂停，待安全/投递/回滚检查后按协议重开。
- **共享层**：`application/reality.py` + `invariants.py` + `output_chain.py`；V3/V4/任务共用后置一致性；9 条事故回放 + `brain/audit_outbound.py`（04:40）。
- **闭环/RSI**：`application/loop.py` L0 对账 + L1 shadow（只记录，applied=false）；canary 报告/RSI 状态/夜间记忆；2.2h 门槛 canary≥20 或反馈≥10（当前 1/0，未启动）。
- **运维**：API 8787 / adapter 6199 / NapCat 3001 / canary worker 8890 / Web 8899 / dashboards 8797–8799；launchd 定时；`scripts/qq_guard.py` 含 QQ WS 链路自愈（adapter→NapCat）。

## 目录

`interfaces/ application/ domain/ infrastructure/` V3；`brain/` V4（大脑/嘴/canary/loop/life/corpus/eval）；`scripts/` 运维/检查/语料管线；`tests/` 922 项；`docs/` 39 篇 canonical；本仓库 `data/` 约 132K（配置/单用户事件台账/参考；真实聊天/记忆/语料正文/权重不进 git；私有主编版 data 约 88M）；`ops/` launchd/看门狗；`logs/` 运行日志（gitignore）。

## 常用

```bash
python -m unittest discover -s tests -q      # 922 tests
./scripts/check.sh --full                     # 收口（架构/防偏移/PII/测试等）
python brain/canary_report.py; python brain/loop_report.py; python brain/rsi_status.py
python brain/audit_outbound.py
```

红线：不自动发 QQ；不拿 V4 原始输出自训；大脑不写 DB/硬事实/不改源码；生产可回滚、留痕、人工闸；真实数据只在本机。
