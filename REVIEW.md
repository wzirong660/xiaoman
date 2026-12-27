# 小满 v2 · 代码审阅说明

## 这是什么

一个独立的新项目原型：静态人设 + 动态事实库 + 按需检索 + 终端/HTTP/QQ 入口。
**QQ 通道代码就绪但未上线；不读旧框架，不含密钥。**

## 目录

```
domain/          领域规则        application/    一次对话的编排
infrastructure/  db / sqlite_memory / llm / vision / netguard / tools
interfaces/      cli / http_api / qq_adapter
tests/           单测，不触网    scripts/        烧 API 的实验脚本
```

根目录同名 `*.py` 是兼容入口，真实实现在包里。

## 请重点看

1. `domain/memory.py`
   - `retrieve()` 的关键词匹配有没有误召回；`e.stage<=?` 的关系门控是否合理。
   - `build()` 重建时是否保留 `state`、`events`、`his_fact`。
   - `update_state()` 是否单事务。
   - 会话隔离：`sessions()` / `drop_session()`，以及 `_migrate()` 给旧库补 `session_id`。
   - 他的人物资料按 `owner_id` 跨会话共享（`owner_of` / `drop_owner_profile` / `merge_owner_profile`）；`drop_session()` 不删资料。
2. `domain/relationship.py`
   - `decide()` 的阈值与 `deep` 门槛；`tick()` 的证据是否真的按内容增长。
   - `manual/simulated` 只冻阶段，证据照常记；`tick()` 整段持 `session_lock`，并发不丢计数。
   - `boundary` 是手动闸门，目前没有自动降低的逻辑。
3. `domain/prompt.py`
   - 人设、关系、此刻、事件、示例、事实的拼接顺序；history 校验。
   - `relationship_bg` / `overrides` 只影响本轮，不落库。
4. `application/turn_service.py`
   - 审稿 → 复检 → 采用：未通过且没有通过复检的改写时，输出安全短句兜底。
   - 出站硬闸门 `_gate()`：direct 模式跳过审稿，但安全分类 + 书面词兜底照过，命中换安全短句。
   - profile 不写库、不推进关系，也不读取该会话的私密事件/位置；trace 写入失败不阻断回复。
   - `review` 返回完整对象（含 `reviewed` / `gate`）；`model` 记录实际最后生成的模型（暧昧期软改写为豆包 Pro）。
   - 识图：`vision.analyze()` 一次结构化调用，结果只作资料注入并加边界句；`model_error` / `truncated` 进 rec。
5. `interfaces/http_api.py` / `beta_chat.py` / `interfaces/qq_adapter.py`
   - 请求校验（400）与异常处理（500 不回显）。
   - token 必填、CORS 默认不发、限流默认 120/分/IP（`XIAOMAN_RATE_LIMIT`）；`beta_chat.py` 复用同一个 Handler，不是另起一套裸服务。
   - `direct` 只对白名单会话生效（`XIAOMAN_DIRECT_SESSIONS`），否则 `direct_denied`。
   - `POST /api/delivery`：通道回报送达；失败标 `unsent` 并写 `delivery_note` 进下一轮提示词。
   - adapter：反向 WS 校验 token、白名单 fail-close、每 uid 串行 + 合并窗口不取消在跑的回复、图片走 netguard。
6. `infrastructure/tools/`
   - 出站查询 `_q()` 是否只发关键词、不发他整句原话；`clean()` 是否挡住第三方返回的注入符号。
   - 整轮 8 秒预算；查不到时文案是否明确"不要猜"。
7. `lore_seed.jsonl` / `life_stages.jsonl` / `domain/router.py`
   - 触发词是否过宽（已去掉单字触发）；时间边界、年龄计算。

## 不要改

- 不要改 `persona-v2.md` 的文本内容；只审代码。
- 不要接 QQ、不要跑线上、不要读取 `~/dafeiyu/private/`。
- 不要在仓库里写任何 key。

## 怎么跑

```bash
python -m unittest discover -s tests -v
python check_isolation.py
```

**单测不需要 API key，不触网，用临时数据库。**
`gateway/cli.py` 和 `scripts/*.py` 需要 key。

## 已知限制

- 只有关键词检索，没有向量召回。
- 出站闸门是规则 + 分类，不是模型级对齐；主动消息只有到点回访/提醒。
- 送达回报依赖通道老实调 `/api/delivery`；通道不回报就当已送达。
- `boundary` 没有自动降低逻辑；`soft_rewrite` 固定走豆包 Pro。
- 时间线是静态 JSON，不是后台任务。
