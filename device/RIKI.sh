#!/bin/sh
# 首次安装：在已越狱的 Kindle 主页点一下它。需要先把 riki 文件夹拷到 Kindle 盘根目录。
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
S=/mnt/us/riki; D=/var/local/riki
mkdir -p $D
for f in panel.sh clock.ttf riki.conf riki-usb.conf; do
  [ -s $S/$f ] || { echo "缺 $f"; exit 1; }
  cp $S/$f $D/$f
done
mntroot rw >/dev/null 2>&1
cp $D/riki.conf $D/riki-usb.conf /etc/upstart/
sync
mntroot ro >/dev/null 2>&1
rm -f /tmp/riki.book
stop riki 2>/dev/null
start riki
