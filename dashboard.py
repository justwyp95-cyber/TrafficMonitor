"""Qt drawing for the three monitor views. All coordinates are device independent."""
from functools import lru_cache
from collections import Counter
from PySide6.QtCore import Qt, QRectF, QPointF, QSize
from PySide6.QtGui import (
    QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QBrush, QLinearGradient,
    QPixmap, QIcon, QCursor
)
from PySide6.QtWidgets import QWidget, QToolTip, QScrollBar

from traffic import STYLES, PERIODS, rate, fmt, address, summarize
import plans

PALETTES = [
    dict(bg='#f2f5fb', card='#ffffff', fg='#172842', sub='#677991', muted='#77869c',
         stroke='#e3eaf3', accent='#2467ef', soft='#e7efff', rx='#176ce9', tx='#7355e7',
         good='#0aa884', warn='#d77812', bad='#db4860', hover='#f6f9ff', on='#ffffff'),
    dict(bg='#101725', card='#192437', fg='#f0f6ff', sub='#a1b3cd', muted='#92a5c0',
         stroke='#2a384e', accent='#54ded0', soft='#204145', rx='#54ded0', tx='#ac9aff',
         good='#49d8a2', warn='#ffc174', bad='#fc8291', hover='#1d2e45', on='#0e2a32'),
    dict(bg='#f3f7f5', card='#ffffff', fg='#172f32', sub='#547270', muted='#688380',
         stroke='#e0ece7', accent='#097962', soft='#d9f3e9', rx='#09806b', tx='#4e67bf',
         good='#12a075', warn='#c07617', bad='#d65652', hover='#f5fcf8', on='#ffffff'),
]
STATE = dict(ok='在线', login='待登录', error='重连中', paused='已暂停', connecting='连接中', key='待验证')
LEFT = Qt.AlignLeft | Qt.AlignVCenter
RIGHT = Qt.AlignRight | Qt.AlignVCenter
CENTER = Qt.AlignCenter
ICONS = {
    'logo': ['2,14 6,14 10,5 14,19 18,10 22,10'],
    'add': ['5,12 19,12', '12,5 12,19'],
    'down': ['12,3 12,20', '5,13 12,20 19,13'],
    'up': ['12,21 12,4', '5,11 12,4 19,11'],
    'next': ['9,5 16,12 9,19'],
    'expand': ['5,9 12,16 19,9'],
    'back': ['15,5 8,12 15,19'],
    'list': ['4,6 20,6', '4,12 20,12', '4,18 20,18'],
    'edit': ['4,20 5,15 16,4 18,3 21,6 20,8 9,19 4,20', '14,6 18,10'],
    'pin': ['8,4 16,4 16,10 20,15 4,15 8,10 8,4', '12,15 12,21'],
    'window': ['3,4 21,4 21,19 3,19 3,4', '3,9 21,9'],
    'dock': ['3,4 21,4 21,19 3,19 3,4', '3,15 21,15'],
    'history': ['3,5 3,10 8,10', '12,7 12,12 16,14'],
    'close': ['5,5 19,19', '5,19 19,5'],
    'chart': ['4,19 4,12', '10,19 10,5', '16,19 16,10', '22,19 22,3'],
    'mini': ['4,8 20,8', '4,16 20,16'],
    'sun': ['12,1 12,3', '12,21 12,23','1,12 3,12','21,12 23,12','4,4 5.5,5.5',
            '18.5,18.5 20,20', '4,20 5.5,18.5','18.5,5.5 20,4'],
}


def rgb(color, alpha=255):
    c = QColor(color)
    c.setAlpha(alpha)
    return c


@lru_cache(80)
def font(size, bold=False, numeric=False):
    f = QFont('Segoe UI' if numeric else 'Microsoft YaHei UI')
    f.setPixelSize(size)
    f.setWeight(QFont.DemiBold if bold and numeric else QFont.Bold if bold else QFont.Normal)
    return f


def rect(p, x, y, w, h, fill, radius=0, outline=None):
    p.setPen(QPen(QColor(outline), 1) if outline else Qt.NoPen)
    p.setBrush(QBrush(fill if isinstance(fill, QLinearGradient) else QColor(fill)))
    p.drawRoundedRect(QRectF(x, y, w, h), radius, radius)


