#!/bin/sh
# 截 Kindle 当前屏幕存到 $1
cd "$(dirname "$0")"
nc -l 192.168.15.201 9999 > "$1" &
sleep 1
python3 ksh.py 'cd /mnt/us; screenshot >/dev/null 2>&1; sleep 1; F=$(ls -t screenshot_*.png | head -1); nc 192.168.15.201 9999 < $F; rm -f screenshot_*.png' 30
wait
