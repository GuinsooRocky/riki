#!/usr/bin/env python3
"""Mac 端：读 Claude Code 会话状态 → 套 demo.html 的样子渲成图 → 只在 USB 网口上给 Kindle 取。

panel.py           常驻
panel.py --once D  只渲一次，图放到目录 D（不需要 Kindle）
"""
import ctypes, datetime, glob, hashlib, http.server, json, os, re, subprocess, sys, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.expanduser('~')
CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
ADDR = ('192.168.15.201', 8015)
STUCK_MIN = 10      # 忙着、手上没活、这么久没新动静 → 可能卡住
KID_QUIET_MIN = 15  # 子 agent 这么久没动静就不算在跑
DONE_KEEP_H = 3     # 停下来超过这么久就不再列
DONE_STAY_MIN = 10  # 全都完成了，也先留这么久再变睡猫时钟
CALM_SEC = 120      # 平时多久刷一次屏（墨水屏刷新次数有限）；会话状态变了不等，马上刷
state = {'v': '', 'png': b'', 'off': b'', 'ok': 0}
MEM_WARN = 800      # 画一次图超过这么多 MB，或自己超过 200MB，就在屏上写出来
mem = {'peak': 0, 'n': 0, 'day': '', 'warn': ''}
cards = {}          # 画面版本 → [[会话号, 左, 上, 右, 下]]，点 Kindle 时用来认是哪张卡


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
    lines = [re.sub(r'^[#>\-\s\d.]+|[*`]', '', l).strip() for l in text.split('\n')]
    return [l for l in lines if l]


def first_line(text):
    return (plain(text) or [''])[0]


def asking(text):
    """最后三行里在问用户的那一句；没在问返回空。"""
    for l in reversed(plain(text)[-3:]):
        for part in reversed(re.findall(r'[^。！？?!]*[。！？?!]?', l)):
            if re.search(r'[？?]$', part): return part.strip()
    return ''


def running_kids(session_jsonl, now):
    """还在跑的子 agent 个数：近期有动静，且最后一条不是收尾的话。"""
    n = 0
    for f in glob.glob(session_jsonl[:-6] + '/subagents/agent-*.jsonl'):
        try:
            if now - os.path.getmtime(f) > KID_QUIET_MIN * 60: continue
            ev = tail_events(f, 200_000, side=True)
        except OSError:
            continue
        m = ev[-1].get('message') or {} if ev else {}
        n += not (m.get('role') == 'assistant' and m.get('stop_reason') == 'end_turn')
    return n


