"""把会话状态直接画成 Kindle 用的图，不经过浏览器。
屏幕按 Paperwhite 3 的 1072×1448 画；下面的尺寸都按「格」写，1 格 = 3 个真实像素。

draw.py D  把各种情况的样图画到目录 D，改样子时对着看
"""
import io, math, os, re, sys
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

HERE = os.path.dirname(os.path.abspath(__file__))
U = 3
W, H = 357, 482
KEYS = ['wechat', 'music', 'play', 'next']
# 控制台（横屏 482×357）：左边 App 大块，右边一条音乐遥控。按钮名、图标放大几倍、左、上、宽、高
PAD = [('wechat', 3, 8, 8, 168, 196), ('feishu', 3, 181, 8, 168, 196),
       ('music', 2, 8, 209, 81, 140), ('paseo', 2, 94, 209, 82, 140), ('snip', 2, 181, 209, 82, 140), ('lich', 2, 268, 209, 81, 140),
       ('prev', 2, 354, 8, 58, 96), ('next', 2, 417, 8, 57, 96), ('quiet', 2, 354, 109, 58, 95), ('loud', 2, 417, 109, 57, 95),
       ('play', 2, 354, 209, 120, 140)]
NOTCH = 129, 0, 99, 53      # 微信、飞书中间让出来放「监控台」的缺口：左、上、宽、高
ORDER = {'wait': 0, 'err': 0, 'done': 1, 'stuck': 2, 'run': 3}
NO_START = '，。！？、；：）」』】》…,.!?;:)'      # 这些标点不放行首
fonts = {}


def px(v):
    return math.floor(v * U + .5)


def font(size):
    if size not in fonts: fonts[size] = ImageFont.truetype(f'{HERE}/px.woff2', size * U)
    return fonts[size]


def width(s, size=14):
    return font(size).getlength(s) / U


def text(d, x, top, s, fill, size=14, line=18, anchor='l'):
    """在一行（高 line 格）里竖着居中写字。anchor：l 左对齐、m 居中、r 右对齐。"""
    up, down = font(size).getmetrics()
    d.text((px(x), math.floor(top * U + (line * U - up - down) / 2 + up + .5)), s, font=font(size), fill=fill, anchor=anchor + 's')


def fit(s, w, size=14):
    """一行放不下就截短加省略号。"""
    if width(s, size) <= w: return s
    while s and width(s + '…', size) > w: s = s[:-1]
    return s + '…'


def wrap(s, w):
    """按宽度折行：汉字逐字断，英文单词不拆。"""
    lines, cur = [], []
    for t in re.findall(r'[!-~]+|.', s.replace('\n', ' ')):
        if cur and t != ' ' and width(''.join(cur) + t) > w:
            carry = [cur.pop()] if t in NO_START and len(cur) > 1 else []
            lines.append(''.join(cur).rstrip())
            cur = carry
        if cur or t != ' ': cur.append(t)
    return lines + [''.join(cur)]


def grid(f, n):
    return [''.join('#' if f(x, y) else '.' for x in range(n)) for y in range(n)]


def hollow(f):   # 28×28 格的空心线条，线和字一样粗
    return grid(lambda x, y: f(x, y) and not (f(x - 1, y) and f(x + 1, y) and f(x, y - 1) and f(x, y + 1)), 28)


def jr(v): return math.floor(v + .5)
def tri(x, y, l): return 5 <= y <= 23 and l <= x <= l + jr(min(y - 5, 23 - y) * 1.6)
def bar(x, y, l, w): return 5 <= y <= 23 and l <= x < l + w
def oval(x, y, cx, cy, rx, ry): return ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1


def pen(*lines):   # 28×28 格，用一格粗的线连起来
    im = Image.new('1', (28, 28))
    for l in lines: ImageDraw.Draw(im).line(l, fill=1)
    return grid(lambda x, y: im.getpixel((x, y)), 28)


HORN = [(4, 11), (8, 11), (13, 6), (13, 22), (8, 17), (4, 17), (4, 11)]
def skip(x, y): return 7 <= y <= 21 and (5 <= x <= 5 + jr(min(y - 7, 21 - y) * 1.6) or 19 <= x <= 22)     # 下一首，窄一点，放大两倍用


