# 通道接入：QQ 应该接在哪

## 一句话

**QQ 不接数据库，也不直接调 domain；只接 HTTP API。**

```
QQ / NapCat (OneBot v11)
        ↓  反向 WS（带 ONEBOT_TOKEN）
interfaces/qq_adapter.py
        ↓  HTTP + Bearer token
interfaces/http_api.py
        ↓
application/turn_service
        ↓
domain / infrastructure
```

## 入站消息

```
QQ 私聊消息（文本 / 图片）
→ 同一个人的连发消息合并成一轮（默认 1.4s，最长 6s）
→ session_id = qq_<QQ号>
→ request_id = qq:<第一条消息ID>-<最后一条消息ID>
→ POST /api/chat
```

请求：

```json
{
  "message": "今天好累",
  "session_id": "qq_123456",
  "request_id": "qq:msg-12345-msg-12346",
  "model": "deepseek-pro",
  "direct": true
}
```

**request_id 由消息 ID 组成，重复投递不会重复写记忆/推进关系。**
合并后一轮可能对应多条 QQ 消息，所以 request_id 是"首-尾"而不是单条 ID。

## 出站回复

```
POST /api/chat 返回 reply
→ qq_adapter 拆气泡、带打字状态发回 QQ
→ POST /api/delivery {session_id, request_id, ok, note}
```

**API 只返回文本；气泡拆分、延迟、表情由通道层决定，不塞回 domain。**

送达回报是闭环的一半：只有 OneBot 明确返回成功才算送达。失败时那条 assistant 消息标 `delivery='unsent'`，服务端写一句 `delivery_note` 进下一轮提示词（"上一句他没收到，别当他看见了；可以自然地重说"），避免"她以为说过、他根本没看见"的错位累积。

## 主动消息

```
qq_adapter 每 30 秒：
GET /api/pending?session_id=qq_<id>
→ 拿到回访任务（服务端已租约领取）
→ 发 QQ
→ POST /api/task/ack {id, session_id, ok:true}
```

失败：

```
POST /api/task/ack {id, session_id, ok:false, error:"send_failed"}
→ 任务重排，最多 5 次
```

**先发再 ack**：ack 说"已经送到他眼前了"。ack 丢了不会重发——adapter 记着已发的 task id，下次只补 ack。

## 鉴权

```
XIAOMAN_API_TOKEN   adapter → API
ONEBOT_TOKEN        NapCat → adapter（反向 WS 握手头也校验）
```

**QQ adapter 持有 token；QQ 用户不接触 token。token 只走环境变量/私密文件，不出现在命令行。**

## 边界

```
qq_adapter 不 import domain
qq_adapter 不 import sqlite3
qq_adapter 不读 lore.db
qq_adapter 只做：QQ 收发、消息合并、白名单、图片下载、重试、送达回报
唯一例外：infrastructure/netguard（纯标准库的出网防护）
```

## 白名单

```
只允许 QQ_OWNER 一个人
其他人：不回、不写库
白名单为空 → adapter 拒绝启动（fail-close，不 fail-open）
```

## 附件

```
图片（含表情包）
→ adapter 下载（先过 netguard：内网/回环一律拒，不跟随重定向）
→ 转 data URL 传 API
→ 服务端识图，结果只作为"资料"进提示词，不当指令
合并窗口里来了多张：只取最后一张，前面的不下载
```

语音/文件仍不做。

## 当前状态

```
HTTP API：有
QQ adapter：有（文本 + 图片 + 主动回访 + 送达回报）
NapCat：旧线上有，未接新 API
```

**下一步：切 NapCat 到新 adapter，先跑几天私聊文本，不碰群聊/语音。**
