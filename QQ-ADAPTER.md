# QQ Adapter 使用说明

## 会收什么

```
私聊文本
私聊图片（含表情包）：下载后走识图，只作为"资料"进提示词
```

**不收：** 群消息、语音、文件、其它人的私聊（不在白名单直接忽略，不写库）。

## 会发什么

```
只发私聊文字
一条回复最多拆 3 条气泡，每条最多 180 字（截断会打日志，不静默）
发之前置"正在输入"，发完取消
收到就先标已读，再想怎么回
回访任务到点主动发一条文字
```

**不会发：** 群消息、图片、语音、文件、表情包（她只发文字）。

## 不会做什么

```
不读 lore.db
不 import domain
不直接调模型
不处理群聊
```

唯一的项目内依赖是 `infrastructure/netguard.py`（纯标准库的出网防护），用来挡住"图片 URL 指向内网"这类探测。

## 一轮是怎么走的

```
收到消息 → 进这个人的合并批次（默认等 1.4s，最长等 6s，他一直打字也不会让她一直不回）
         → 窗口内的多条文本合并成一轮，多张图只取最后一张（前面的根本不下载）
         → 拿到这个人的串行锁（同一人永远一问一答，不会乱序）
         → 标已读 → 下载图片 → POST /api/chat（direct:true）
         → 拆气泡、带打字状态发出去
         → POST /api/delivery 回报到底送达没有
```

两条硬规则：

1. **回复已经在路上就不许取消。** 批次从 `waiting` 进 `running` 之后，新消息只会开下一批，不会把正在跑的这轮 cancel 掉（老版本会 cancel，结果就是他多发一句话她就不回了）。
2. **只有明确成功才算送达。** OneBot 返回 `status=="ok"` 或 `retcode==0` 才算发出去；失败时 `_send` 返回失败，adapter 会 `POST /api/delivery {ok:false}`，服务端把那条消息标 `unsent`，并在下一轮提示词里写一句"上一句他没收到，别当他看见了"。

## 启动顺序

### 1. 启动 API

```bash
XIAOMAN_API_TOKEN=换成你的token \
python interfaces/http_api.py --port 8787
```

### 2. 启动 adapter

```bash
XIAOMAN_API_TOKEN=同一个token \
ONEBOT_HTTP=http://127.0.0.1:3001 \
ONEBOT_TOKEN=NapCat的token \
QQ_OWNER=你的QQ号 \
python interfaces/qq_adapter.py --port 6200
```

**缺 `QQ_OWNER` 或缺 token 时 adapter 直接拒绝启动**（fail-close）。白名单为空等于对全 QQ 开放，不允许。
确认 NapCat 真的没配 WS token 时，才用 `ONEBOT_ALLOW_NO_TOKEN=1` 显式放行。

一键起（API + adapter + NapCat，pid/log 都在 `~/dafeiyu/run/`）：

```bash
scripts/start_test_qq.sh              # 默认不动旧 AstrBot
scripts/start_test_qq.sh --stop-legacy  # 顺手停掉旧 AstrBot（破坏性，要显式加）
scripts/start_test_qq.sh --stop       # 只停本脚本起的 API 与 adapter
```

脚本会先探 `/api/health` 就绪再起 adapter，adapter 崩了 5 秒后自动重拉。

### 3. NapCat 改连接

OneBot websocket client 的 URL 指向 adapter 端口（默认测试用 6199，手工起用 6200）。
反向 WS 也要带 token：adapter 会校验握手头 `Authorization: Bearer <ONEBOT_TOKEN>`，不对就 close(4401)。

**注意：旧 AstrBot 也占着 6199。两个不能同时收同一个 QQ；先停旧的（`--stop-legacy`），再切新的。**

### 4. 扫码

NapCat 重启后扫码登录。
**这一步必须你本人做，我不代扫。**

## 可调环境变量

```
QQ_MERGE_SECONDS     合并窗口，默认 1.4
QQ_MERGE_MAX_WAIT    合并窗口最长等待，默认 6
QQ_POLL_SECONDS      回访轮询间隔，默认 30
QQ_API_TIMEOUT       调 API 的超时，默认 180（必须大于服务端最坏耗时，否则回复会丢在超时里）
QQ_DELAY_SCALE       发送前停顿的倍率，默认 1
QQ_IMAGE_LIMIT       单张图上限，默认 5MB
QQ_IMAGE_LOCAL_PORTS 允许的本机图片端口（NapCat 图床），默认空=只允许公网
```

## 安全

```
QQ_OWNER 白名单：只回主人；白名单缺失直接拒绝启动
反向 WS 校验 ONEBOT_TOKEN（常量时间比较）
图片 URL 先过 netguard：内网/回环/保留段一律拒，不跟随重定向
识图文本进提示词前加边界句，只当资料不当指令
API token 和 NapCat token 都走环境变量/私密文件，不出现在命令行（ps 里看不见）
```

## 终稿模式

QQ adapter 固定传 `direct:true`：模型用原话 + 代码提示词直接出终稿，不再被 polish/review 改写。
服务端只对白名单会话（默认 `^qq_[A-Za-z0-9_-]{1,60}$`）接受 direct，其它会话请求 direct 会被强制关掉并回 `direct_denied:true`。
direct **不等于没有闸门**：出站前还要过安全分类和书面词兜底，命中就换成安全短句，`gate.blocked:true`。

## 当前状态

```
adapter 代码：有
单元测试：有
NapCat：当前没跑
旧线上：没动
```

**没有切 NapCat 之前，QQ 不会收到任何消息。**
