# 小满 v2 · 架构设计（v0.2）

## 1. 目标

把“人设、关系、记忆、生成、接口、数据库”分开，避免再出现：

- 规则堆在一个提示词里
- 前端直接读数据库
- 每个脚本自己连 SQLite
- 改一个地方，别处口径漂移

**原则：领域规则不碰 IO；接口不碰数据库；数据库只通过访问层进。**

---

## 2. 分层

```
┌──────────────────────────────────────────────┐
│ 接口层 interfaces                            │
│ CLI / HTTP API（未来前端）/ QQ adapter        │
└──────────────────┬───────────────────────────┘
                   │ 只传文本、历史、档位（通道只调 HTTP API）
┌──────────────────▼───────────────────────────┐
│ 应用层 application                           │
│ turn_service：一次对话的编排                  │
└──────────────────┬───────────────────────────┘
                   │ 调领域规则，不直接拼 SQL
┌──────────────────▼───────────────────────────┐
│ 领域层 domain                                │
│ 人设 / 关系 / 记忆 / 路由 / 输出 / 审稿       │
└──────────────────┬───────────────────────────┘
                   │ 通过仓储
┌──────────────────▼───────────────────────────┐
│ 基础设施 infrastructure                      │
│ db.py / sqlite_memory.py / llm.py / vision.py │
│ netguard.py / tools/ / traces                 │
└──────────────────────────────────────────────┘
```

### 领域边界

| 领域 | 负责 | 不负责 |
|---|---|---|
| 人设 persona | 静态人设、关系分寸规则、说话边界 | 当前关系、数据库 |
| 关系 relationship | stage、熟悉/信任、披露/回应/修复/投入/边界 | 写提示词、调模型 |
| 记忆 memory | 事实、时间线、事件、他的事实（跨会话一份，归 owner） | 决定怎么说 |
| 对话 dialogue | 路由、提示词组装 | 直接读写数据库 |
| 表达 voice | 形状、去动作、guard、审稿 | 改关系阶段 |
| 模型 model | provider 调用、瞬时错误重试、同族降级 | 人设/记忆 |
| 出网 netguard | 判内网、不跟随重定向、限体积 | 业务判断 |

---

## 3. 编排流程

工具结果先注入 `[工具结果]`，模型只按工具说；查不到不猜。整轮工具硬预算 8 秒，超时工具返回失败；附近搜索按查询地点三公里过滤；出站查询先 `_q()` 洗（只留中英文数字、限 20 字），第三方返回先 `clean()` 洗（去括号类符号、压空白、限 200 字）才进提示词。所有出网（搜索、读页、取图）先过 `netguard`。

`turn_service.reply()` 是唯一入口：

```
输入：他这句话 + 最近历史 + 模型 + 档位 + session_id (+ 图片)
  ↓
0 图片：netguard 取图 → 压尺寸 → vision.analyze() 一次结构化调用
        → {description, subject, sticker, text} 只作为"资料"注入，前面加边界句
1 读 state（关系/场景/证据，按 session）
2 路由：daily / emotional / planning
3 检索：事实/时间线/事件/他的事实（他的事实按 owner，跨会话一份）
4 组装：静态人设 + 关系 + 场景 + 本轮方式 + 示例 + 工具结果 + 识图资料 + 送达提醒 + 状态
5 调模型：DeepSeek V4 Pro / 豆包 2.1 Pro；瞬时错误重试，再同族降级；全挂记 model_error 出兜底短句
6 加工：emotional/planning 先 polish；stage≥3 再 soft_rewrite（direct 模式跳过 6–8）
7 审稿：10 类问题（echo/intimacy/stance/report/new_fact/fake_memory/speaks_for_him/location/written/cold），越界判据随 stage 换档
8 复检 rewrite；通过才采用；审稿失败或没有合格改写时输出安全短句；`review` 保留完整结果
9 出站硬闸门：安全分类 + 书面词兜底，命中就换安全短句（direct 也逃不掉），结果进 `gate`
10 最终输出：sanitize → shape_info（去动作、限气泡，截断标记 `truncated`，不静默）
11 关系 tick：更新证据，满足阈值才升级；manual/simulated 只冻阶段，证据照常记
12 trace：模型、阶段、事实、审稿、闸门、gate、字数、识图 provider
```

**CLI、HTTP、QQ adapter 都只调 `turn_service.reply()`（通道经 HTTP API），不各写一套。**

---

## 4. HTTP 接口

启动（token 必填，否则拒绝启动；本机调试可 `--allow-no-token`）：

```bash
XIAOMAN_API_TOKEN=xxx python gateway/http_api.py --port 8787 [--allow-origin http://127.0.0.1:5173]
python beta_chat.py            # 单人内测页面：复用同一个 Handler，自动生成 token，会话固定 beta-2026-11-30
```

