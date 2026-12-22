#!/bin/zsh
# 构建 小满.app（Swift/WebKit 外壳 + 图标），输出到 ~/Applications 和桌面文件夹。
ROOT="/Users/gugugaga/Desktop/小满/项目"
PY="$HOME/dafeiyu/miniconda3/envs/dafeiyu/bin/python"
APP="$HOME/Applications/小满.app"
DESK="/Users/gugugaga/Desktop/小满/小满.app"
TMP="$(mktemp -d)"
set -e
rm -rf "$APP"; mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
swiftc -O -framework Cocoa -framework WebKit "$ROOT/app/macos/XiaomanApp.swift" -o "$APP/Contents/MacOS/Xiaoman"
cp "$ROOT/app/macos/Info.plist" "$APP/Contents/Info.plist"
"$PY" "$ROOT/scripts/make_app_icon.py" "$TMP/AppIcon.iconset" >/dev/null
iconutil -c icns "$TMP/AppIcon.iconset" -o "$APP/Contents/Resources/AppIcon.icns"
codesign --force --deep --sign - "$APP" >/dev/null 2>&1 || true
rm -rf "$DESK"; cp -R "$APP" "$DESK"
rm -rf "$TMP"
echo "$APP"
