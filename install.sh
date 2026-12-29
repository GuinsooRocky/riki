#!/bin/sh
# Mac 端：装成开机常驻服务。sh install.sh / sh install.sh uninstall
set -e
cd "$(dirname "$0")"
L=com.guinsoo.riki; P="$HOME/Library/LaunchAgents/$L.plist"
launchctl bootout "gui/$(id -u)/$L" 2>/dev/null || true
[ "$1" = uninstall ] && { mv "$P" "$HOME/.Trash/"; echo "已卸载"; exit; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || { echo "需要 Python 3.10 以上"; exit 1; }
# 画图用 Pillow。装到用户目录；Homebrew 的 Python 要多加一个开关才肯装
python3 -c "import PIL" 2>/dev/null || python3 -m pip install -q --user pillow 2>/dev/null || python3 -m pip install -q --user --break-system-packages pillow
mkdir -p "$HOME/Library/LaunchAgents"
cat > "$P" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>$L</string>
<key>ProgramArguments</key><array><string>$(command -v python3)</string><string>$PWD/panel.py</string></array>
<key>RunAtLoad</key><true/><key>KeepAlive</key><true/>
<key>StandardOutPath</key><string>/tmp/riki.log</string>
<key>StandardErrorPath</key><string>/tmp/riki.log</string>
</dict></plist>
EOF
sleep 1
launchctl bootstrap "gui/$(id -u)" "$P"
echo "已启动，日志在 /tmp/riki.log"