默认不发 CORS 头；GET/POST 限流默认 120 次/分/IP（`XIAOMAN_RATE_LIMIT` 可调），超限返回 429 带 `retry_after`；请求体上限 1MB；204 预检响应不带响应体。token 比较用 `hmac.compare_digest`。

### `POST /api/chat`

请求：

```json
{
  "message": "今天好累",
  "history": [
    {"role": "user", "content": "在干嘛"},
    {"role": "assistant", "content": "刷手机"}
  ],
  "model": "deepseek-pro",
  "profile": "friend",
  "plain": false,
  "subtle": false,
  "direct": false,
  "image": "data:image/jpeg;base64,...",
  "image_hint": "sticker",
  "session_id": "alice",
  "request_id": "web-20261202-001"
}
```

`request_id` 是可选幂等键，匹配 `[A-Za-z0-9._:-]{1,120}`；同一请求完成后再发会返回缓存结果并标 `duplicate=true`，仍在处理时返回 409。`history` 每项必须是 `{role, content}`，role 只能是 `user` / `assistant`，但只在该会话服务端 `messages` 为空时作为一次性 bootstrap；有服务端消息时以数据库为准。`session_id` 匹配 `[A-Za-z0-9_-]{1,80}`，缺省 `default`；`profile` 只影响本轮提示词，不写库、不推进关系。

`direct=true` 表示终稿直出（跳过 polish / soft_rewrite / review），**只对受信通道会话生效**：`XIAOMAN_DIRECT_SESSIONS`（默认 `^qq_[A-Za-z0-9_-]{1,60}$`）不匹配时强制关掉，响应带 `direct_denied=true`。direct 仍然要过出站硬闸门。
`image` 必须是 `data:image/...`；`image_hint` 只接受 `sticker|photo`（旧值 `表情包` 自动映射成 `sticker`），其它值返回 400。

响应：

```json
{
  "reply": "怎么了",
  "stage": {"age": 21, "grade": "大三", "focus": "..."},
  "mode": "emotional",
  "model": "doubao-pro",
  "requested_model": "deepseek-pro",
  "review_fallback": false,
  "reviewed": true,
  "gate": {"blocked": false, "safety": "", "guard": []},
  "truncated": false,
  "model_error": "",
  "direct_denied": false,
  "facts": ["..."],
  "review": {"pass": false, "failed": false, "issues": ["echo"], "rewrite": "咋了", "reviewed": true, "gate": {}},
  "guard": [],
  "session_id": "alice",
  "request_id": "web-20261202-001",
  "history_source": "server",
  "duplicate": false,
  "safety": null,
  "memory_write": {"written": false, "reason": "no_trigger"},
  "care_task": null,
  "relation": {"stage": 0, "messages": 12, "deep": 3}
}
```

`review.issues` 统一是字符串数组（模型返回 `{"type","detail"}` 时拍平成 `type:detail`）。`reviewed=false` 表示这轮是 direct 直出、没走审稿；`gate.blocked=true` 表示出站闸门把回复换成了安全短句；`truncated=true` 表示整形时丢了内容（不静默截断）；`model_error` 非空表示模型调用失败、`reply` 是兜底短句。

参数不对返回 400 `{"error": "..."}`；没带/带错 token 返回 401；超限返回 429；同一 `request_id` 仍在处理返回 409 `{"error": "duplicate_request"}`；服务端异常返回 500 `{"error": "internal_error"}`，细节只打到 stderr。

### `GET /api/tools`

返回当前注册的工具、说明、适用关系阶段。

### `GET /api/state`

返回当前 state 和阶段；`?session_id=alice` 看别的会话，缺省 `default`。前端只展示，不直接改数据库。库里的会话清单和清理走 `python manage.py sessions` / `drop-session ID`，不走 HTTP。

### `GET /api/pending`

`?session_id=alice&lease=120`：原子领取到期任务，返回 `tasks`、`lease_seconds`、`ack_required=true`。任务变成 `claimed`，不会直接 `done`；租约过期后可被重新领取，最多尝试 5 次。

### `POST /api/task/ack`

请求：`{"id":"task-...","session_id":"alice","ok":true,"error":""}`。成功 ack 会把回访文本以 `request_id=task:<id>` 幂等写入 `messages`；失败 ack 会重新排期，超过尝试上限标为 `failed`。

### `POST /api/delivery`

请求：`{"session_id":"qq_123","request_id":"qq:1-2","ok":false,"note":"..."}`。通道真的把消息发出去了才算送达；`ok=false` 时那一条 assistant 消息标 `delivery='unsent'`，并写 `delivery_note` 进下一轮提示词（"上一句他没收到，别当他看见了"）。返回 `{marked, delivery_note}`。这是"她以为说过、他其实没收到"的闭环。

### `GET /api/health`

探活。

**前端只调 API；不连 SQLite，不读 `lore.db`。**