def read_session(s, now):
    """返回 {st,name,text,min}；不该列出来的返回 None。"""
    try:
        os.kill(s['pid'], 0)
    except OSError:
        return None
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
            return row('wait', '问你：' + q, mtime)
    if st == 'waiting':
        return row('wait', '要你确认：' + (tool or s.get('waitingFor') or ''), since)
    if st in ('busy', 'shell') or st is None and now - mtime < 60:
        t = (s.get('promptedAt') or since * 1000) / 1000
        quiet = int((now - max(mtime, since)) // 60)
        if st == 'shell': return row('run', first_line(said), t)
        if quiet < STUCK_MIN or kids: return row('run', tool or '正在想', t)
        if first: return row('run', f'{tool}，已 {quiet} min', t)
        return row('stuck', f'{quiet} min 没动静', t)
    if st is None or not said:      # 没登记状态又没在动，或刚开还没说过话
        return None
    if kids:    # 话说完了，但派出去的还没回来
        return row('run', first_line(said), (s.get('promptedAt') or since * 1000) / 1000)
    if now - since > DONE_KEEP_H * 3600:
        return None
    if failed: return row('err', first_line(said), since)
    q = asking(said)
    return row('wait', '问你：' + q, since) if q else row('done', first_line(said), since)


def collect():
    now, out = time.time(), []
    for f in glob.glob(f'{HOME}/.claude/sessions/*.json'):
        try:
            r = read_session(json.load(open(f)), now)
        except (OSError, ValueError, KeyError):
            continue    # 文件正写到一半，下一轮再读
        if r:
            r['tty'] = subprocess.run(['ps', '-o', 'tty=', '-p', str(r['pid'])], capture_output=True, text=True).stdout.strip()
            out.append(r)
    return out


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


def page(rows, off=False):
    """拿 demo.html 当模板，把示例数据换成真的。全都完成有一会儿了 → 睡猫时钟。"""
    h = open(f'{HERE}/demo.html', encoding='utf8').read()
    d = datetime.datetime.now()
    if off or all(r['st'] == 'done' and r['min'] >= DONE_STAY_MIN for r in rows): rows = []
    data = [{k: r[k] for k in ('st', 'name', 'text', 'min', 'kids', 'id')} for r in rows]
    js = json.dumps([{'cap': '', 'list': data, 'off': off, 'warn': mem['warn']}], ensure_ascii=False).replace('</', '<\\/')
    h, n = re.subn(r'const SCENES=\[.*?\}\];', lambda m: f'const SCENES={js};', h, count=1, flags=re.S)
    if n != 1: raise ValueError('demo.html 里找不到 SCENES 示例数据')
    # 断线画面的时间日期留空，由 Kindle 自己填
    h = re.sub(r'13:20', '&nbsp;' if off else d.strftime('%H:%M'), h)
    h = re.sub(r'\d+ 月 \d+ 日 周.', '&nbsp;' if off else
               f'{d.month} 月 {d.day} 日 周{"一二三四五六日"[d.weekday()]}', h)
    return h.replace('</style>', 'figure.on{position:fixed;left:0;top:0;margin:0}</style>', 1)


def footprint(pid):
    """进程真实占用的内存（字节），共用的部分不重复算。"""
    buf = (ctypes.c_uint64 * 40)()
    ok = ctypes.CDLL('/usr/lib/libproc.dylib').proc_pid_rusage(pid, 2, ctypes.byref(buf)) == 0
    return buf[9] if ok else 0


def children(mark):
    out = subprocess.run(['pgrep', '-f', mark], capture_output=True, text=True).stdout
    return [int(p) for p in out.split()]


def watch_memory(mark, done):
    """画图期间盯着 Chrome 占多少；画完还没退的直接结束掉。每天往日志记一行，超了就上屏。"""
    peak = 0
    while not done.wait(0.1):
        peak = max(peak, sum(footprint(p) for p in children(mark)) // 1_000_000)
    time.sleep(2)
    left = children(mark)
    for p in left:
        try: os.kill(p, 9)
        except OSError: pass
    me, day = footprint(os.getpid()) // 1_000_000, time.strftime('%m-%d')
    if day != mem['day']:
        if mem['day']: print(mem['day'], f"画图 {mem['n']} 次，单次最高 {mem['peak']}MB", flush=True)
        mem.update(day=day, peak=0, n=0)
    mem['n'] += 1
    mem['peak'] = max(mem['peak'], peak)
    mem['warn'] = f'画图占 {peak}MB' if peak > MEM_WARN else f'面板占 {me}MB' if me > 200 else ''
    if mem['warn'] or left: print(time.strftime('%m-%d %T'), mem['warn'], f'没退干净 {len(left)} 个，已结束' if left else '', flush=True)


def shoot(html):
    """返回 (图, 每张卡的位置)。位置由页面用 console.log 报出来。"""
    with tempfile.TemporaryDirectory() as t:
        open(f'{t}/p.html', 'w', encoding='utf8').write(html)
        done = threading.Event()
        threading.Thread(target=watch_memory, args=(f'{t}/u', done), daemon=True).start()
        try: r = subprocess.run([CHROME, '--enable-logging=stderr', '--headless=new', '--disable-gpu', '--hide-scrollbars', '--no-first-run', '--use-mock-keychain', '--password-store=basic',
                        f'--user-data-dir={t}/u', '--force-device-scale-factor=3', '--window-size=357,482',
                        '--virtual-time-budget=1000', f'--screenshot={t}/p.png', f'file://{t}/p.html?shot=0'],
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=25)
        finally: done.set()
        m = re.search(rb'riki-cards:(\[.*?\])!', r.stderr)
        return open(f'{t}/p.png', 'rb').read(), json.loads(m[1]) if m else []


def reveal(sid):
    """把这个会话的 iTerm 标签页切到前面。"""
    for f in glob.glob(f'{HOME}/.claude/sessions/*.json'):
        try:
            s = json.load(open(f))
        except (OSError, ValueError):
            continue
        if s.get('sessionId') != sid: continue
        env = subprocess.run(['ps', 'eww', '-o', 'command=', '-p', str(s['pid'])], capture_output=True, text=True).stdout
        m = re.search(r'\bITERM_SESSION_ID=([\w:-]+)', env)
        if m: subprocess.run(['open', f'iterm2:reveal?sessionid={m[1]}'])
        print(time.strftime('%T'), '点了', s.get('name'), '→', m[1] if m else '不在 iTerm 里', flush=True)


APPS = {'wechat': 'com.tencent.xinWeChat', 'music': 'com.netease.163music', 'lark': 'com.electron.lark'}


def press(key):
    """底部按钮。App：不在前面就调出来，已经在前面就收起。播放/暂停：等于按键盘上的播放键。"""
    if key == 'play' and subprocess.run(['pgrep', '-f', 'NeteaseMusic.app/Contents/MacOS'], stdout=subprocess.DEVNULL).returncode:
        subprocess.run(['open', '-b', APPS['music']])   # 网易云没开时，播放键会把苹果的「音乐」叫出来，所以先开网易云
    elif key == 'play':
        ctypes.CDLL('/System/Library/PrivateFrameworks/MediaRemote.framework/MediaRemote').MRMediaRemoteSendCommand(2, None)
    else:
        app = APPS[key]
        r = subprocess.run(['osascript', '-l', 'JavaScript', '-e', f"""ObjC.import('AppKit');
var a = $.NSWorkspace.sharedWorkspace.frontmostApplication;
a.bundleIdentifier.js == '{app}' ? (a.hide, 'hidden') : ''"""], capture_output=True, text=True, timeout=10)
        if 'hidden' not in r.stdout: subprocess.run(['open', '-b', app])
    print(time.strftime('%T'), '按了', key, flush=True)


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        m = re.fullmatch(r'/tap/(\w+)/(\d+)/(\d+)', self.path)
        hit = m and next((c for c in cards.get(m[1], []) if c[1] <= int(m[2]) <= c[3] and c[2] <= int(m[3]) <= c[4]), None)
        if hit: threading.Thread(target=press if hit[0] in (*APPS, 'play') else reveal, args=(hit[0],), daemon=True).start()
        # 太久没成功出图就不报版本号，让 Kindle 自己切到睡猫，别停在旧时间上
        v = state['v'] if time.time() - state['ok'] < 180 else ''
        body = {'/v': v.encode(), '/p.png': state['png'], '/off.png': state['off'],
                '/t': str(int(time.time() + datetime.datetime.now().astimezone().utcoffset().total_seconds())).encode()}.get(self.path)
        if self.path in ('/panel.sh', '/riki.conf', '/riki-usb.conf', '/clock.ttf'):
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
            http.server.ThreadingHTTPServer(ADDR, H).serve_forever()
        except OSError:
            time.sleep(3)


LAST = os.path.join(tempfile.gettempdir(), 'riki-last')


def main():
    try:
        state['png'], state['off'] = open(LAST + '.png', 'rb').read(), open(LAST + '-off.png', 'rb').read()
        state['v'], state['ok'] = hashlib.md5(state['png']).hexdigest(), time.time()
    except OSError:
        pass
    threading.Thread(target=serve, daemon=True).start()
    last = seen = off = None
    while True:
        try:
            rows = collect()
            # 这些变了就马上刷：会话增减、状态、等你/出错/完成的内容、模板；其余（时间、正在跑什么）等下一个 2 分钟
            now = (int(time.time() // CALM_SEC), os.path.getmtime(f'{HERE}/demo.html'),
                   sorted((r['id'], r['st'], '' if r['st'] in ('run', 'stuck') else r['text']) for r in rows))
            if now != seen:
                html = page(in_tab_order(rows))
                key = hashlib.md5(html.encode()).hexdigest()
                if key != last:
                    png, pos = shoot(html)
                    cards[key] = pos
                    for old in list(cards)[:-20]: del cards[old]
                    state['png'], state['v'] = png, key
                    last = key
                    open(LAST + '.png', 'wb').write(png)
                seen = now
            state['ok'] = time.time()
            if off != now[1]:   # 断线画面，模板变了才重画
                state['off'] = shoot(page([], off=True))[0]
                open(LAST + '-off.png', 'wb').write(state['off'])
                off = now[1]
        except Exception as e:      # 模板改坏或渲染失败：保留上一张，继续跑
            print(time.strftime('%T'), repr(e), flush=True)
        time.sleep(5)


if __name__ == '__main__':
    if sys.argv[1:2] == ['--once']:
        rows = collect()
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        open(f'{sys.argv[2]}/live.png', 'wb').write(shoot(page(rows))[0])
        open(f'{sys.argv[2]}/none.png', 'wb').write(shoot(page([]))[0])
        open(f'{sys.argv[2]}/off.png', 'wb').write(shoot(page([], off=True))[0])
    else:
        main()