# 状态图标 14×14 格；按钮 28×28 格：对话气泡、音符、播放、暂停、下一首、上一首、播放/暂停、音量小大、纸飞机、终端、截图
ICON = {
    'wait': ['.############.', '##############', '#####....#####', '####..##..####', '########..####', '#######..#####', '######..######', '##############', '######..######', '##############', '.############.', '...####.......', '...###........', '...##.........'],
    'done': ['..............', '..............', '............##', '...........###', '..........###.', '.........###..', '##......###...', '###....###....', '.###..###.....', '..######......', '...####.......', '....##........', '..............', '..............'],
    'err': ['..............', '.##........##.', '.###......###.', '..###....###..', '...###..###...', '....######....', '.....####.....', '.....####.....', '....######....', '...###..###...', '..###....###..', '.###......###.', '.##........##.', '..............'],
    'stuck': ['.############.', '.############.', '..#........#..', '..#........#..', '..##.####.##..', '...##.##.##...', '....##..##....', '....##..##....', '...##.##.##...', '..##..##..##..', '..#..####..#..', '..#.######.#..', '.############.', '.############.'],
    # 干活中 = 缺一段的圆环
    'run': grid(lambda x, y: 4.5 < math.hypot(x - 6.5, y - 6.5) < 6.9 and not (x > 6 and y < 7), 14),
    'wechat': [''.join('#' if y in (12, 13) and x in (8, 9, 13, 14, 18, 19) else c for x, c in enumerate(r)) for y, r in enumerate(hollow(
        lambda x, y: 3 <= x <= 24 and 5 <= y <= 19 and min(x - 3, 24 - x) + min(y - 5, 19 - y) >= 3 or x >= 7 and 19 <= y <= 24 and x <= 12 - (y - 19)))],
    'music': hollow(lambda x, y: oval(x, y, 7.5, 21, 4, 3) or oval(x, y, 19.5, 19, 4, 3) or x == 11 and 6 <= y <= 21 or x == 23 and 4 <= y <= 19
                    or 11 <= x <= 23 and jr(6 - (x - 11) / 6) <= y <= jr(10 - (x - 11) / 6)),
    'play': hollow(lambda x, y: tri(x, y, 7)),
    'pause': hollow(lambda x, y: bar(x, y, 6, 6) or bar(x, y, 16, 6)),
    'next': hollow(lambda x, y: tri(x, y, 3) or bar(x, y, 21, 4)),
    'skip': hollow(skip),
    'prev': hollow(lambda x, y: skip(27 - x, y)),
    'both': hollow(lambda x, y: tri(x, y, 0) or bar(x, y, 18, 4) or bar(x, y, 24, 4)),
    'quiet': pen(HORN, [(17, 14), (23, 14)]),
    'loud': pen(HORN, [(17, 14), (23, 14)], [(20, 11), (20, 17)]),
    'feishu': pen([(3, 13), (25, 3), (17, 24), (12, 16), (3, 13)], [(12, 16), (25, 3)]),
    'paseo': pen([(4, 4), (23, 4), (25, 6), (25, 21), (23, 23), (4, 23), (2, 21), (2, 6), (4, 4)], [(7, 9), (11, 13), (7, 17)], [(14, 17), (20, 17)]),
    'lich': hollow(lambda x, y: 3 <= x <= 8 and 3 <= y <= 24 and (x, y) not in ((3, 3), (8, 3), (3, 24)) or 3 < x <= 24 and 19 <= y <= 24 and (x, y) not in ((24, 19), (24, 24))
                   or 12 <= x <= 24 and 4 <= y <= 7 and (x not in (12, 24) or 5 <= y <= 6) or 12 <= x <= 21 and 11 <= y <= 14 and (x not in (12, 21) or 12 <= y <= 13)),
    'snip': pen([(5, 3), (23, 3), (23, 24), (14, 17), (5, 24), (5, 3)], [(14, 3), (14, 17)], [(5, 11), (23, 11)]),
}


def icon(d, name, x, y, fill, k=1):
    x, y, u = px(x), px(y), U * k     # k = 放大几倍
    for j, r in enumerate(ICON[name]):
        for i, c in enumerate(r):
            if c == '#': d.rectangle((x + i * u, y + j * u, x + i * u + u - 1, y + j * u + u - 1), fill=fill)