---

## 5. 数据库设计

**会话隔离：state 按 `session_id` 存在 `session_state`；默认会话仍用 `state`。`events` 有 `session_id` 列，检索时按会话过滤；种子事实全局共享。新会话第一次出现时从 `memory.STATE_DEFAULTS` 起步，不继承 default 的当前值。同一会话的 `tick()` 读-算-写用 `memory.session_lock` 串行。**

**他的人物资料（`entities.kind='his_fact'`）不按会话隔离，而是跨会话一份，归 `owner_id`（默认 `him`，`XIAOMAN_OWNER_ID` 可覆盖）。换通道不会丢资料，`drop_session()` 也不会删资料；要清人得显式 `drop_owner_profile()`。同一属性只保留最新一条，旧值标 `fact_status='superseded'` 并指向 `superseded_by`，不删数据。老库启动时由 `db.adopt_owner_profile()` 一次性、幂等地补 owner 并收敛重复。**

### 表

```
entities   事实（含他的事实，带 session_id/attr/fact_status/superseded_by/owner_id）
triggers   触发词
stages     时间线
state      默认会话的状态/关系证据
session_state   其他会话的状态
messages   当前活跃对话（带 request_id 唯一索引、delivery 送达标记）
message_archive   归档对话
tasks      回访/提醒任务（租约、attempts）
turns      request_id 幂等与完成结果
turn_effects    每轮副作用账本
incidents  关系/安全事件
events     最近事件（带 session_id）
```

### 访问层

`db.py` 统一：

```
connect()               连接、WAL、busy_timeout
migrate()               建表 + 补列（老库平滑升级）
adopt_owner_profile()   一次性把他的资料收成跨会话一份（幂等，不删数据）
ensure_indexes()        建索引
ensure_schema()         migrate + ensure_indexes
```

### 索引

```
entities(stage, kind)
entities(session_id, kind, fact_status, attr)
entities(owner_id, kind, fact_status)
triggers(keyword)
triggers(entity_id)
events(at)
events(static, expires)
state(key)
session_state(session_id)
messages(session_id, id)
messages(session_id, request_id, role) UNIQUE WHERE request_id<>''
message_archive(session_id, archived_at)
tasks(session_id, status, due_at, lease_until)
incidents(session_id, request_id, kind) UNIQUE WHERE request_id<>''
```

### 事务

- 单条写入自动提交；批量 seed 在一个事务里。
- WAL 允许读不阻塞写。
- 不在前端/接口层直接 `sqlite3.connect`。

### 不放进数据库

```
静态人设（文件）
密钥（private 文件）
旧聊天原文（data，只读参考）
trace 文件（按天 jsonl）
```

---

## 6. 前端调用约定

请求可带 `session_id`（`[A-Za-z0-9_-]{1,80}`）。API 必须带 token（`--token` / `XIAOMAN_API_TOKEN`，没 token 拒绝启动），限流默认 120 次/分/IP（`XIAOMAN_RATE_LIMIT`）；CORS 只对 `--allow-origin` 指定的 origin 放行，默认不发。

```
前端 → POST /api/chat → turn_service → 领域 → 模型
前端 ← reply + stage + mode + model + facts + review
```

前端只负责：

```
输入框
气泡渲染
显示阶段/模型（可选）
错误重试
```

**不负责：关系判断、事实检索、提示词、审稿。**

---

## 7. 迁移步骤

已物理分层：

```
domain/            领域规则 + ports
domain/ports.py    LLM/领域端口
application/       编排
infrastructure/    db/sqlite_memory/llm/vision/netguard/tools/bootstrap
interfaces/        CLI/API/QQ adapter
```

根目录不再保留旧模块；`gateway/` 只保留 CLI/API 兼容包装。

**先保证能跑，再搬文件；不为了目录好看破坏测试。**

---

## 8. 边界规则

```
领域层不 import 接口层
接口层不 import sqlite3
数据库访问只走 db.py
模型调用只走 llm.py（领域层也不自己发 HTTP）
一次对话只走 turn_service
出网只走 netguard（搜索/读页/取图都不许自己 urlopen）
通道层（QQ adapter）只调 HTTP API，不碰数据库、不 import domain
```

**违反这七条，架构就会重新烂回脚本堆。**

前六条由 `scripts/check_architecture.py` 在收口时自动检查（`./scripts/check.sh` 会跑）。
第 7 条（出网只走 netguard）的例外：`llm.py`（模型调用唯一出口）、`interfaces/`（只连本机 API）、
`tools/weather.py` 和 `tools/map.py`（固定域名的公开 API，URL 不来自用户输入）。
规则真正要拦的是"用户可控 URL 自己 urlopen"。

`scripts/` 下是烧 API 的实验/盲选/对比脚本，不是单测；`tests/` 下只放不触网的单测。
