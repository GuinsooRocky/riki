#!/usr/bin/env python3
"""Mac 端：读 Claude Code 会话状态 → 用 draw.py 画成图 → 只在 USB 网口上给 Kindle 取。

panel.py           常驻
panel.py --once D  只渲一次，图放到目录 D（不需要 Kindle）
"""
import ctypes, functools, glob, hashlib, http.server, json, os, re, subprocess, sys, threading, time
import draw

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.expanduser('~')
ADDR = ('192.168.15.201', 8015)
KINDLE = '192.168.15.244'
STUCK_MIN = 10      # 忙着、手上没活、这么久没新动静 → 可能卡住
KID_QUIET_MIN = 15  # 子 agent 这么久没动静就不算在跑
DONE_KEEP_H = 3     # 停下来超过这么久就不再列
DONE_STAY_MIN = 10  # 全都完成了，也先留这么久再变小龙
LOCK_MIN = 3        # Mac 锁屏这么久就进屏保；点一下屏保能看这么久面板
CALM_SEC = 120      # 平时多久刷一次屏（墨水屏刷新次数有限）；会话状态变了不等，马上刷
AWAY_SEC = 60       # Kindle 这么久没来取（它平时 8 秒取一次）就当没插，不画图
state = {'v': '', 'png': b'', 'off': b'', 'ok': 0, 'kindle': -AWAY_SEC}     # ok、kindle 用 time.monotonic()：Mac 睡着的时间不算
ctl = [True]        # 在控制台（不看会话、不重画）还是监控台。刚开机、刚插上 USB 都先是控制台
warn = ['']         # 自己占的内存超过 200MB 就写到屏上
cards = {}          # 画面版本 → [[按钮名, 左, 上, 右, 下]]，点 Kindle 时用来认是哪个按钮


def tail_events(path, size=300_000, side=False):
    n = os.path.getsize(path)
    while True:
        with open(path, 'rb') as f:
            f.seek(max(0, n - size))
            lines = f.read().split(b'\n')
        out = []
        for l in lines[1 if n > size else 0:]:
            try:
                d = json.loads(l)
            except ValueError:
                continue
            if d.get('type') in ('assistant', 'user') and (side or not d.get('isSidechain')):
                out.append(d)
        if out or n <= size or size > 20_000_000: return out
        size *= 8   # 末尾是一条超长的记录，往前多读一段


def step(name, i):
    base = os.path.basename(i.get('file_path') or '')
    if name in ('Edit', 'Write', 'NotebookEdit'): return f'改 {base}'
    if name == 'Read': return f'读 {base}'
    if name == 'Bash':
        if i.get('description'): return i['description']
        # 去掉开头的 cd、变量赋值和注释，只留真正在跑的那条
        cmd = re.sub(r'^\s*(#.*\n\s*|(cd\s+|\w+=)\S+\s*(&&|;|\n)\s*)*', '', i.get('command') or '')
        return '跑 ' + re.split(r'\n|;|&&|\|', cmd)[0].strip()[:60]
    if name in ('WebSearch', 'WebFetch'): return '查资料'
    if name in ('Agent', 'Task'): return '派活：' + (i.get('description') or '')
    if name == 'Yield': return '等后台任务'
    if name == 'Skill': return '用 ' + (i.get('skill') or '')
    if 'chrome' in name: return '操作浏览器'
    return name.split('__')[-1]


def plain(text):
    text = re.sub(r'```.*?```', '', text, flags=re.S)
    lines = [re.sub(r'^(?:[#>\-\s]|\d+\.\s)+|[*`]', '', l).strip() for l in text.split('\n')]
    return [l for l in lines if l]


def first_line(text):
    return (plain(text) or [''])[0]


def asking(text):
    """最后三行里在问用户的那一句；没在问返回空。引用块是替用户起草、发给别人的话，不算。"""
    text = re.sub(r'^\s*>.*$', '', text, flags=re.M)
    for l in reversed(plain(text)[-3:]):
        for part in reversed(re.findall(r'[^。！？?!]*[。！？?!]?', l)):
            if re.search(r'[？?]$', part): return part.strip()
    return ''


