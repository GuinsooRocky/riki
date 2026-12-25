#!/bin/sh
# Kindle 端面板。开机由 /etc/upstart/riki.conf 拉起。
#   panel.sh        面板常驻
#   panel.sh book   退出面板，回到 Kindle 原来的界面看书；rm /tmp/riki.book 再 start riki，或重启，回面板
export PATH=/usr/sbin:/usr/bin:/sbin:/bin:/var/local/kmc/bin
D=/var/local/riki
IP=192.168.15.244
MAC=http://192.168.15.201:8015
FONT=$D/clock.ttf
LOG=/tmp/riki.log
cd /

if [ "$1" = book ]; then
  touch /tmp/riki.book    # 有这个标记，原界面就绪时面板不抢；重启自动清掉
  stop riki
  lipc-set-prop com.lab126.powerd preventScreenSaver 0
  start lab126_gui
  exit
fi

say() { echo "$(date +%T) $*" >> $LOG; }

net() {
  # 告诉系统的 USB 管理进程用网卡模式，插线就不会变 U 盘；它会加载 g_ether 并配好 IP
  [ "$(lipc-get-prop com.lab126.volumd useUsbForNetwork)" = 1 ] || lipc-set-prop com.lab126.volumd useUsbForNetwork 1
  lsmod | grep -q '^g_ether' || { sleep 2; lsmod | grep -q '^g_ether' || modprobe g_ether host_addr=EE4900000000 dev_addr=EE1900000000; }
  ifconfig usb0 2>/dev/null | grep -q "$IP" || ifconfig usb0 $IP netmask 255.255.255.0 up
  # 远程入口只在 USB 口上开，不暴露给 Wi-Fi
  pidof telnetd >/dev/null || telnetd -b $IP:2323 -l /bin/sh
  # 给 Mac 自动发地址，不带网关，不影响 Mac 上网
  pidof udhcpd >/dev/null || {
    printf 'start 192.168.15.201\nend 192.168.15.201\ninterface usb0\nmax_leases 1\nlease_file /tmp/kp.leases\npidfile /tmp/kp.udhcpd.pid\noption subnet 255.255.255.0\noption lease 864000\n' > /tmp/kp.udhcpd.conf
    touch /tmp/kp.leases
    udhcpd /tmp/kp.udhcpd.conf
  }
}

get() { wget -q -T 4 -O "$2" "$MAC/$1" 2>/dev/null && [ -s "$2" ]; }

draw() {  # 大约每 20 次全闪一下，清掉残影
  N=$((N + 1))
  if [ "$2" = full ] || [ $((N % 20)) = 0 ]; then
    fbink -q -c -f -g file="$1"
  else
    fbink -q -g file="$1"
  fi
}

night() {  # 连不上 Mac：睡猫。插着电就走时钟，拔了线不走，免得停在错的时间
  if [ "$SHOWN" != night ]; then
    [ -s $D/off.png ] && draw $D/off.png full
    SHOWN=night; MIN=
  fi
  if [ "$CHG" = 1 ]; then
    now=$(($(date +%s) + $(cat $D/offset 2>/dev/null || echo 0)))
    m=$(date -u -d @$now +%H:%M)
    [ "$m" = "$MIN" ] && return
    MIN=$m
    w=$(date -u -d @$now +%u | sed 's/1/一/;s/2/二/;s/3/三/;s/4/四/;s/5/五/;s/6/六/;s/7/日/')
    d="$(date -u -d @$now +%m | sed 's/^0//') 月 $(date -u -d @$now +%d | sed 's/^0//') 日 周$w"
    fbink -q -m -h -t regular=$FONT,px=288,top=78,padding=HORIZONTAL "$m"
    fbink -q -m -h -t regular=$FONT,px=72,top=372,padding=HORIZONTAL "$d"
  fi
}

SHOWN=; V=; MISS=0; N=0; KEEP=

say start
net
initctl status lab126_gui | grep -q running && { stop lab126_gui; say "gui stopped"; }
[ -s $D/off.png ] && night

while :; do
  CHG=$(lipc-get-prop com.lab126.powerd isCharging 2>/dev/null)
  # 插着电不休眠；拔了线放它去睡，省电
  [ "$CHG" = "$KEEP" ] || { lipc-set-prop com.lab126.powerd preventScreenSaver "${CHG:-0}"; KEEP=$CHG; }
  net
  if get v /tmp/kp.v; then
    MISS=0
    v=$(cat /tmp/kp.v)
    if [ "$SHOWN" != live ] || [ "$v" != "$V" ]; then
      if get p.png /tmp/kp.png; then
        [ "$SHOWN" = live ] && draw /tmp/kp.png || draw /tmp/kp.png full
        # 刚连上时顺手存好断线画面和时差
        [ "$SHOWN" = live ] || {
          get off.png /tmp/kp.off && ! cmp -s /tmp/kp.off $D/off.png && cp /tmp/kp.off $D/off.png
          get t /tmp/kp.t && echo $(($(cat /tmp/kp.t) - $(date +%s))) > $D/offset
        }
        SHOWN=live; V=$v
      fi
    fi
  else
    MISS=$((MISS + 1))
    [ $MISS -ge 3 ] && night
  fi
  sleep 8
done