def icon(p, name, x, y, size, color, weight=1.9):
    p.save()
    p.translate(x, y)
    p.scale(size / 24, size / 24)
    p.setPen(QPen(QColor(color), weight, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    for seg in ICONS.get(name, []):
        pts = [QPointF(*map(float, a.split(','))) for a in seg.split()]
        p.drawPolyline(pts)
    if name == 'more':
        p.setBrush(QColor(color))
        for i in (4, 12, 20):
            p.drawEllipse(QPointF(i, 12), .8, .8)
    if name == 'sun':
        p.drawEllipse(QPointF(12, 12), 5.1, 5.1)
    if name == 'moon':
        path = QPainterPath(QPointF(20.8, 15.5))
        path.cubicTo(11, 18, 6, 10, 9, 3)
        path.cubicTo(-4, 9, 7, 29, 20.8, 15.5)
        p.drawPath(path)
    if name == 'history':
        p.drawArc(QRectF(3, 3, 18, 18), 165 * 16, -312 * 16)
    p.restore()


def logo(p, x, y, size, c):
    g = QLinearGradient(x, y, x + size, y + size)
    g.setColorAt(0, QColor(c['accent']).lighter(126))
    g.setColorAt(1, QColor(c['accent']))
    rect(p, x, y, size, size, g, size * .31)
    icon(p, 'logo', x + .11 * size, y + .11 * size, size * .78, c['on'], 2.55)


def app_icon():
    pix = QPixmap(128, 128)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    logo(p, 0, 0, 128, PALETTES[0])
    p.end()
    return QIcon(pix)


class Dashboard(QWidget):
    def __init__(self, controller):
        super().__init__()
        self.ctrl = controller
        self.cfg = controller.cfg
        self.focus_id = None
        self.first_chip = 0
        self.reveal_chip = True
        self.actions = []
        self.hover = self.pressed = self.keyboard = None
        self.scroller = QScrollBar(Qt.Vertical, self)
        self.scroller.valueChanged.connect(self.update)
        self.scroller.setFocusPolicy(Qt.NoFocus)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setWindowTitle('线路流量监控')
        self.setWindowIcon(app_icon())

    @property
    def lines(self):
        return list(self.ctrl.fleet.lines.values())

    @property
    def c(self):
        return PALETTES[self.cfg['style']]

    @property
    def selected(self):
        return self.ctrl.fleet.lines.get(self.cfg.get('selected', 'all'))

    def select_ip(self, sid):
        self.reveal_chip = True
        if sid == 'all':
            self.scroller.setValue(0)
            self.first_chip = 0
        elif sid in self.ctrl.fleet.lines:
            index = list(self.ctrl.fleet.lines).index(sid)
            start = self.scroller.value()
            if not start <= index < start + self.visible_rows:
                self.scroller.setValue(index)
        self.update()

    def layout_view(self):
        idx = self.cfg['style']
        self.compact = idx == 2
        self.dark = idx == 1
        self.margin = 16 if self.compact else 22
        self.header = 60 if self.compact else 72
        self.rh = 56 if self.compact else 68
        self.hero = (142, 166, 68)[idx]
        self.reveal_chip = True
        self.hero_y = self.header + (40 if self.compact else 48)
        self.cards_h = 80 if self.compact else 92
        self.cards_y = self.hero_y + self.hero + (10 if self.compact else 14)
        self.table_y = self.cards_y + self.cards_h + (10 if self.compact else 14)
        self.head_h = 36 if self.compact else 42
        self.foot = 44 if self.compact else 50
        self.keyboard = self.hover = None
        maxw, maxh = self.screen().availableSize().toTuple()
        w = min((612 if self.compact else 788), maxw - 16)
        if w < 735:
            self.compact = True
        if self.focus_id:
            w = min(612, maxw - 16)
            h = self.header + 540
            self.scroller.hide()
        elif not self.lines:
            self.visible_rows = 1
            self.scroller.setRange(0,0)
            self.scroller.hide()
            h = self.header + 320
        else:
            base = self.table_y + self.head_h + self.foot
            rows = max(1, len(self.lines))
            self.visible_rows = min(rows, 7, max(1, (maxh - base - 54) // self.rh))
            h = base + self.rh * self.visible_rows
            self.scroller.setRange(0, max(0, rows - self.visible_rows))
            self.scroller.setPageStep(self.visible_rows)
            self.scroller.setGeometry(w - self.margin - 9, self.table_y + self.head_h, 8,
                                    self.visible_rows * self.rh - 6)
            self.scroller.setStyleSheet('QScrollBar{background:transparent;width:8px;margin:0;}'
                                      'QScrollBar::handle{background:' + self.c['stroke'] + ';border-radius:4px;min-height:20px;}'
                                      'QScrollBar::add-line,QScrollBar::sub-line{height:0;}')
            self.scroller.setVisible(rows > self.visible_rows)
        self.setFixedSize(w, h)
        self.update()

    def ink(self, key):
        return self.c.get(key, key)

    def label(self, x, y, w, h, text, size=13, color='fg', bold=False, align=LEFT, numeric=False):
        f = font(size, bold, numeric)
        self.p.setFont(f)
        self.p.setPen(QColor(self.ink(color)))
        fm = QFontMetrics(f)
        text = fm.elidedText(str(text), Qt.ElideRight, max(1, int(w)))
        self.p.drawText(QRectF(x, y, w, h), align, text)

    def dot(self, x, y, color, r=3.5):
        self.p.setBrush(QColor(self.ink(color)))
        self.p.setPen(Qt.NoPen)
        self.p.drawEllipse(QPointF(x, y), r, r)

    def btn(self, x, y, w, h, key, caption='', glyph='', tip='', primary=False, active=False, plain=False):
        self.hot(x, y, w, h, key, tip or caption)
        is_over = key == self.hover
        fg = 'on' if primary else 'accent' if active or is_over else 'sub' if plain else 'fg'
        if primary or active or is_over or not plain:
            bg = 'accent' if primary else 'soft' if active or is_over else 'card'
            col = QColor(self.ink(bg))
            if primary and is_over:
                col = col.lighter(110)
            rect(self.p, x, y, w, h, col, 8, self.c['stroke'] if not (primary or active or plain) else None)
        if glyph:
            side = 17 if h < 34 else 18
            ix = x + 12 if caption else x + (w - side) / 2
            icon(self.p, glyph, ix, y + (h - side) / 2, side, self.ink(fg), 2.1)
        if caption:
            off = 21 if glyph else 0
            self.label(x + off, y, w - off, h, caption, 13, fg, primary, CENTER)

    def hot(self, x, y, w, h, key, tip=''):
        self.actions.append((QRectF(x, y, w, h), key, tip))

    def header_view(self, line):
        m, h, w, c = self.margin, self.header, self.width(), self.c
        cy, right = h / 2, w - m
        if line:
            self.btn(m, cy-17, 34, 34, 'back', glyph='back', tip='返回全部服务器')
            self.label(m+46, cy-24, w-290, 26, line.p['name'], 17, bold=True)
            self.label(m+46, cy+1, w-290, 23, address(line.p), 13, 'sub', numeric=True)
            self.btn(right-162, cy-17, 120, 34, 'edit', '编辑 / 改 IP', 'edit')
            self.btn(right-34, cy-17, 34, 34, 'line_menu', glyph='more', tip='服务器操作')
            return
        logo(self.p, m, cy-16, 32, c)
        self.label(m+43, cy-18, 100, 36, '线路流量', 19, bold=True)
        self.btn(right-32, cy-16, 32, 32, 'settings', glyph='more', tip='设置、开机自启与退出', plain=True)
        is_dock = self.cfg['ui_mode'] == 'taskbar'
        self.btn(right-68, cy-16, 32, 32, 'mode', glyph='window' if is_dock else 'dock',
                 tip='独立窗口' if is_dock else '嵌入任务栏', plain=True)
        self.btn(right-104, cy-16, 32, 32, 'pin', glyph='pin', tip='固定展开' if is_dock else '窗口置顶',
                 active=self.ctrl.pinned, plain=True)
        if self.lines:
            self.btn(right-232, cy-18, 116, 36, 'add', '新增服务器', 'add', primary=True)
        bx = right-357 if self.lines else right-230
        rect(self.p, bx, cy-18, 110, 36, c['card'], 10, c['stroke'])
        for i, symbol in enumerate(('sun', 'moon', 'list')):
            self.btn(bx+3+i*35, cy-15, 34, 30, 'style'+str(i), glyph=symbol, tip=STYLES[i],
                     active=i == self.cfg['style'], plain=True)

    def draw_number(self, x, y, w, value, size=27, color='fg', unitcolor='sub'):
        number, _, unit = value.partition(' ')
        self.label(x, y, w, size+12, number, size, color, True, numeric=True)
        tw = QFontMetrics(font(size, True, True)).horizontalAdvance(number)
        self.label(x+tw+6, y+size*.33, w-tw-6, 24, unit, 14, unitcolor, True, numeric=True)

    def plot(self, x, y, w, h, samples, parts=(0, 1), grid=True):
        p, c = self.p, self.c
        if grid:
            for step in (0, .5, 1):
                p.setPen(QPen(QColor(c['stroke']), 1, Qt.DashLine))
                p.drawLine(QPointF(x, y+step*h), QPointF(x+w, y+step*h))
        if len(samples) < 2:
            if grid:
                self.label(x, y, w, h, '等待速率采样', 12, 'muted', align=CENTER)
            else:
                rect(p, x, y+h-1, w, 1, c['stroke'])
            return
        top = max(1, max(max(pair[k] for k in parts) for pair in samples))
        for i in reversed(parts):
            col = c['rx' if i == 0 else 'tx']
            pts = [QPointF(x+j*w/(len(samples)-1), y+h*(1-.94*v[i]/top)) for j, v in enumerate(samples)]
            line = QPainterPath(pts[0])
            for a, b in zip(pts, pts[1:]):
                mid = (a.x()+b.x())/2
                line.cubicTo(mid, a.y(), mid, b.y(), b.x(), b.y())
            area = QPainterPath(line)
            area.lineTo(x+w, y+h)
            area.lineTo(x, y+h)
            area.closeSubpath()
            g = QLinearGradient(0, y, 0, y+h)
            g.setColorAt(0, rgb(col, 68 if self.dark else 52))
            g.setColorAt(1, rgb(col, 2))
            p.fillPath(area, QBrush(g))
            p.setPen(QPen(QColor(col), 1.9, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            p.drawPath(line)
            self.dot(x+w, pts[-1].y(), col, 2.8)

    def signal(self, x, y, i):
        col = self.ink(('rx', 'tx')[i])
        rect(self.p, x, y, 24, 24, rgb(col, 25), 8)
        icon(self.p, ('down', 'up')[i], x+4, y+4, 16, col, 2.5)

    def wave(self, x, y, w, h):
        p = self.p
        g = QLinearGradient(x, y, x+w, y+h)
        g.setColorAt(0, QColor('#1858db'))
        g.setColorAt(1, QColor('#3783ff'))
        rect(p, x, y, w, h, g, 16)
        p.save()
        mask = QPainterPath()
        mask.addRoundedRect(QRectF(x, y, w, h), 16, 16)
        p.setClipPath(mask)
        p.setBrush(Qt.NoBrush)
        for i in range(25):
            p.setPen(QPen(rgb('#caf5ff', 50+i*2), .95))
            path = QPainterPath(QPointF(x+w-170+i*4, y+h+20))
            path.cubicTo(x+w-14, y+h-25, x+w-120+i*3, y+20+i*2, x+w+10, y+14+i*3.8)
            p.drawPath(path)
        p.restore()

    def ip_strip(self):
        c, m, y = self.c, self.margin, self.header
        h = 29 if self.compact else 32
        right = self.width()-m
        active = self.selected
        key = 'pick:all'
        self.hot(m, y, 68, h, key, '查看全部在线服务器的汇总')
        rect(self.p, m, y, 68, h, c['soft'] if not active else c['card'], 9,
             c['accent'] if not active or self.hover == key else c['stroke'])
        self.label(m, y, 68, h, '全部  ' + str(len(self.lines)), 13,
                   'accent' if not active else 'sub', True, CENTER)
        labels = []
        hosts = Counter(s.p['host'] for s in self.lines)
        fm = QFontMetrics(font(13, True, True))
        for s in self.lines:
            title = address(s.p) if hosts[s.p['host']] > 1 else s.p['host']
            labels.append((s, title, max(102, min(245, fm.horizontalAdvance(title)+40))))
        if not labels:
            return
        x = m+77
        crowded = sum(v[2]+8 for v in labels)-8 > right-x
        end = right - (73 if crowded else 0)
        self.first_chip = min(self.first_chip, len(labels)-1) if crowded else 0
        if self.reveal_chip and active:
            idx = self.lines.index(active)
            self.first_chip = min(self.first_chip, idx)
            while self.first_chip < idx and sum(v[2]+8 for v in labels[self.first_chip:idx+1])-8 > end-x:
                self.first_chip += 1
        self.reveal_chip = False
        more = False
        for s, title, width in labels[self.first_chip:]:
            if x+width > end:
                more = True
                break
            key = 'pick:'+s.p['id']
            chosen = s is active
            self.hot(x, y, width, h, key, s.p['name']+'  ·  '+address(s.p)+'  ·  '+STATE[s.state])
            rect(self.p, x, y, width, h, c['soft'] if chosen else c['card'], 9,
                 c['accent'] if chosen or self.hover == key else c['stroke'])
            self.dot(x+15, y+h/2, 'good' if s.online else 'muted' if s.state=='paused' else 'warn', 3.3)
            self.label(x+27, y, width-34, h, title, 13, 'accent' if chosen else 'fg', True, numeric=True)
            x += width+8
        if crowded:
            if self.first_chip:
                self.btn(right-66, y, 30, h, 'chips_prev', glyph='back', tip='前一个 IP')
            if more:
                self.btn(right-30, y, 30, h, 'chips_next', glyph='next', tip='后一个 IP')

    def hero_view(self):
        c, m, y, h = self.c, self.margin, self.hero_y, self.hero
        w = self.width()-2*m
        selected = self.selected
        speeds = summarize([selected] if selected else self.lines)
        samples = list(selected.samples if selected else self.ctrl.samples)
        if self.compact:
            rect(self.p, m, y, w, h, c['card'], 12, c['stroke'])
            for i, title in enumerate(('接收', '发送', '今日流量', '本月流量')):
                x = m + i*w/4 + 15
                off = 17 if i < 2 else 0
                if i < 2:
                    icon(self.p, ('down', 'up')[i], x, y+12, 14, c[('rx','tx')[i]], 2.6)
                self.label(x+off, y+9, 90, 20, title, 12, 'sub')
                self.draw_number(x, y+26, w/4-18, rate(speeds[i]) if i<2 else fmt(speeds[i]), 19)
                if i:
                    rect(self.p, x-15, y+15, 1, h-30, c['stroke'])
        elif self.dark:
            rect(self.p, m, y, w, h, c['card'], 16, c['stroke'])
            for i in range(2):
                x, top = m+22, y+17+i*70
                self.dot(x+5, top+10, ('rx','tx')[i], 4)
                self.label(x+18, top, 120, 20, ('接收速率','发送速率')[i], 12, 'sub')
                self.draw_number(x, top+17, 180, rate(speeds[i]), 26)
            x = m+215
            self.label(x, y+14, 200, 26, '今日  ' + fmt(speeds[2]), 13, 'fg', True)
            self.label(x+160, y+14, 180, 26, '本月  ' + fmt(speeds[3]), 13, 'fg', True)
            caption = selected.p['name'] if selected else '全部在线服务器'
            if selected and not selected.online:
                caption = STATE[selected.state] + ' · ' + caption
            self.label(x+303, y+14, w-540, 26, caption, 12, 'muted', align=RIGHT)
            self.plot(x, y+56, w-241, 86, samples)
        else:
            a = 260
            self.wave(m, y, a, h)
            self.label(m+21, y+15, 210, 24, '本月总流量' if not selected else '本月  ·  '+selected.p['name'], 14, '#e4efff', True)
            self.draw_number(m+20, y+40, a-24, fmt(speeds[3]), 37, '#ffffff', '#eef5ff')
            self.label(m+22, y+99, 175, 25, '今日   ' + fmt(speeds[2]), 14, '#f2f7ff')
            cw = (w-a-28)/2
            for i in range(2):
                x = m+a+14+i*(cw+14)
                rect(self.p, x, y, cw, h, c['card'], 16, c['stroke'])
                self.signal(x+18, y+16, i)
                self.label(x+50, y+16, 140, 24, ('接收速率','发送速率')[i], 13, 'sub')
                self.draw_number(x+18, y+41, cw-28, rate(speeds[i]), 29)
                self.plot(x+18, y+88, cw-38, 36, samples, (i,), False)

    def ring(self, x, y, ratio, color):
        self.p.setBrush(Qt.NoBrush)
        self.p.setPen(QPen(QColor(self.c['stroke']), 3.5))
        self.p.drawEllipse(QPointF(x, y), 13, 13)
        if ratio is not None:
            self.p.setPen(QPen(QColor(self.ink(color)), 3.5, Qt.SolidLine, Qt.RoundCap))
            self.p.drawArc(QRectF(x-13, y-13, 26, 26), 90*16, -int(5760*min(1, ratio)))

    def progress(self, x, y, w, h, ratio, color):
        rect(self.p, x, y, w, h, self.c['stroke'], h/2)
        if ratio:
            rect(self.p, x, y, max(h, min(1, ratio)*w), h, self.ink(color), h/2)

    def package_cards(self, y, height, lines):
        m, c = self.margin, self.c
        gap = 12 if self.compact else 14
        width = (self.width()-2*m-gap)/2
        single = lines[0] if len(lines)==1 else None
        ready = [s.breakdown for s in lines if s.online and s.used is not None]
        for i, title in enumerate(('基础流量', '额外流量套餐')):
            x = m+i*(width+gap)
            key = 'package'+str(i)
            col = 'tx' if i else 'rx'
            margin = 15 if width < 300 else 18
            inner = width - 2*margin
            top = y + (9 if height <= 82 else 12)
            hot = self.hover == key
            rect(self.p, x, y, width, height, c['hover' if hot else 'card'], 14,
                 c[col] if hot else c['stroke'])
            self.dot(x+margin+4, top+11, col, 4)
            self.label(x+margin+16, top, 140, 22, title, 13, 'fg', True)
            icon(self.p, 'edit', x+width-margin-15, top+3, 15, c[col] if hot else c['muted'])
            capacity = sum(u.extra if i else u.base for u in ready)
            spent = sum(u.extra_used if i else u.base_used for u in ready)
            ratio = spent / capacity if capacity else 0
            if single:
                cap = single.breakdown.extra if i else single.breakdown.base
                notes = '设置 ' + address(single.p) + ' 的流量套餐'
                if i and single.p.get('prior_bytes'):
                    notes += '\n上月末累计已用 ' + fmt(single.p['prior_bytes'])
                if single.plan_warning:
                    notes += '\n' + single.plan_warning
            else:
                cap = capacity
                notes = '汇总已取得用量的在线服务器，点击选择 IP 设置套餐'
            self.hot(x,y,width,height,key,notes)
            if capacity:
                used_text = '已用 ' + fmt(spent) + '  /  ' + fmt(capacity)
                right = '剩余 ' + fmt(capacity-spent)
                self.label(x+margin, top+24, inner, 25, used_text, 13 if width<300 else 14, 'fg', True)
                if width >= 340 and single and not single.p.get('recharge'):
                    note = '每月重置'
                    if i and plans.carries(single.p):
                        note = '本月 ' + fmt(spent-plans.prior_bytes(single.p))
                    self.label(x+margin+207, top+24, inner-207, 25, note, 12, 'muted', align=RIGHT)
                self.label(x+margin+106, top, inner-130, 22, right, 12,
                           col, True, RIGHT)
            else:
                if cap:
                    text = ('需校准  ·  ' if single.plan_warning else '等待读数  ·  ') + fmt(cap)
                elif not lines:
                    text = '请先新增服务器'
                elif not single and not ready:
                    text = '等待在线服务器读数'
                elif single:
                    text = '＋ 设置额外套餐' if i else '＋ 设置基础流量'
                else:
                    text = '选择 IP 设置套餐'
                self.label(x+margin, top+24, inner, 25, text, 13, col)
            self.progress(x+margin, y+height-19, inner, 6, ratio, col)

    def table(self):
        m, y, hh, rh, c = self.margin, self.table_y, self.head_h, self.rh, self.c
        w = self.width()-2*m
        h = self.visible_rows*rh + hh
        rect(self.p, m, y, w, h, c['card'], 15 if not self.compact else 12, c['stroke'])
        compact = self.compact
        rx = m + (w*.298 if compact else w*.285)
        tx = rx + (w*.177 if compact else w*.167)
        ux = tx + (w*.18 if compact else w*.175)
        uw = m+w-ux-(52 if compact else 60)
        self.label(m+16, y, 81, hh, '服务器  ·  ' + str(len(self.lines)), 12, 'sub', True)
        period = self.cfg.get('period', 0)
        bw = 77 if period == 4 else 67 if period == 3 else 57
        bx = rx-bw-(10 if compact else 20)
        self.hot(bx, y+3, bw, hh-6, 'period', '切换收发列的统计周期')
        rect(self.p, bx, y+hh/2-12, bw, 24, c['soft'], 7, c['accent'] if self.hover == 'period' else None)
        self.label(bx+3, y, bw-19, hh, PERIODS[period], 12, 'accent', True, CENTER)
        icon(self.p, 'expand', bx+bw-20, y+hh/2-7, 14, c['accent'], 2)
        self.label(rx, y, 106, hh, '接收 ↓', 12, 'sub')
        self.label(tx, y, 106, hh, '发送 ↑', 12, 'sub')
        self.label(ux, y, uw, hh, '流量用量' if compact else '已用 / 配额', 12, 'sub')
        self.label(ux, y, uw, hh, '占比' if compact else '剩余流量', 12, 'sub', align=RIGHT)
        y += hh
        if not self.lines:
            self.btn(m+w/2-92, y+10, 184, rh-20, 'first', '添加第一台服务器', 'add', active=True)
            return
        start = self.scroller.value()
        for s in self.lines[start:start+self.visible_rows]:
            sid = s.p['id']
            key = 'view:' + sid
            if self.selected is s:
                rect(self.p, m+4, y+2, w-8, rh-4, c['soft'], 10)
                rect(self.p, m+4, y+11, 3, rh-22, c['accent'], 2)
            elif self.hover == key:
                rect(self.p, m+4, y+2, w-8, rh-4, c['hover'], 10)
            rect(self.p, m+14, y, w-28, 1, c['stroke'])
            self.hot(m+2, y, w-48, rh, key, s.p['name'] + '  ' + address(s.p) + '\n' + s.msg + '\n点击查看详情')
            cy = y + rh*.5
            dot = 'good' if s.online else 'muted' if s.state == 'paused' else 'warn'
            self.dot(m+21, cy, dot, 4)
            self.label(m+35, cy-23, rx-m-45, 24, s.p['name'], 13 if compact else 14, bold=True)
            self.label(m+35, cy, rx-m-42, 23, address(s.p), 12, 'sub', numeric=True)
            if s.online:
                pair = s.period(period)
                for i, x in enumerate((rx, tx)):
                    value = rate(s.speed[i]) if not period else fmt(pair[i]) if pair else '—'
                    self.label(x, cy-15, tx-rx-3, 30, value, 13 if compact else 14,
                               ('rx','tx')[i] if self.dark else 'fg', True, numeric=True)
            else:
                self.label(rx, cy-13, ux-rx-10, 26, STATE[s.state], 13, dot, True)
            ratio = s.used / s.limit if s.limit and s.used is not None else None
            color = 'bad' if ratio is not None and ratio >= 1 else 'warn' if ratio is not None and ratio >= .8 else 'accent'
            offset = 0
            if self.dark:
                self.ring(ux+14, cy, ratio, color)
                offset = 42
            if s.used is None:
                info = ('设置 vnStat' if s.needs else '暂无用量') if s.online else '—'
            else:
                info = fmt(s.used)
            if s.used is not None and s.limit and not compact:
                info += ' / ' + s.plan_label
            label = '未设配额' if not s.limit else '—'
            if ratio is not None:
                label = (f'{ratio:.1%}' if compact else ('超 ' if s.left < 0 else '') + fmt(abs(s.left)))
            if not s.online and s.updated:
                label = '上次' if compact else '上次读数'
            if self.dark:
                self.label(ux+offset, cy-22, uw-offset, 23, info, 13, bold=True, numeric=s.used is not None)
                tag = '充值后' if s.p.get('recharge') else '套餐' if s.p.get('extra_gb') else '本月'
                txt = tag + (f'  {ratio:.1%}' if ratio is not None else '')
                self.label(ux+offset, cy+1, 92, 21, txt, 11, 'sub')
                self.label(ux+offset+75, cy+1, uw-offset-75, 21, label, 12, color, True, RIGHT)
            else:
                sz = 12 if compact else 13
                self.label(ux, cy-20, uw-(48 if compact else 71), 23, info, sz, bold=True, numeric=s.used is not None)
                self.label(ux, cy-20, uw, 23, label, sz, color if ratio is not None else 'sub', True, RIGHT)
                self.progress(ux, cy+9, uw, 5, ratio, color)
            self.btn(m+w-44, cy-15, 30, 30, 'menu:'+sid, glyph='more', tip='编辑 IP、登录和更多操作', plain=True)
            y += rh

    def detail(self, s):
        c, m, y = self.c, self.margin, self.header
        w = self.width()-2*m
        rect(self.p, m, y, w, 115, c['card'], 14, c['stroke'])
        for i in (0, 1):
            x = m+18+i*156
            self.signal(x, y+21, i)
            self.label(x+31, y+21, 110, 24, ('接收速率', '发送速率')[i], 13, 'sub')
            self.draw_number(x, y+48, 156, rate(s.speed[i]), 23)
        self.plot(m+337, y+24, w-361, 64, list(s.samples))
        y += 128
        self.package_cards(y, 88, [s])
        y += 94
        text = '充值后' if s.p.get('recharge') else '按月统计'
        if s.p.get('extra_gb') and not s.p.get('recharge'):
            rule = s.p.get('rule', 'base_carry')
            text = ('基础优先' if rule.startswith('base') else '额外优先') + (' · 额外余额结转' if rule.endswith('carry') else ' · 每月重置')
        self.label(m+4, y, 242, 30, text, 12, 'sub')
        summary = '未设配额' if not s.limit else '等待用量'
        if s.left is not None:
            summary = '合计已用 ' + fmt(s.used) + ('    剩余 ' if s.left >= 0 else '    超出 ') + fmt(abs(s.left))
        self.label(m+218, y, w-222, 30, summary, 13, 'bad' if (s.left or 0)<0 else 'accent', True, RIGHT)
        y += 43
        rect(self.p, m, y, w, 177, c['card'], 14, c['stroke'])
        for i, (period, pair) in enumerate([('周期', None), ('今日', s.day), ('本月', s.month),
                                             ('充值后', s.since()), ('网卡累计', s.nic)]):
            yy = y+6+33*i
            active = (i == 3 if s.p.get('recharge') else i == 2)
            if active:
                rect(self.p, m+7, yy+1, w-14, 31, c['soft'], 7)
            col = 'accent' if active else 'sub' if not i else 'fg'
            self.label(m+18, yy, 100, 33, period, 13, col, active)
            row = ['接收', '发送', '合计'] if not i else [fmt(v) for v in (*pair, sum(pair))] if pair else ['—']*3
            for j, v in enumerate(row):
                self.label(m+w-18-(3-j)*138, yy, 138, 33, v, 14 if i else 13, col, active or bool(i and j==2), RIGHT, bool(i))
        y += 193
        self.btn(m, y, 94, 34, 'history', '历史', 'history')
        if s.p.get('recharge'):
            self.btn(m+104, y, 96, 34, 'clear', '恢复按月')
        self.btn(m+w-120, y, 120, 34, 'topup', '追加流量', 'add', primary=True)
        if not s.online:
            cmd = '恢复监控' if s.state == 'paused' else '重新连接' if s.state in ('error','connecting') else '登录'
            self.btn(m+w-229, y, 98, 34, 'login', cmd, active=True)
        elif s.needs:
            self.btn(m+w-253, y, 122, 34, 'setup', '启用 vnStat', active=True)
        y += 41
        dot = 'good' if s.online else 'warn'
        self.dot(m+5, y+13, dot)
        text = STATE[s.state] + '  ·  ' + s.msg
        if s.online:
            text += '  ·  ' + str(s.iface)
            if s.p.get('recharge') and s.since() is None:
                text = '统计来源改变或计数器已重置，请核实充值起点'
                dot = 'warn'
            if s.plan_warning:
                text, dot = s.plan_warning, 'warn'
        elif s.updated:
            text = '上次读数  ·  ' + text
        self.label(m+17, y, w-17, 27, text, 12, 'sub' if dot == 'good' else 'warn')
        self.hot(m, y, w, 26, 'status', text)

    def footer(self):
        m, y, h = self.margin, self.height()-self.foot, self.foot
        online = sum(s.online for s in self.lines)
        count = len(self.lines)
        missing = sum(s.online and (s.month is None or s.day is None) for s in self.lines)
        self.dot(m+6, y+h/2, 'good' if online == count and online else 'warn')
        self.label(m+17, y, 124, h, f'{online} / {count} 台在线', 12, 'sub')
        hint = f'{missing} 台缺少日月记录' if missing else '仅汇总在线服务器' if online != count else '每 3 秒采样'
        self.label(m+126, y, 207, h, hint, 12, 'sub')
        tip = '点击套餐卡片设置流量' if self.lines else '点击新增服务器开始监控'
        if any(s.plan_warning for s in self.lines):
            tip = '套餐待校准，请查看服务器详情'
        self.label(self.width()-m-228, y, 226, h, tip, 12, 'warn' if '校准' in tip else 'sub', align=RIGHT)

    def welcome(self):
        m, y, c = self.margin, self.header, self.c
        w, mid = self.width()-2*m, self.width()/2
        rect(self.p,m,y,w,258,c['card'],16,c['stroke'])
        # A small pair of servers connected to the activity indicator.
        for sign in (-1, 1):
            x = mid+sign*81
            self.p.setPen(QPen(QColor(c['muted']),1,Qt.DashLine))
            self.p.drawLine(QPointF(mid+sign*23,y+56),QPointF(x,y+56))
            for dy in (41,59):
                rect(self.p,x-20,y+dy,40,13,c['bg'],4,c['stroke'])
                self.dot(x-12,y+dy+6.5,'tx' if sign==1 else 'rx',2.2)
                rect(self.p,x-4,y+dy+5.5,16,2,c['sub'],1)
        logo(self.p,mid-24,y+32,48,c)
        self.label(m,y+96,w,32,'开始监控服务器流量',21,'fg',True,CENTER)
        self.label(m,y+136,w,25,'通过 SSH 连接 Linux 服务器，查看实时速率和套餐余额。',13,'sub',False,CENTER)
        self.btn(mid-94,y+184,188,42,'first','添加第一台服务器','add',primary=True)
        self.label(m,y+268,w,38,'首次连接时请核对主机指纹。登录密码可选择保存在本机。',12,'sub',False,CENTER)

    def paintEvent(self, event):
        self.actions.clear()
        self.p = QPainter(self)
        self.p.setRenderHint(QPainter.Antialiasing)
        self.p.setRenderHint(QPainter.TextAntialiasing)
        try:
            self.p.fillRect(self.rect(), QColor(self.c['bg']))
            line = self.ctrl.fleet.lines.get(self.focus_id)
            self.header_view(line)
            if line:
                self.detail(line)
            elif not self.lines:
                self.welcome()
            else:
                self.ip_strip()
                self.hero_view()
                self.package_cards(self.cards_y, self.cards_h, [self.selected] if self.selected else self.lines)
                self.table()
                self.footer()
            if self.keyboard:
                for box, key, tip in self.actions:
                    if self.keyboard == key:
                        self.p.setPen(QPen(QColor(self.c['accent']), 1.5, Qt.DashLine))
                        self.p.setBrush(Qt.NoBrush)
                        self.p.drawRoundedRect(box.adjusted(1,1,-1,-1), 7, 7)
        finally:
            self.p.end()

    def hit(self, pos):
        return next(((k, tip) for box, k, tip in reversed(self.actions) if box.contains(pos)), (None, ''))

    def mouseMoveEvent(self, e):
        key, tip = self.hit(e.position())
        if key != self.hover:
            self.hover = key
            self.keyboard = None
            self.setCursor(Qt.PointingHandCursor if key else Qt.ArrowCursor)
            self.setToolTip(tip)
            self.update()

    def leaveEvent(self, e):
        self.hover = None
        self.update()

    def mousePressEvent(self, e):
        key = self.hit(e.position())[0]
        if e.button() == Qt.RightButton and key and key.startswith('view:'):
            self.ctrl.action(key.replace('view:', 'menu:'))
        elif e.button() == Qt.LeftButton:
            self.pressed = key

    def mouseReleaseEvent(self, e):
        key = self.hit(e.position())[0]
        pressed, self.pressed = self.pressed, None
        if e.button() == Qt.LeftButton and key and pressed == key:
            QToolTip.hideText()
            self.ctrl.action(key)

    def wheelEvent(self, e):
        if not self.focus_id and self.header <= e.position().y() <= self.hero_y:
            key = 'chips_prev' if e.angleDelta().y() > 0 else 'chips_next'
            if any(k == key for _, k, _ in self.actions):
                self.ctrl.action(key)
        elif self.scroller.isVisible():
            self.scroller.setValue(self.scroller.value() - int(e.angleDelta().y()/120))

    def focusNextPrevChild(self, forward):
        keys = [k for _, k, _ in self.actions]
        if not keys:
            return False
        i = keys.index(self.keyboard) if self.keyboard in keys else (-1 if forward else 0)
        self.keyboard = keys[(i + (1 if forward else -1)) % len(keys)]
        self.update()
        return True

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.ctrl.action('back' if self.focus_id else 'hide')
        elif e.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter) and self.keyboard:
            self.ctrl.action(self.keyboard)
        elif e.key() in (Qt.Key_Up, Qt.Key_Down):
            self.scroller.setValue(self.scroller.value() + (1 if e.key() == Qt.Key_Down else -1))
        else:
            super().keyPressEvent(e)

    def closeEvent(self, e):
        self.ctrl.close()
        e.accept()