def dragon():
    """睡着的小龙 Riki，114×76 格，一格 = 9 个真实像素。"""
    GW, GH = 114, 76
    g = [[0] * GW for _ in range(GH)]

    def p(x, y, v=1):
        if 0 <= y < GH and 0 <= x < GW: g[y][x] = v

    def el(cx, cy, rx, ry, v, bot=GH):
        for y in range(bot):
            for x in range(GW):
                if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= .985: p(x, y, v)

    def poly(a, v):
        for y in range(GH):
            for x in range(GW):
                c = 0
                for (x1, y1), (x2, y2) in zip(a, a[1:] + a[:1]):
                    if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1: c ^= 1
                if c: p(x, y, v)

    def stamp(x, y, rows, v=1, k=1):
        for j, r in enumerate(rows):
            for i, c in enumerate(r):
                if c == '#':
                    for a in range(k):
                        for b in range(k): p(x + i * k + a, y + j * k + b, v)

    # 月亮、星星、zz
    el(100, 11, 10, 10, 1); el(95.5, 8.5, 9, 9, 0)
    for x, y in [[6, 8], [50, 4], [78, 3], [5, 44], [88, 30]]: stamp(x, y, ['#'], 1, 2)
    stamp(4, 22, ['.#.', '###', '.#.'], 1, 2)
    stamp(66, 18, ['####', '..#.', '.#..', '####'], 1, 2); stamp(76, 5, ['#####', '...#.', '..#..', '.#...', '#####'], 1, 2)
    # 尾巴绕到身前翘起来，尖上一片叶子形
    el(92, 57, 15, 12, 1, 69); el(94, 53, 9.5, 8, 0); poly([[84, 40], [104, 40], [104, 52], [84, 50]], 0)
    poly([[103, 58], [107, 58], [108, 46], [103, 46]], 1); poly([[105, 31], [112, 41], [108, 48], [102, 48], [99, 40]], 1)
    # 背刺、身子
    for x, y in [[52, 40], [62, 37], [72, 38], [81, 43]]: poly([[x - 5, y + 8], [x + 1, y - 6], [x + 6, y + 8]], 1)
    el(66, 57, 25, 16, 1, 69)
    # 收着的小翅膀
    poly([[62, 47], [84, 50], [79, 54], [80, 59], [74, 58], [70, 63], [66, 57]], 0); poly([[65, 49], [80, 51.5], [76, 54], [77, 57], [73, 56], [70, 60], [67, 56]], 1)
    # 两只短圆角
    poly([[19, 42], [16, 30], [20, 27], [28, 36]], 1); el(18, 29, 2.6, 2.6, 1); poly([[39, 35], [45, 26], [49, 28], [48, 41]], 1); el(47, 27.5, 2.6, 2.6, 1)
    # 头和大鼻头：先描黑边，跟身子分开
    el(33, 49, 21, 15.5, 0, 69); el(33, 49, 19.5, 14, 1, 69)
    el(29, 60, 22.5, 10.5, 0, 69); el(29, 60, 21, 9, 1, 69)
    stamp(17, 47, ['#......#', '##....##', '.######.'], 0); stamp(39, 47, ['#......#', '##....##', '.######.'], 0)
    stamp(22, 56, ['##', '##'], 0); stamp(34, 56, ['##', '##'], 0); stamp(19, 63, ['#..................#', '##................##', '.##..............##.', '..################..'], 0)
    # 小爪子、垫子
    el(62, 67, 7, 4, 0, 69); el(62, 67.5, 5.6, 3, 1, 69); stamp(60, 66, ['#..#', '#..#', '#..#'], 0)
    for x in range(8, 106): p(x, 69); p(x, 70)
    for x in range(4, 110):
        for y in range(71, 75): p(x, y)
    for x in range(48, 66): p(x, 71, 0); p(x, 72, 0)
    im = Image.new('L', (GW * 9, GH * 9), 255)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, GW * 9 - 1, GH * 9 - 1), 36, fill=0)
    for y, r in enumerate(g):
        for x, v in enumerate(r):
            if v: d.rectangle((x * 9, y * 9, x * 9 + 8, y * 9 + 8), fill=255)
    return im


