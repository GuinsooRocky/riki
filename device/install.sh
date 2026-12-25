#!/bin/sh
# 把 Kindle 端程序装上/更新（Mac 服务要开着，Kindle 要插着线）
cd "$(dirname "$0")"
python3 ksh.py '
D=/var/local/riki; U=http://192.168.15.201:8015; mkdir -p $D
for f in panel.sh clock.ttf riki.conf riki-usb.conf; do wget -q -O $D/$f.new $U/$f && [ -s $D/$f.new ] || { echo "下载 $f 失败"; exit 1; }; done
sh -n $D/panel.sh.new || exit 1
for f in panel.sh clock.ttf riki.conf riki-usb.conf; do mv $D/$f.new $D/$f; done
for c in riki.conf riki-usb.conf; do
  cmp -s $D/$c /etc/upstart/$c || { mntroot rw >/dev/null 2>&1; cp $D/$c /etc/upstart/$c; sync; mntroot ro >/dev/null 2>&1; }
done
rm -f /tmp/riki.book; stop riki 2>/dev/null; pkill -f "sh /var/local/[a-z]*/panel.sh"; start riki
cmp $D/riki.conf /etc/upstart/riki.conf && cmp $D/riki-usb.conf /etc/upstart/riki-usb.conf && echo 自启已装; mount | grep " / type ext3"' 60