def running_kids(session_jsonl, now):
    """还在跑的子 agent 个数：近期有动静，且最后一条不是收尾、报错或被打断。"""
    n = 0
    for f in glob.glob(session_jsonl[:-6] + '/subagents/**/agent-*.jsonl', recursive=True):
        try:
            if now - os.path.getmtime(f) > KID_QUIET_MIN * 60: continue
            ev = tail_events(f, 200_000, side=True)
        except OSError:
            continue
        if not ev: continue
        m = ev[-1].get('message') or {}
        n += not (m.get('stop_reason') == 'end_turn' or ev[-1].get('isApiErrorMessage')
                  or '[Request interrupted' in json.dumps(m.get('content'))[:200])
    return n


def read_session(s, now):
    """返回 {st,name,text,min}；不该列出来的返回 None。text 只有等你、出错才有，别的状态屏上不写。"""
    name = s.get('name') or os.path.basename(s.get('cwd', '')) or '会话'
    since = (s.get('statusUpdatedAt') or s.get('updatedAt') or 0) / 1000
    st, mtime, kids = s.get('status'), since, 0
    said, tool, opened, failed = '', '', {}, False   # opened：发出去还没返回的工具
    p = glob.glob(f"{HOME}/.claude/projects/*/{s['sessionId']}.jsonl")
    if p:
        mtime = os.path.getmtime(p[0])
        kids = running_kids(p[0], now)
        for d in tail_events(p[0]):
            c = (d.get('message') or {}).get('content')
            blocks = [{'type': 'text', 'text': c}] if isinstance(c, str) else c or []
            head = str(blocks[0].get('text') or '') if blocks else ''
            if d.get('isCompactSummary') or head.startswith(('<command-name>', '<local-command-', '<bash-')) and '/clear<' not in head:
                continue    # /model、/compact 这类本地命令不算新一轮
            if d['type'] == 'user' and not d.get('isMeta') and not any(b.get('type') == 'tool_result' for b in blocks):
                said, tool, opened = '', '', {}     # 新一轮，上一轮的动作作废
            failed = bool(d.get('isApiErrorMessage'))
            for b in blocks:
                if b.get('type') == 'text' and d['type'] == 'assistant':
                    said = b['text']
                elif b.get('type') == 'tool_use':
                    opened[b['id']] = b
                    tool = step(b['name'], b.get('input') or {})
                elif b.get('type') == 'tool_result':
                    opened.pop(b.get('tool_use_id'), None)
    row = lambda kind, text, t: {'st': kind, 'name': name, 'text': text, 'min': max(0, int((now - t) // 60)),
                                 'kids': kids, 'id': s['sessionId'], 'pid': s['pid']}
    first = next(iter(opened.values()), None)
    if first: tool = step(first['name'], first.get('input') or {})
    for b in opened.values():
        if b['name'] in ('AskUserQuestion', 'ExitPlanMode'):
            q = ((b.get('input') or {}).get('questions') or [{}])[0].get('question') or '方案写好了，等你点头'
            return row('wait', q, mtime)
    if st == 'waiting':
        return row('wait', tool or s.get('waitingFor') or '', since)
    if st == 'busy' or st is None and now - mtime < 60:
        t = (s.get('promptedAt') or since * 1000) / 1000
        quiet = int((now - max(mtime, since)) // 60)
        return row('run' if quiet < STUCK_MIN or kids or first else 'stuck', '', t)
    if st is None or not said:      # 没登记状态又没在动，或刚开还没说过话
        return None
    old = now - since > DONE_KEEP_H * 3600
    # 话说完了：出错、在问你的先报，哪怕子 agent 或后台命令（shell）还没跑完
    if failed and not old: return row('err', first_line(said), since)
    q = asking(said)
    if q and not old: return row('wait', q, since)
    if kids or st == 'shell': return row('run', '', (s.get('promptedAt') or since * 1000) / 1000)
    return None if old else row('done', '', since)


@functools.lru_cache(200)
def in_paseo(pid, born):
    """往上查是谁启动的，查到 Paseo 就算。这个不会变，每个会话只查一次；born 用来认进程号有没有换人。"""
    while pid not in ('', '0'):
        pid, _, name = subprocess.run(['ps', '-o', 'ppid=,comm=', '-p', pid], capture_output=True, text=True).stdout.strip().partition(' ')
        if os.path.basename(name.strip()).startswith('Paseo'): return True
    return False


def collect():
    now, all_, out = time.time(), [], []
    for f in glob.glob(f'{HOME}/.claude/sessions/*.json'):
        try:
            all_.append(json.load(open(f)))
        except (OSError, ValueError):
            continue    # 文件正写到一半，下一轮再读
    pids = ','.join(str(s['pid']) for s in all_ if s.get('pid'))
    ps = subprocess.run(['ps', '-o', 'pid=,tty=,lstart=', '-p', pids], capture_output=True, text=True,
                        env={**os.environ, 'TZ': 'UTC', 'LC_ALL': 'C'}).stdout if pids else ''
    alive = {l.split()[0]: l.split()[1:] for l in ps.split('\n') if l.strip()}
    for s in all_:
        tty, *born = alive.get(str(s.get('pid'))) or ['']
        # 进程没了，或者进程号已经被别的程序占了
        if not born or s.get('procStart') and s['procStart'].split() != born: continue
        try:
            r = read_session(s, now)
        except Exception as e:      # 一个会话的记录古怪，只跳过它
            complain(f"跳过会话 {s.get('name')}：{e!r}")
            continue
        if r: out.append({**r, 'tty': tty, 'paseo': in_paseo(str(s['pid']), ' '.join(born))})
    return out


said_before = set()


def complain(msg):
    """同一句只记一次，免得每 5 秒刷一行日志。"""
    if msg not in said_before: print(time.strftime('%m-%d %T'), msg, flush=True)
    said_before.add(msg)


tabs = []           # iTerm 里各标签页的 tty，按窗口里的顺序：从上到下，分屏从左到右


def in_tab_order(rows):
    try: r = subprocess.run(['osascript', '-e', '''if application "iTerm2" is not running then return ""
tell application "iTerm2"
set o to ""
repeat with w in windows
repeat with t in tabs of w
repeat with s in sessions of t
set o to o & (id of w) & " " & (tty of s) & linefeed
end repeat
end repeat
end repeat
return o
end tell'''], capture_output=True, text=True, timeout=5)
    except subprocess.TimeoutExpired: r = None      # 读不到就沿用上次的顺序，别耽误出图
    if r is None: print(time.strftime('%T'), '读 iTerm 标签页顺序超时', flush=True)
    elif r.returncode: print(time.strftime('%T'), '读不到 iTerm 标签页顺序', r.stderr.strip(), flush=True)
    else: tabs[:] = [l.split('/')[-1] for l in sorted(r.stdout.split('\n'), key=lambda l: int((l.split() or [0])[0])) if l]
    return sorted(rows, key=lambda r: (tabs.index(r['tty']) if r['tty'] in tabs else 99, r['id']))


music = {'on': None}  # 正在放=True，停着=False，读不到=None（按停着显示）
wake = threading.Event()    # 按了播放键就叫醒主循环，不等下一个 5 秒


def playing():
    """Mac 上现在有没有在放。只有系统自带的程序读得到，所以借 osascript。"""
    try:
        r = subprocess.run(['osascript', '-l', 'JavaScript', '-e', """ObjC.import('Foundation');
$.NSBundle.bundleWithPath('/System/Library/PrivateFrameworks/MediaRemote.framework/').load;
'' + $.NSClassFromString('MRNowPlayingRequest').localIsPlaying"""], capture_output=True, text=True, timeout=3)
    except subprocess.TimeoutExpired: return music['on']
    return {'true': True, 'false': False}.get(r.stdout.strip())


lock = {'since': 0}  # 从什么时候开始算锁屏；点屏保会重新计时；0=没锁


def locked():
    out = subprocess.run(['ioreg', '-n', 'Root', '-d1'], capture_output=True, text=True).stdout
    return '"IOConsoleLocked" = Yes' in out


def saver():
    """该不该显示屏保。"""
    if not locked(): lock['since'] = 0
    elif not lock['since']: lock['since'] = time.time()
    return bool(lock['since']) and time.time() - lock['since'] >= LOCK_MIN * 60


def tapped(id):
    """点中了 Kindle 上的一块。返回有没有用。"""
    if id == 'saver':
        if lock['since']: lock['since'] = time.time()
        wake.set()
    elif id in ('desk', 'watch'):    # 认准去哪个台，连点两下也不会又切回来
        ctl[0] = id == 'desk'
        wake.set()
    elif locked(): return False     # 锁屏时可以切台，别的按钮不管用
    else:
        # 墨水屏反应慢，容易以为没点上再点一下：同一个按钮上一下还没办完、或刚办完半秒内，不收
        if time.time() < busy.get(id, 0): return False
        busy[id] = time.time() + 15
        threading.Thread(target=press, args=(id,), daemon=True).start()
    return True

busy = {}   # 按钮 → 这个时刻之前再点不收


PIC = f'{HERE}/saver.png'     # 自己的图，放了就代替小龙；不进仓库


def looks():
    """自己的图变了，画面就要重画。"""
    return os.path.exists(PIC) and os.path.getmtime(PIC)


def page(rows, off=False, saver=False):
    """要画的内容。全都完成有一会儿了 → 小龙。时间日期都不上屏：内容没变就不用重画。"""
    if off or saver or all(r['st'] == 'done' and r['min'] >= DONE_STAY_MIN for r in rows): rows = []
    return {'rows': [{k: r[k] for k in ('st', 'name', 'text', 'min', 'kids', 'paseo')} for r in rows], 'off': off, 'lock': saver,
            'warn': warn[0], 'playing': None if saver else music['on']}


def footprint(pid):
    """进程真实占用的内存（字节），共用的部分不重复算。"""
    buf = (ctypes.c_uint64 * 40)()
    ok = ctypes.CDLL('/usr/lib/libproc.dylib').proc_pid_rusage(pid, 2, ctypes.byref(buf)) == 0
    return buf[9] if ok else 0


def shoot(scene):
    """返回 (图, 每张卡的位置)。"""
    out = draw.render(pic=PIC if os.path.exists(PIC) else None, **scene)
    me = footprint(os.getpid()) // 1_000_000
    if me > 200 and not warn[0]: print(time.strftime('%m-%d %T'), f'面板占 {me}MB', flush=True)
    warn[0] = f'面板占 {me}MB' if me > 200 else ''
    return out


APPS = {'wechat': 'com.tencent.xinWeChat', 'music': 'com.netease.163music', 'feishu': 'com.electron.lark', 'paseo': 'sh.paseo.desktop', 'lich': 'com.lengmo.lich'}

MEDIA = {'play': 2, 'next': 4, 'prev': 5}      # 等于按键盘上的播放/暂停、下一首、上一首键
VOLUME = {'quiet': -6, 'loud': 6}   # 音量每次加减多少，满格 100


def press(key):
    """按钮。App：不在前面就调出来，已经在前面就收起。播放、切歌见 MEDIA。"""
    if key in VOLUME:
        subprocess.run(['osascript', '-e', f'set volume output volume (output volume of (get volume settings)) + ({VOLUME[key]})'], timeout=10)
    elif key == 'snip': subprocess.run(['/Applications/Snipaste.app/Contents/MacOS/Snipaste', 'snip'], timeout=10)
    elif key in MEDIA and subprocess.run(['pgrep', '-f', 'NeteaseMusic.app/Contents/MacOS'], stdout=subprocess.DEVNULL).returncode:
        subprocess.run(['open', '-b', APPS['music']])   # 网易云没开时，播放键会把苹果的「音乐」叫出来，所以先开网易云
    elif key in MEDIA:
        ctypes.CDLL('/System/Library/PrivateFrameworks/MediaRemote.framework/MediaRemote').MRMediaRemoteSendCommand(MEDIA[key], None)
        want = key != 'play' or not music['on']
        for _ in range(10):     # 等播放器真的停下或放起来（换歌要加载一两秒），再去出图
            if ctl[0]: break    # 控制台不显示放没放
            time.sleep(0.3)
            if playing() == want: break
        wake.set()
    else:
        app = APPS[key]
        r = subprocess.run(['osascript', '-l', 'JavaScript', '-e', f"""ObjC.import('AppKit');
var all = $.NSWorkspace.sharedWorkspace.runningApplications.js, a = all.find(a => a.bundleIdentifier.js == '{app}');
var dev = a ? null : all.find(a => a.localizedName.js == '{key}' && a.activationPolicy == 0);
a = a || dev;
a && a.active ? (a.hide, 'done') : dev ? dev.processIdentifier : ''"""], capture_output=True, text=True, timeout=10)
        if r.stdout.strip().isdigit():      # 没打包的开发版没有包名，open 叫不动，按进程号调到前面
            front, psn = ctypes.CDLL('/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices'), (ctypes.c_uint32 * 2)()
            front.GetProcessForPID(int(r.stdout), psn)
            front.SetFrontProcessWithOptions(psn, 0)
        elif 'done' not in r.stdout: subprocess.run(['open', '-b', app])
    busy[key] = 0 if key in VOLUME else time.time() + 0.5   # 音量要能连着点
    print(time.strftime('%T'), '按了', key, flush=True)


class H(http.server.BaseHTTPRequestHandler):
    timeout = 10

    def do_GET(self):
        # 只给 Kindle 和本机；核 Host 防恶意网页借域名绕进来读屏幕内容
        if self.client_address[0] not in (KINDLE, ADDR[0]) or self.headers.get('Host') != f'{ADDR[0]}:{ADDR[1]}':
            return self.send_error(403)
        if self.client_address[0] == KINDLE:
            if time.monotonic() - state['kindle'] > AWAY_SEC:     # 刚插上：先是控制台，马上换
                ctl[0] = True
                wake.set()
            state['kindle'] = time.monotonic()
        m = re.fullmatch(r'/tap/(\w+)/(\d+)/(\d+)', self.path)
        hit = m and next((c for c in cards.get(m[1], []) if c[1] <= int(m[2]) <= c[3] and c[2] <= int(m[3]) <= c[4]), None)
        hit = hit and tapped(hit[0])
        # 太久没成功出图就不报版本号，让 Kindle 自己切到睡着的小龙，别停在旧时间上
        v = state['v'] if time.monotonic() - state['ok'] < 180 else ''
        body = {'/v': v.encode(), '/p.png': state['png'], '/off.png': state['off']}.get(self.path)
        if self.path in ('/panel.sh', '/riki.conf', '/riki-usb.conf'):
            body = open(f'{HERE}/device{self.path}', 'rb').read()
        if hit: body = b'ok'
        self.send_response(200 if body else 404)
        self.send_header('Content-Length', str(len(body or b'')))
        self.end_headers()
        self.wfile.write(body or b'')

    def log_message(self, *a): pass


def serve():
    while True:     # 网口随插拔出现/消失，绑不上就等
        try:
            http.server.ThreadingHTTPServer(ADDR, H).serve_forever(None)    # 没人来取就一直睡，不用半秒醒一次
        except OSError:
            time.sleep(3)


def show(key, png, pos):
    """换成这张给 Kindle 取。"""
    cards.pop(key, None)
    cards[key] = pos
    for old in list(cards)[:-20]: del cards[old]
    state['png'], state['v'] = png, key


def main():
    desk = draw.pad()       # 控制台是固定的一张，只画这一次
    desk = hashlib.md5(desk[0]).hexdigest(), *desk
    show(*desk)
    off = looks()
    state['off'] = shoot(page([], off=True))[0]
    state['ok'] = time.monotonic()
    threading.Thread(target=serve, daemon=True).start()
    seen = None
    while True:
        if time.monotonic() - state['kindle'] > AWAY_SEC:   # 没有 Kindle 来取，画了也没人看：一直睡到它来
            wake.wait()
            wake.clear()
            state['ok'] = time.monotonic()
            continue
        rest = False
        try:
            rest = saver()      # 两个台锁屏久了都进屏保；解锁后 ctl 没变，自然回到原来那台
            if ctl[0] and not rest:
                if state['v'] != desk[0]: show(*desk)
                seen = None
            else:
                rows, music['on'] = ([], None) if rest else (collect(), playing())
                # 这些变了就马上刷：进出屏保、放没放音乐、会话增减、状态、等你/出错的内容、自己的图；其余（过了几分钟、几个子 agent）等下一个 2 分钟
                now = (int(time.time() // CALM_SEC), looks(), rest, music['on'],
                       sorted((r['id'], r['st'], r['text']) for r in rows))
                if now != seen:
                    scene = page(rows if rest else in_tab_order(rows), saver=rest)
                    key = hashlib.md5(json.dumps([scene, now[1]]).encode()).hexdigest()
                    if key != state['v']: show(key, *shoot(scene))
                    seen = now
            state['ok'] = time.monotonic()
            if off != looks():      # 断线画面，自己的图变了才重画
                state['off'] = shoot(page([], off=True))[0]
                off = looks()
        except Exception as e:      # 画失败了：保留上一张，继续跑
            print(time.strftime('%T'), repr(e), flush=True)
        wake.wait(30 if ctl[0] and not rest else 5)     # 控制台只看锁没锁屏，不用勤
        wake.clear()


if __name__ == '__main__':
    if sys.argv[1:2] == ['--once']:
        rows = collect()
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        open(f'{sys.argv[2]}/live.png', 'wb').write(shoot(page(rows))[0])
        open(f'{sys.argv[2]}/none.png', 'wb').write(shoot(page([]))[0])
        open(f'{sys.argv[2]}/off.png', 'wb').write(shoot(page([], off=True))[0])
    else:
        main()