def squeeze(items, room):
    """items = [[想要的高度, 最矮]]。放不下就按比例压，压到最矮为止。"""
    size, free = [None] * len(items), set(range(len(items)))
    while free:
        over = sum(items[i][0] for i in free) + sum(s for s in size if s is not None) - room
        if over <= 0: break
        total = sum(items[i][0] for i in free)
        low = [i for i in free if items[i][0] - over * items[i][0] / total < items[i][1]]
        if not low:
            for i in free: size[i] = items[i][0] - over * items[i][0] / total
            free = set()
        for i in low:
            size[i] = items[i][1]
            free.discard(i)
    return [items[i][0] if s is None else s for i, s in enumerate(size)]


def card(d, x, top, h):
    st, mins = x['st'], f"{x['min']} min"
    if st in ORDER and ORDER[st] < 2:     # 大卡：等你、出错、完成。黑底白字，正文最多 2 行
        d.rectangle((px(8), px(top), px(349) - 1, px(top + h) - 1), fill=0)
        need = st != 'done'
        tw = 19 + width(mins) + (12 if need else 0)
        lines = x['lines'][:2 if h >= 74 else 1]
        if len(lines) < len(x['lines']): lines[-1] = fit(lines[-1] + '…', 313)
        y = top + (h - 22 - 18 * len(lines)) / 2
        text(d, 22, y, fit(x['name'], 305 - tw), 255)
        if need: d.rectangle((px(335 - tw), px(y), px(335) - 1, px(y + 18) - 1), fill=255)
        icon(d, st, 335 - tw + (6 if need else 0), y + 2, 0 if need else 255)
        text(d, 335 - (6 if need else 0), y, mins, 0 if need else 255, anchor='r')
        for i, l in enumerate(lines): text(d, 22, y + 22 + 18 * i, l, 255)
        return
    # 小卡：在跑、可能卡住（虚线框）。两行，各占一行不折
    box = px(8), px(top), px(349) - 1, px(top + h) - 1
    d.rectangle(box, outline=0, width=2 * U)
    if st == 'stuck':
        for a in range(8 + 6, 349, 10):
            for y0 in (top, top + h - 2): d.rectangle((px(a), px(y0), px(a + 4) - 1, px(y0 + 2) - 1), fill=255)
        for b in range(math.ceil(top) + 6, math.floor(top + h) - 4, 10):
            for x0 in (8, 347): d.rectangle((px(x0), px(b), px(x0 + 2) - 1, px(b + 4) - 1), fill=255)
    y, tw = top + (h - 36) / 2, 19 + width(mins)
    text(d, 20, y, fit(x['name'], 309 - tw), 0)
    icon(d, st, 337 - tw, y + 2, 0)
    text(d, 337, y, mins, 0, anchor='r')
    kids = f"{x['kids']} 个子 agent" if x.get('kids') else ''
    text(d, 20, y + 18, fit(x['text'], 309 - width(kids)), 0)
    text(d, 337, y + 18, kids, 0, anchor='r')


def group(d, name, st, rows, top, h):
    """会话太多时的一张汇总卡：几个、都是谁（两列三行）。"""
    dark = rows and st != 'run'
    ink, kids = 255 if dark else 0, sum(r.get('kids') or 0 for r in rows) if st == 'run' else 0
    box = px(8), px(top), px(349) - 1, px(top + h) - 1
    if dark: d.rectangle(box, fill=0)
    else: d.rectangle(box, outline=0, width=2 * U)
    y = top + (h - 100) / 2
    icon(d, st, 22, y + 7, ink)
    text(d, 43, y, f'{len(rows)} 个{name}', ink, 24, 28)
    if kids: text(d, 335, y + 5, f'{kids} 个子 agent', ink, anchor='r')
    show = rows if len(rows) <= 6 else rows[:5]
    for i, r in enumerate(show):
        x, cy = 22 + i % 2 * 160, y + 34 + i // 2 * 22
        text(d, x, cy, fit(r['name'], 150), ink, line=22)
    if len(show) < len(rows): text(d, 182, y + 78, f'等 {len(rows)} 个', ink, line=22)


