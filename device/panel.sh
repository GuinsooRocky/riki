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
POWER=/sys/devices/system/wario_charger/wario_charger0
# 面板用不到的系统程序：启动时关掉，看书时开回来；x 一关，系统屏保也就画不出来，休眠时留着小龙
JOBS="cmd appmgrd archive cron demd dpmd dynconfig perfd phd rcm stackdumpd tmd todo wifid x"
cd /

if [ "$1" = book ]; then
  touch /tmp/riki.book    # 有这个标记，原界面就绪时面板不抢；重启自动清掉
  stop riki
  pkill -f 'panel.sh tap'
  echo 1 > $POWER/allow_charging
  lipc-set-prop com.lab126.powerd preventScreenSaver 0
  for j in $JOBS; do start $j; done
  start lab126_gui
  exit
fi

if [ "$1" = tap ]; then   # 由面板拉起：手指按下就把坐标报给 Mac，触摸坐标和屏幕像素一一对应
  X=0; Y=0
  exec 3</dev/input/event1
  while DOWN=; ev=$(dd bs=1024 count=1 <&3 2>/dev/null | hexdump -v -e '8/2 "%04x " "\n"'); do
    [ -n "$ev" ] || exit
    eval "$(echo "$ev" | awk '$5!="0003"{next} $6=="0035"{print "X=$((0x" $7 "))"} $6=="0036"{print "Y=$((0x" $7 "))"} $6=="0039"&&$7!="ffff"{print "DOWN=1"}')"
    v=$(cat /tmp/riki.shown 2>/dev/null)
    [ -n "$DOWN" ] && [ -n "$v" ] || continue
    wget -q -T 4 -O /dev/null "$MAC/tap/$v/$X/$Y" 2>/dev/null || continue
    { for i in 1 2; do sleep 3; pkill -f '^sleep 8$'; done; } &    # 点中了：等 Mac 画好新图，叫醒面板马上取，不等满 8 秒
  done
  exit
fi

touch_on() {  # 触摸监听不在就拉起来
  [ -n "$TAP" ] && grep -q panel.sh /proc/$TAP/cmdline 2>/dev/null || { pkill -f 'panel.sh tap'; sh $D/panel.sh tap & TAP=$!; }
}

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
    fbink -q -W GC16 -g file="$1"
  fi
}

battery() {  # 常年插着电，充到 80 就停、掉到 75 再充，防鼓包；停充时整机仍吃 USB 的电
  mode=$(cat $POWER/mode)
  if [ "$CHG" = 1 ] && [ "$mode" = 5 ] && [ "$(lipc-get-prop com.lab126.powerd battLevel)" -ge 80 ]; then
    echo 4 > $POWER/mode; say "停充 mode=$(cat $POWER/mode)"
  elif [ "$mode" = 4 ] && { [ "$CHG" != 1 ] || [ "$(lipc-get-prop com.lab126.powerd battLevel)" -le 75 ]; }; then
    echo 1 > $POWER/allow_charging; say "恢复充电 mode=$(cat $POWER/mode)"
  fi
}

light() {  # 拔了线关背光，插回来恢复原来的亮度
  if [ "$CHG" = 1 ]; then
    lipc-set-prop com.lab126.powerd wakeUp 1    # 睡着后插线只醒到屏保状态，不叫醒会再睡过去
    [ -s $D/fl ] && lipc-set-prop com.lab126.powerd flIntensity "$(cat $D/fl)"
  else
    fl=$(lipc-get-prop com.lab126.powerd flIntensity)
    [ "${fl:-0}" -gt 0 ] || return
    [ "$fl" = "$(cat $D/fl 2>/dev/null)" ] || echo "$fl" > $D/fl
    lipc-set-prop com.lab126.powerd flIntensity 0
  fi
}

