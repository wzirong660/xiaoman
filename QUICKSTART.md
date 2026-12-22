# 想体验小满？先看这里

> 这是一个人维护的长期陪伴 AI 开源项目（QQ 单用户）。**没有在线试用站，也没有一键安装包**；现在是“下载源码 → 本机跑起来 → 用你自己的模型 key 聊”。
> 开源仓库：<https://github.com/wzirong660/xiaoman>　｜　下载页：<https://github.com/wzirong660/xiaoman/releases>

## 一、下载

- 直接下载：打开 [Releases](https://github.com/wzirong660/xiaoman/releases)，下载 `Source code (zip)` 或 `xiaoman-v0.1.0-source.zip`；
- 或者：`git clone https://github.com/wzirong660/xiaoman.git`（GitHub 网页也可 `Code → Download ZIP`）；
- 包里是**代码/文档/测试/配置/参考**；真实聊天、记忆库（`lore.db`）、模型权重、日志、密钥**不包含**。

## 二、最快体验：本地网页聊（不接 QQ）

适合：只想看看她说话/记忆/状态是什么样，不想折腾 QQ 机器人。macOS / Linux / Windows 都能跑（核心只用 Python 标准库）。

```bash
# 1. 环境：Python 3.12（3.10+ 应可）；进入解压后的目录
cd xiaoman          # 或 xiaoman-v0.1.0
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt

# 2. 填自己的模型 key（不要用别人的；费用算你的）
export DEEPSEEK_API_KEY=sk-你的key
export XIAOMAN_LLM=deepseek-flash      # 想用别的 OpenAI 兼容接口：XIAOMAN_LLM=openai + XIAOMAN_OPENAI_BASE/MODEL/KEY

# 3. 启动本地聊天页（会自动建本地 lore.db；不会接 QQ、不会发消息给别人）
python beta_chat.py
# 打开终端里打印的 http://127.0.0.1:8800 ...（页面里自带随机 token）
```

- 第一次聊会新建本地会话；想重来：`python beta_chat.py --reset`；
- 它走的是 **V3 主轨**（状态/日计划/记忆/守卫/统一输出链），不是 V4 盲盒；
- 你在这页聊的所有内容只写你本机 `lore.db`；不会上云、不会进本仓库；
- 没有 key 会提示模型失败；`deepseek-pro` 是生产常用档，公开 API 不一定有，本地先用 `deepseek-flash`（或自己的 OpenAI 兼容端点）。

## 三、完整 QQ 版（进阶，暂未一键化）

想让她真住在 QQ 里，需要自备：

1. 一个 **QQ 小号** + [NapCat](https://github.com/NapNeko/NapCatQQ)（OneBot v11，反向 WS）；
2. 本项目的 API + adapter（`interfaces/http_api.py`、`interfaces/qq_adapter.py`）+ 自己的模型 key；
3. 环境变量：`XIAOMAN_API_TOKEN`、`ONEBOT_TOKEN`、`QQ_OWNER`（owner QQ）、`XIAOMAN_DB`、`DEEPSEEK_API_KEY` 等；完整启动/桌面看板见 `docs/03-运行手册.md`（那份是作者本机生产配置，路径/launchd 需要按你的机器改）；
4. 建议：**不要用主 QQ**，先小号；不接别人的私聊；公开仓库不含任何真实数据。

## 四、现在能看到什么 / 看不到什么

- 能看：V3 主轨的对话、状态/关系阶段、记忆、时间/餐/上课/反问/重复等守卫、统一输出链、夜间整理脚本、测试（928 项）、审查/回放工具；
- **看不到**：V4 候选权重（2.2d 大脑 + speaker v1 未开源/未随仓库分发；仓库里只有代码/评测脚本/候选配置，V4 canary 暂停中）；真实聊天记忆库；作者的 QQ 生产环境；
- 没有在线 Demo、没有 App 安装包、没有一键 Docker；现在只有源码 + 本地网页/CLI；
- 这是陪伴型 AI，不是心理治疗/医疗建议；如果你或身边的人处在情绪危机，请优先联系现实中的朋友、家人或专业机构；请勿用它替代现实关系；
- 评分/好坏评价默认关闭；不自动发 QQ；不拿 V4 原始输出自训；真实数据默认只在本机。

## 五、想反馈/一起改

- 问题/建议：GitHub [Issues](https://github.com/wzirong660/xiaoman/issues)；
- 本地自检：`python -m unittest discover -s tests -q`（928 项）或 `./scripts/check.sh --full`（macOS 生产收口；Linux/Windows 可只跑测试）；
- 隐私/红线：别把真实聊天/密钥/记忆库提交到公开仓库；提交前 `python scripts/check_pii.py`。

## 六、作者的话

小满不是“接个大模型回话”的聊天玩具；这个仓库是它跑起来的一整套：轨道、记忆、生活、主动、守卫、盲盒、回滚、评估。一个人维护、非科班，还在修 bug；开源版先让你能看见、能跑、能聊，V4 和真实数据不在这份里。觉得哪里出戏，欢迎开 Issue 说一句“这句不像”。