def grow(m, n, pick=ImageChops.lighter):
    """整块往外长 n 格；pick=darker 是往里缩。"""
    for _ in range(n):
        m = pick(pick(pick(ImageChops.offset(m, 1, 0), ImageChops.offset(m, -1, 0)), pick(ImageChops.offset(m, 0, 1), ImageChops.offset(m, 0, -1))), m)
    return m


def frame(im, x, y, w, h, cut, t, hole=None):
    """四角各切掉一点的框，线粗 t 格；hole = 从里面挖掉的一块。"""
    m = Image.new('L', (im.width // U, im.height // U))
    d = ImageDraw.Draw(m)
    d.rectangle((x, y, x + w - 1, y + h - 1), fill=255)
    if hole: d.rectangle((hole[0], hole[1], hole[0] + hole[2] - 1, hole[1] + hole[3] - 1), fill=0)
    m = grow(grow(m, cut, ImageChops.darker), cut)      # 切外角
    m = grow(grow(m, cut), cut, ImageChops.darker)      # 填里角
    m = ImageChops.subtract(m, grow(m, t, ImageChops.darker))
    im.paste(0, (0, 0, m.width * U, m.height * U), m.resize((m.width * U, m.height * U), Image.Resampling.NEAREST))


def pad():
    """控制台，固定的一张。返回同 render；人横着看（插线那头朝左），图和位置都转成 Kindle 的竖屏。"""
    im = Image.new('L', (H * U, W * U), 255)
    d = ImageDraw.Draw(im)
    d.fontmode = '1'
    x, y, w, h = NOTCH
    pos = [['watch', px(x), px(y), px(x + w), px(y + h)]]
    frame(im, x + 5, 8, w - 10, h - 13, 3, 2)
    text(d, x + w / 2, 14, '监控台', 0, 24, 28, 'm')
    for k, n, x, y, w, h in PAD:
        big = n == 3
        frame(im, x, y, w, h, 3, 2, NOTCH if big else None)
        icon(d, {'play': 'both', 'next': 'skip'}.get(k, k), x + w / 2 - 14 * n, y + h / 2 - 14 * n + 8 * big, 0, n)     # 上面缺了角，图标往下放一点
        pos.append([k, px(x), px(y), px(x + w), px(y + h)])
    out = io.BytesIO()
    im.transpose(Image.Transpose.ROTATE_90).save(out, 'PNG')
    return out.getvalue(), [[k, t, H * U - r, b, H * U - l] for k, l, t, r, b in pos]


def render(rows, off=False, lock=False, warn='', playing=None, pic=None):
    """返回 (PNG, [[按钮名, 左, 上, 右, 下]])，位置是真实像素，点 Kindle 时认按钮用。
    off = 没连上 Mac；lock = 屏保；rows 为空 = 小龙。"""
    im = Image.new('L', (W * U, H * U), 255)
    d = ImageDraw.Draw(im)
    d.fontmode = '1'    # 字不描灰边，墨水屏上更清楚
    keys = not (off or lock)
    bottom, pos = H - (46 if keys else 0), []
    if rows:
        # 顶栏：等你几个、完成几个、在跑几个
        groups = [('等你', 'wait', [r for r in rows if r['st'] in ('wait', 'err')]), ('完成', 'done', [r for r in rows if r['st'] == 'done']),
                  ('在跑', 'run', [r for r in rows if r['st'] in ('run', 'stuck')])]
        # 大卡至少 56 高，小卡 46，间隔 5。放不下就不一张张列，改成等你、完成、在跑三张汇总卡
        many = sum((56 if ORDER[r['st']] < 2 else 46) + 5 for r in rows) - 5 > bottom - 50
        x = 10
        if many: text(d, x, 8.5, f'共 {len(rows)} 个会话', 0)
        else:
            for _, st, g in groups:
                icon(d, st, x, 10.5, 0)
                text(d, x + 19, 8.5, str(len(g)), 0)
                x += 19 + width(str(len(g))) + 14
        text(d, 267, 8.5, warn, 0, anchor='r')
        d.rectangle((0, px(35), W * U, px(38) - 1), fill=0)
        if many:
            h = (bottom - 60) / 3
            for i, (name, st, g) in enumerate(groups): group(d, name, st, g, 44 + i * (h + 5), h)
        else:   # 顺序 = iTerm 标签页的顺序。大卡高度跟正文走：1 行 68，2 行 86
            show = [dict(r, lines=wrap(r['text'], 313)) for r in rows]
            want = [[86 if len(x['lines']) > 1 else 68, 56] if ORDER[x['st']] < 2 else [58, 46] for x in show]
            y = 44
            for x, h in zip(show, squeeze(want, bottom - 50 - 5 * (len(want) - 1))):
                card(d, x, y, h)
                y += h + 5
    else:
        if keys:
            text(d, 10, 8.5, '监控台', 0)
            d.rectangle((0, px(35), W * U, px(38) - 1), fill=0)
        art = dragon() if pic is None else ImageOps.fit(Image.open(pic).convert('L'), (342 * U, 228 * U)).point(lambda v: min(255, round(v * 1.04)))
        said = bottom - (22 if off or lock else 12) - 28
        y = ((58 if keys else 20) + said - 10 - 228) / 2
        im.paste(art, (px((W - 342) / 2), px(y)))
        text(d, W / 2, said, '未连接' if off else '已锁屏' if lock else warn or '空闲', 0, 24, 28, 'm')
        if lock: pos.append(['saver', 0, 0, W * U, H * U])
    if keys:
        frame(im, W - 80, 5, 72, 25, 2, 1)      # 右上角切到控制台，点击的地方比框大一圈
        text(d, W - 44, 8.5, '控制台', 0, anchor='m')
        pos.append(['desk', px(W - 100), 0, px(W), px(40)])
        d.rectangle((0, px(436), W * U, px(439) - 1), fill=0)
        for i, k in enumerate(KEYS):
            l, r = W / 4 * i, W / 4 * (i + 1)
            if i: d.rectangle((px(l), px(439), px(l + 2) - 1, H * U), fill=0)
            icon(d, 'pause' if k == 'play' and playing else k, (l + (2 if i else 0) + r) / 2 - 14, 446.5, 0)
            pos.append([k, px(l), px(439), px(r), px(482)])
    out = io.BytesIO()
    im.save(out, 'PNG')
    return out.getvalue(), pos


if __name__ == '__main__':
    s = lambda st, name, text, min, kids=0: {'st': st, 'name': name, 'text': text, 'min': min, 'kids': kids}
    W1, W2 = s('wait', 'blog', '要你确认：运行 git push origin main', 6), s('wait', 'shop', '问你：这批改动分一个 PR 还是两个？', 2)
    R1, R2, R3 = s('run', 'shop', '改 LoginForm.tsx', 4, 3), s('run', 'api', '跑测试', 11), s('run', 'game', '读 index.html', 1)
    S1, D1, E1 = s('stuck', 'crawler', '抓网页，12 min 没动静', 19), s('done', 'site', '首页配色改好了，三个页面都换成新变量', 3), s('err', 'docs', '接口报错 529：服务繁忙', 5)
    scenes = [
        ('1个会话', dict(rows=[W1])),
        ('1个会话话长', dict(rows=[s('wait', '草稿自动保存与恢复', '问你：离开编辑页时先不提示，把已出的结果记在草稿里，回来还能接着用；另外三处文案已经改好，等合并', 2)])),
        ('2个会话1个等你', dict(rows=[W1, R1])),
        ('有一个报错', dict(rows=[E1, D1, R2], playing=True)),
        ('6个会话', dict(rows=[R1, W2, R2, D1, W1, S1], playing=True)),
        ('9个放不下变三张汇总卡', dict(rows=[R1, W2, R2, D1, W1, S1, R3, s('run', 'docs', '搜索资料', 7), s('run', 'cli', '改 README.md', 2)])),
        ('都不用管', dict(rows=[R1, R2, D1])),
        ('空闲', dict(rows=[], playing=False)),
        ('屏保', dict(rows=[], lock=True)),
        ('没连上', dict(rows=[], off=True)),
    ]
    open(f'{sys.argv[1]}/控制台.png', 'wb').write(pad()[0])
    for i, (name, sc) in enumerate(scenes):
        open(f'{sys.argv[1]}/{i}-{name}.png', 'wb').write(render(**sc)[0])