night() {  # 连不上 Mac：睡着的小龙。插着电就走时钟，拔了线不走，免得停在错的时间
  if [ "$SHOWN" != night ]; then
    [ -s $D/off.png ] && draw $D/off.png full
    SHOWN=night; MIN=; : > /tmp/riki.shown
  fi
  if [ "$CHG" = 1 ]; then
    now=$(($(date +%s) + $(cat $D/offset 2>/dev/null || echo 0)))
    m=$(date -u -d @$now +%H:%M)
    [ "$m" = "$MIN" ] && return
    [ -n "$MIN" ] && case $m in *[13579]) return;; esac    # 时钟 2 分钟走一次，省屏
    [ -n "$MIN" ] && case $m in *:00) draw $D/off.png full;; esac    # 每小时全闪一次清残影
    MIN=$m
    w=$(date -u -d @$now +%u | sed 's/1/一/;s/2/二/;s/3/三/;s/4/四/;s/5/五/;s/6/六/;s/7/日/')
    d="$(date -u -d @$now +%m | sed 's/^0//') 月 $(date -u -d @$now +%d | sed 's/^0//') 日 周$w"
    fbink -q -m -t regular=$FONT,px=288,top=78,padding=HORIZONTAL "$m"
    fbink -q -m -t regular=$FONT,px=72,top=372,padding=HORIZONTAL "$d"
  fi
}

SHOWN=; V=; MISS=0; N=0; TAP=
: > /tmp/riki.shown

say start
# 面板只走 USB，Wi-Fi 用不上，关掉省电
[ "$(lipc-get-prop com.lab126.cmd wirelessEnable 2>/dev/null)" = 0 ] || lipc-set-prop com.lab126.cmd wirelessEnable 0 2>/dev/null
net
touch_on
initctl status lab126_gui | grep -q running && { stop lab126_gui; say "gui stopped"; }
# 开机进度条本来由系统界面就绪后关；我们提前接管，得自己关，等它退干净再画
initctl status bootactions | grep -q running && { lipc-set-prop com.lab126.bootactions stop 1; sleep 2; say "进度条 $(initctl status bootactions)"; }
for j in $JOBS; do stop $j 2>/dev/null; done; killall certmand 2>/dev/null
[ -s $D/off.png ] && night

while :; do
  CHG=$(cat $POWER/connected)    # 看线插没插；停充时 isCharging 也是 0，不能用
  # 插着电不休眠；拔了线放它去睡，省电。只在插拔那一下写，不每轮去动电源管理
  [ "$CHG" = "$CHG0" ] || { lipc-set-prop com.lab126.powerd preventScreenSaver "${CHG:-0}"; light; CHG0=$CHG; }
  battery
  [ "$CHG" = 1 ] || { night; sleep 30; continue; }    # 拔了线肯定连不上 Mac，不白找
  net
  touch_on
  if get v /tmp/kp.v; then
    MISS=0
    v=$(cat /tmp/kp.v)
    if [ "$SHOWN" != live ] || [ "$v" != "$V" ]; then
      if get p.png /tmp/kp.png; then
        : > /tmp/riki.shown     # 换图这一两秒不认点击，免得点到旧位置的卡
        [ "$SHOWN" = live ] && draw /tmp/kp.png || draw /tmp/kp.png full
        SHOWN=live; V=$v; echo $v > /tmp/riki.shown
        # 顺手备好断线画面和时差；变了才写，少磨闪存
        get off.png /tmp/kp.off && ! cmp -s /tmp/kp.off $D/off.png && cp /tmp/kp.off $D/off.png
        get t /tmp/kp.t && {
          o=$(($(cat /tmp/kp.t) - $(date +%s))); o0=$(cat $D/offset 2>/dev/null || echo 999999)
          [ $((o - o0)) -gt 5 ] || [ $((o0 - o)) -gt 5 ] && echo $o > $D/offset
        }
      fi
    fi
  else
    MISS=$((MISS + 1))
    [ $MISS -ge 3 ] && night
  fi
  sleep 8
done
