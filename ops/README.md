# ops/ · 运维资产（从本机私有目录收进仓库）

这里放**部署与运维脚本**，让"新机器能复现"不再依赖 `~/dafeiyu` 里的私有文件。

```
ops/launchd/           12 个 launchd plist（原样拷自 ~/Library/LaunchAgents/；第 12 个是每周判官体检）
ops/qq-watch.sh        QQ 栈看护（API 8787 / adapter 6199），launchd com.xiaoman.qqstack 每分钟调
ops/web-watch.sh       Web 测试栈看护（8788/8899/8799），launchd com.xiaoman.webstack 每分钟调
ops/weekly-judge.sh    每周日 21:00 本地判官体检（起 MLX→对照→关服务），launchd com.xiaoman.weeklyjudge
ops/backup.py          DB 快照 + 代码 bundle 到 iCloud（launchd com.xiaoman.backup 每日 04:10）
```

## 安装（新机器）

```bash
# 1) 依赖路径：本机 python/项目路径写死在 plist 里，路径不同要先改
grep -l /Users/gugugaga ops/launchd/*.plist | head

# 2) 拷进 LaunchAgents 并加载
cp ops/launchd/com.xiaoman.*.plist ~/Library/LaunchAgents/
for f in ~/Library/LaunchAgents/com.xiaoman.*.plist; do
  launchctl bootstrap "gui/$(id -u)" "$f"
done

# 3) 把 ops 里的看护脚本放到 launchd 引用的位置（或改 plist 指向 ops/）
mkdir -p ~/dafeiyu/run
cp ops/qq-watch.sh ops/web-watch.sh ops/backup.py ~/dafeiyu/
chmod +x ~/dafeiyu/qq-watch.sh ~/dafeiyu/web-watch.sh ~/dafeiyu/backup.py
```

## 注意：napcat.plist 里的机器人号已替换成 `<机器人号>`

安装前把它换成真实号（见 `~/dafeiyu/private/`），例如：

```bash
BOT=你的机器人号
sed "s/<机器人号>/$BOT/" ops/launchd/com.xiaoman.napcat.plist > ~/Library/LaunchAgents/com.xiaoman.napcat.plist
```

## 密钥与隐私

所有 token/key 只在 `~/dafeiyu/private/`（600），**不在仓库**；脚本只读这个目录。
`backup.py` 会把 `lore.db` 快照和代码 bundle 送到 iCloud（真实聊天数据，注意隐私）。
