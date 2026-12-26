"""Compact taskbar view. Use Win32 physical pixels for the Explorer child window."""
import time
import win32con
import win32gui
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QPainter, QFontMetrics
from PySide6.QtWidgets import QWidget
from dashboard import font, rect, PALETTES
from traffic import bar_summary


def taskbar():
    tb = win32gui.FindWindow('Shell_TrayWnd', None)
    if not tb:
        return None
    bounds = win32gui.GetWindowRect(tb)
    if bounds[2]-bounds[0] < bounds[3]-bounds[1]:
        return None
    tray = win32gui.FindWindowEx(tb, 0, 'TrayNotifyWnd', None)
    left = win32gui.GetWindowRect(tray)[0] if tray else bounds[2]-160
    return tb, bounds, left


class Dock(QWidget):
    def __init__(self, controller):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowDoesNotAcceptFocus)
        self.ctrl = controller
        self.setWindowTitle('线路流量监控 · 任务栏')
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setCursor(Qt.PointingHandCursor)
        self.handle = self.parent_handle = None
        self.last = None
        self.drag = None
        self.moved = False
        self.summary = ''
        self.color = 'muted'
        self.check_at = 0
        self.away = None

    def update_summary(self):
        items = list(self.ctrl.fleet.lines.values())
        self.summary, self.color = bar_summary(items, self.ctrl.cfg['pill'])
        self.update()

    def attach(self):
        if not taskbar():
            return False
        self.update_summary()
        self.setGeometry(-2000, 0, 215, 30)
        self.show()
        hwnd = int(self.winId())
        tb = taskbar()[0]
        try:
            flags = win32gui.GetWindowLong(hwnd, win32con.GWL_STYLE)
            flags = (flags & ~win32con.WS_POPUP) | win32con.WS_CHILD | win32con.WS_VISIBLE
            win32gui.SetWindowLong(hwnd, win32con.GWL_STYLE, flags)
            win32gui.SetParent(hwnd, tb)
            self.handle, self.parent_handle = hwnd, tb
            self.last = None
            self.position()
            win32gui.ShowWindow(hwnd, win32con.SW_SHOWNOACTIVATE)
            return win32gui.GetParent(hwnd) == tb
        except Exception:
            self.detach()
            return False

    def detach(self):
        self.hide()
        if self.handle and win32gui.IsWindow(self.handle):
            try:
                win32gui.SetParent(self.handle, 0)
                flags = win32gui.GetWindowLong(self.handle, win32con.GWL_STYLE)
                flags = (flags & ~win32con.WS_CHILD) | win32con.WS_POPUP
                if flags > 0x7fffffff:
                    flags -= 0x100000000
                win32gui.SetWindowLong(self.handle, win32con.GWL_STYLE, flags)
            except Exception:
                pass
        self.handle = self.parent_handle = None

    def position(self):
        info = taskbar()
        if not info or not self.handle:
            return
        _, (x, y, x2, y2), tray = info
        scale = self.devicePixelRatioF()
        tw = QFontMetrics(font(12, True)).horizontalAdvance(self.summary)
        width = min(tray-x-10, round(max(184, min(350, tw+37))*scale))
        height = min(y2-y-4, round(31*scale))
        offset = self.ctrl.cfg.get('bar_offset', 8)
        left = max(4, tray-x-width-max(4, offset))
        geometry = left, (y2-y-height)//2, width, height
        if self.last != geometry:
            win32gui.MoveWindow(self.handle, *geometry, True)
            self.last = geometry
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = PALETTES[1]
        p.fillRect(self.rect(), QColor(c['card']))
        rect(p, 0.5, 0.5, self.width()-1, self.height()-1, c['card'], 4, c['stroke'])
        rect(p, 10, (self.height()-7)/2, 7, 7, c[self.color], 3.5)
        p.setFont(font(12, True))
        p.setPen(QColor(c['fg']))
        p.drawText(QRectF(25, 0, self.width()-28, self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.summary)
        p.end()

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton:
            self.ctrl.settings()
        elif e.button() == Qt.LeftButton:
            self.drag = win32gui.GetCursorPos()[0], self.ctrl.cfg['bar_offset']
            self.moved = False

    def mouseMoveEvent(self, e):
        if self.drag:
            dx = win32gui.GetCursorPos()[0] - self.drag[0]
            if abs(dx) > 4:
                self.moved = True
            if self.moved:
                max_offset = max(4, taskbar()[2] - taskbar()[1][0] - self.last[2] - 4)
                self.ctrl.cfg['bar_offset'] = min(max_offset, max(4, self.drag[1] - dx))
                self.position()
                if self.ctrl.board.isVisible():
                    self.popup()

    def mouseReleaseEvent(self, e):
        if self.drag is None:
            return
        self.drag = None
        if self.moved:
            self.ctrl.commit(self.ctrl.cfg)
        else:
            self.ctrl.pinned = not self.ctrl.pinned
            if self.ctrl.pinned:
                self.popup()
            else:
                self.ctrl.board.hide()
            self.ctrl.board.update()

    def popup(self):
        b = self.ctrl.board
        screen = b.screen().availableGeometry()
        info = taskbar()
        if self.handle and win32gui.IsWindow(self.handle) and info:
            l, t, r, bottom = win32gui.GetWindowRect(self.handle)
            scale = self.devicePixelRatioF()
            x = round((l+r)/2/scale-b.width()/2)
            y = screen.bottom()-b.height()-5 if t > b.height()*scale else screen.top()+5
        else:
            x, y = screen.right()-b.width()-6, screen.bottom()-b.height()-6
        b.move(max(screen.left()+4, min(x, screen.right()-b.width()-5)), max(screen.top(), y))
        if not b.isVisible():
            b.show()
            b.raise_()
        self.away = None

    def tick(self):
        b = self.ctrl.board
        now = time.monotonic()
        if now >= self.check_at:
            self.check_at = now + 1.5
            info = taskbar()
            if not info or self.parent_handle != info[0] or not self.handle or not win32gui.IsWindow(self.handle):
                self.detach()
                if not self.attach():
                    self.ctrl.window_fallback()
                    return
            self.position()
        if not self.handle or not win32gui.IsWindow(self.handle):
            return
        mx, my = win32gui.GetCursorPos()
        def inside(hwnd, margin):
            l, t, r, bot = win32gui.GetWindowRect(hwnd)
            return l-margin <= mx <= r+margin and t-margin <= my <= bot+margin
        if inside(self.handle, 2) and not self.drag:
            if not b.isVisible():
                self.popup()
            self.away = None
        elif self.ctrl.pinned or self.ctrl.busy or (b.isVisible() and inside(int(b.winId()), 9)):
            self.away = None
        elif b.isVisible():
            if not self.away:
                self.away = now
            elif now-self.away > .38:
                b.hide()
                self.away = None
