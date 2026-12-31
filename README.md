# riki

把一台越狱的旧 Kindle 变成 Mac 桌边的按键板和状态屏：点一下调出 App、切歌、调音量；切到另一面，每个 Claude Code 会话在干嘛、哪个在等你，瞄一眼就知道。

![预览](docs/preview.png)

两个台互相切换：控制台点中间顶上的「监控台」，监控台点左下角的「控制台」。刚开机、刚插上 USB 先是控制台。两个台都横着放，插线那头朝左。

**控制台**：固定的一张按钮，不看会话，也不重画。左边微信、飞书、网易云、Paseo、截图（Snipaste）、lich，右边上一首、下一首、音量减、音量加、播放/暂停。点 App 调到前面，已经在前面就收起。换按钮：改 `draw.py` 的 `PAD`、`ICON` 和 `panel.py` 的 `press`

**监控台**：一个会话一格，写着状态、过了多久、名字

- **黑底**：该你看的。「等你」「出错停了」带白底标签，还写着在问什么、报了什么错；「完成」不带
- **白底**：正在干活，不用管；派了子 agent 会写几个
- **虚线框**：手上没有命令在跑，又 10 分钟没动静，可能卡住
- **Paseo**：在 Paseo 里开的会话合成一张卡，写几个在执行，时间取最长的；里面有等你、出错的，这张卡就变黑并写出内容。左边的计数还是按会话算
- **左边一条**：等你、完成、在跑各几个
- **右边四个按钮**：信息（微信）、音乐（网易云）、播放/暂停（按当前放没放只显示一个图标）、下一首。点 App 调到前面，已经在前面就收起。换成别的：改 `draw.py` 的 `KEYS`、`ICON` 和 `panel.py` 的 `APPS`
- **顺序**：跟 iTerm 标签页一致，从上到下，分屏从左到右；面板上先左后右，再到下一行。超过 9 张卡改成等你、完成、在跑三张汇总卡，写着各几个、都是谁，在跑的加上子 agent 总数
- **锁屏**：Mac 锁屏时点 Kindle 不会动 Mac；锁屏满 3 分钟两个台都进屏保，点一下看 3 分钟，解锁回到锁屏前那个台
- **换成自己的图**：把图存成仓库目录下的 `saver.png`（横图，约 3:2），空闲画面就用它代替小龙；不会进仓库
- **小龙**：全部完成超过 10 分钟、没有会话，或没连上 Mac

只走 USB 数据线，Kindle 不用联网，内容不出你的 Mac。不需要给 Claude Code 加钩子。

## 怎么工作

```
~/.claude 里的会话记录 → panel.py（用 draw.py 画成图） → USB 网口 → Kindle 上的 fbink 画出来
```

- 在监控台时，`panel.py` 每 5 秒读一次 `~/.claude/sessions/*.json` 和会话记录，会话状态一变就画一张新图（Pillow 直接画，几十毫秒），「过了几分钟」和子 agent 个数平时 2 分钟才更新一次（墨水屏刷新次数有限），在 `192.168.15.201:8015` 上提供，这个地址只在 USB 网口上有。
- Kindle 用系统自带的开关（`com.lab126.volumd useUsbForNetwork`）把 USB 口从 U 盘切成网卡，并给 Mac 自动分配地址。不需要第三方 usbnet 包，Mac 也不用改网络设置。

## 需要什么

- 已越狱、带 KMC（能在主页点 `.sh` 运行，自带 `/var/local/kmc/bin/fbink`）的 Kindle。只在 Paperwhite 3（固件 5.16.2.1.1，1072×1448）上试过，别的型号屏幕尺寸和 USB 架构可能不同。
- 装了 Python 3.10 以上的 Mac。画图用 Pillow，`install.sh` 会顺手装上。

## 安装

1. Mac：`sh install.sh`
2. Kindle 插上 Mac，把 `device/` 里的 `panel.sh`、`riki.conf`、`riki-usb.conf` 拷到 Kindle 盘根目录的 `riki/` 文件夹，把 `device/RIKI.sh` 拷到 `documents/`。
3. 弹出 Kindle（线不用拔），在主页点 `RIKI`。

Mac 第一次可能会问要不要允许 python3 控制 iTerm，点允许（用来读标签页顺序）；不允许也能用，只是顺序不对。

之后开机自动进面板。更新 Kindle 端：`sh device/install.sh`。

## 装之前要知道

- **开机后就是面板，看不到 Kindle 原来的主页**，插上电脑也不再是 U 盘。
- 想看书：`python3 device/ksh.py 'setsid sh /var/local/riki/panel.sh book </dev/null >/dev/null 2>&1 &'`，重启回到面板。
- 彻底卸载：`python3 device/ksh.py 'mntroot rw; rm /etc/upstart/riki.conf /etc/upstart/riki-usb.conf; mntroot ro; reboot'`，Mac 端 `sh install.sh uninstall`。
- Kindle 会在 USB 网口上开一个**没有密码的 root telnet**，只监听 USB 那个地址，但插到谁的电脑上谁就能进。
- 插着电时，电量到 80% 就停充，掉到 75% 再充，免得常年满电把电池撑鼓。停充时整机仍用 USB 供电。这是直接写充电芯片的开关，只在 PW3 上试过。
- 面板启动时会关掉 Kindle 的 Wi-Fi 和用不到的系统程序（只关不删，切到看书时开回来）。
- 拔了线：背光关掉，10 分钟后休眠，画面停在小龙；插回来自己醒、恢复背光。
- 面板在系统主页出来之前就接管屏幕，所以越狱自带的 `emergency.sh` 救援脚本开机时不会运行。
- 不要在越狱的 Kindle 上恢复出厂设置，越狱会没。
- Kindle 没插（60 秒没来取图）时不画图。`panel.py` 自己占的内存超过 200MB 会写在监控台左边。
- 会话记录是 Claude Code 的内部格式，它升级后面板可能要跟着改。

## 改样子

改 `draw.py`。`python3 draw.py 某个目录` 会把各种情况各画一张样图，对着看；改完重跑 `sh install.sh` 生效。

## 许可

代码 MIT。`px.woff2` 是[缝合像素字体](https://github.com/TakWolf/fusion-pixel-font)用 SIL OFL 1.1，见 `licenses/`。

和 Amazon、Anthropic 没有关系。
