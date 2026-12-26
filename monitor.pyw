"""Windows multi-server traffic monitor."""
import ctypes
import os
import sys
import time
from collections import deque
from pathlib import Path
import win32event

if not getattr(sys, 'frozen', False):
    sys.path.insert(0, str(Path(__file__).resolve().parent / '.buildtools'))

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication, QMessageBox, QMenu

import server
import startup
from traffic import CONFIG, STYLES, PERIODS, Fleet, Line, history, fmt, load_config, save_config, initial, summarize, address, profile
from dashboard import Dashboard
from dialogs import ProfileEditor, QuotaForm, Login, History, TopUp, skin
from dock import Dock


class Controller:
    def __init__(self, app, cfg, testing=False):
        self.app = app
        self.cfg = cfg
        self.testing = testing
        self.fleet = Fleet(cfg['servers'])
        self.pinned = False
        self.busy = 0
        self.finished = False
        self.samples = deque(maxlen=60)
        self.pending = deque()
        self.next_sample = 0
        self.show_event = None
        self.members = ()
        self.save_retry = 0
        self.board = Dashboard(self)
        self.dock = Dock(self)
        self.timer = QTimer()
        self.timer.timeout.connect(self.poll)
        self.board.layout_view()
        self.dock.update_summary()

    def launch(self):
        for s in self.fleet.lines.values():
            self.fleet.start(s)
        self.show_mode()
        self.timer.start(150)
        if not self.fleet.lines or all(s.state == 'login' for s in self.fleet.lines.values()):
            self.reveal()
            if len(self.fleet.lines) == 1:
                s = next(iter(self.fleet.lines.values()))
                QTimer.singleShot(100, lambda: self.action('login', s))

    def modal(self, callback):
        self.busy += 1
        try:
            return callback()
        finally:
            self.busy -= 1
            self.dock.away = None

    def info(self, title, text, confirm=False):
        msg = QMessageBox(self.board if self.board.isVisible() else None)
        msg.setStyleSheet(skin(self.board.c))
        msg.setWindowTitle(title)
        msg.setTextFormat(Qt.PlainText)
        msg.setText(text)
        msg.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        if confirm:
            yes = msg.addButton('确认', QMessageBox.AcceptRole)
            no = msg.addButton('取消', QMessageBox.RejectRole)
            msg.setDefaultButton(no)
        else:
            yes = msg.addButton('知道了', QMessageBox.AcceptRole)
        self.modal(msg.exec)
        return msg.clickedButton() is yes

    def commit(self, cfg):
        if not self.testing:
            try:
                save_config(cfg)
            except Exception as exc:
                self.info('保存配置失败', str(exc))
                return False
        self.cfg.update(cfg)
        return True

    def store(self, p):
        profiles = self.cfg['servers'][:]
        for i, old in enumerate(profiles):
            if old['id'] == p['id']:
                profiles[i] = p
                break
        else:
            profiles.append(p)
        if not self.commit(dict(self.cfg, servers=profiles)):
            return False
        if p['id'] in self.fleet.lines:
            line = self.fleet.lines[p['id']]
            line.p = p
            if not p.get('extra_gb') or p.get('recharge') or p.get('plan_month') == line.server_month or p.get('rule','').endswith('reset'):
                line.plan_warning = ''
            line.plan_dirty = False
        else:
            self.fleet.lines[p['id']] = Line(p)
        return True

    def refresh(self, layout=False):
        if layout:
            self.board.layout_view()
        members = tuple((s.p['id'], s.p['host'], s.p['port']) for s in self.fleet.lines.values() if s.online)
        if members != self.members:
            self.members = members
            self.samples.clear()
            self.next_sample = 0
        self.dock.update_summary()
        if self.dock.handle:
            self.dock.position()
            if layout and self.board.isVisible():
                self.dock.popup()
        self.board.update()

    def reveal(self):
        if self.dock.handle:
            self.dock.popup()
        else:
            self.board.showNormal()
            self.board.raise_()

    def show_mode(self):
        b = self.board
        b.hide()
        if self.dock.handle:
            self.dock.detach()
        self.refresh(True)
        if self.cfg['ui_mode'] == 'taskbar':
            b.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
            b.setAttribute(Qt.WA_ShowWithoutActivating, True)
            if self.dock.attach():
                if self.pinned:
                    self.dock.popup()
                return
        self.window_fallback()

    def window_fallback(self):
        self.cfg['ui_mode'] = 'window'
        if self.dock.handle:
            self.dock.detach()
        b = self.board
        b.setAttribute(Qt.WA_ShowWithoutActivating, False)
        b.setWindowFlags(Qt.Window | Qt.WindowMinimizeButtonHint | Qt.WindowCloseButtonHint |
                         (Qt.WindowStaysOnTopHint if self.pinned else Qt.Widget))
        b.move(b.screen().availableGeometry().center() - b.rect().center())
        b.show()
        b.raise_()

    def menu(self):
        menu = QMenu(self.board)
        menu.setStyleSheet(skin(self.board.c))
        return menu

    def choose(self, menu):
        act = self.modal(lambda: menu.exec(QCursor.pos()))
        key = act.data() if act else None
        menu.deleteLater()
        return key

    @staticmethod
    def option(menu, title, value, checked=None):
        action = menu.addAction(title)
        action.setData(value)
        if checked is not None:
            action.setCheckable(True)
            action.setChecked(checked)

    def settings(self):
        menu, opt = self.menu(), self.option
        is_dock = self.cfg['ui_mode'] == 'taskbar'
        opt(menu, '新增服务器…', 'add')
        styles = menu.addMenu('外观布局')
        for i, name in enumerate(STYLES):
            opt(styles, name, 'style'+str(i), self.cfg['style'] == i)
        sources = menu.addMenu('任务栏显示')
        opt(sources, '全部服务器汇总', 'pill:all', self.cfg['pill'] == 'all')
        for s in self.fleet.lines.values():
            sid = s.p['id']
            opt(sources, s.p['name'] + '  ·  ' + address(s.p), 'pill:'+sid, self.cfg['pill'] == sid)
        opt(menu, '固定展开' if is_dock else '窗口置顶', 'pin', self.pinned)
        opt(menu, '切换为独立窗口' if is_dock else '嵌入任务栏', 'mode')
        if is_dock:
            opt(menu, '重置任务栏位置', 'reset')
        if self.fleet.lines:
            quick = menu.addMenu('服务器详情与充值')
            for s in self.fleet.lines.values():
                opt(quick, s.p['name'] + '  ·  ' + address(s.p), 'view:' + s.p['id'])
        menu.addSeparator()
        opt(menu, '开机自动启动', 'autostart', startup.is_autostart_enabled())
        opt(menu, '打开系统启动设置…', 'startup')
        opt(menu, '退出', 'exit')
        key = self.choose(menu)
        if key:
            self.action(key)

    def line_menu(self, s):
        menu, opt = self.menu(), self.option
        opt(menu, '查看详情', 'view:'+s.p['id'])
        opt(menu, '编辑服务器 / 更改 IP…', 'edit')
        if s.p['enabled']:
            opt(menu, '重新登录…' if s.online else '登录…', 'login')
            opt(menu, '暂停监控', 'pause')
        else:
            opt(menu, '恢复监控', 'pause')
        menu.addSeparator()
        opt(menu, '基础流量与额外套餐…', 'quota')
        opt(menu, '追加额外流量…', 'topup')
        opt(menu, '自定义充值周期（从零开始）…', 'recharge')
        opt(menu, '充值历史…', 'history')
        if s.p.get('recharge'):
            opt(menu, '恢复按月统计…', 'clear')
        if s.needs:
            opt(menu, '安装或启用 vnStat…', 'setup')
        menu.addSeparator()
        opt(menu, '清除该服务器的登录凭据…', 'forget')
        opt(menu, '移除服务器…', 'remove')
        key = self.choose(menu)
        if key:
            self.action(key, s)

    def editor(self, line):
        self.reveal()
        form = ProfileEditor(self.board, self.cfg, line)
        if not self.modal(form.exec):
            form.deleteLater()
            return
        p = form.result_profile
        password = form.password.text()
        form.password.clear()
        keep = form.remember.isChecked()
        form.deleteLater()
        changed = not line or server.credential(line.p) != server.credential(p)
        if not self.store(p):
            return
        sid = p['id']
        if changed and line:
            self.fleet.stop_one(line)
            self.fleet.lines[sid] = Line(p)
        s = self.fleet.lines[sid]
        if changed or password:
            self.fleet.start(s, password or None, keep)
        if not line:
            self.board.focus_id = None
            self.refresh(True)
            self.board.scroller.setValue(self.board.scroller.maximum())
            self.action('pick:'+sid)
        self.refresh(True)

    def login(self, s):
        if not s.p['enabled']:
            self.action('pause', s)
            return
        self.reveal()
        form = Login(self.board, s)
        if self.modal(form.exec):
            self.fleet.start(s, form.password.text(), form.remember.isChecked())
        form.password.clear()
        form.deleteLater()

    def verify(self, s, task, pin):
        if s.task is not task:
            return
        p = s.p
        prompt = (f"{p['name']}   {address(p)}\n\n首次连接，请与服务商提供的 SSH 主机指纹核对。\n"
                  + pin.split()[0] + '\n' + server.fingerprint(pin) +
                  '\n\n确认一致后将保存指纹并登录。若无法核实，请取消。')
        ok = self.info('验证服务器身份', prompt, True)
        if ok and self.store(dict(p, pin=pin)):
            self.fleet.start(s, task.password, task.keep)
        else:
            self.fleet.stop_one(s)
            s.change('login', '尚未确认服务器指纹，请核实后重新登录。')

    def delete_secret(self, s):
        try:
            server.forget_password(server.credential(s.p))
        except Exception as exc:
            self.info('清除凭据失败', str(exc))
            return False
        return True

    def action(self, key, s=None):
        b = self.board
        if not s:
            s = self.fleet.lines.get(b.focus_id)
        if key.startswith('pick:'):
            sid = key.split(':', 1)[1]
            if sid in self.fleet.lines or sid == 'all':
                if self.commit(dict(self.cfg, selected=sid)):
                    b.select_ip(sid)
        elif key in ('chips_prev', 'chips_next'):
            b.first_chip = max(0, b.first_chip + (1 if key == 'chips_next' else -1))
        elif key in ('package0', 'package1'):
            target = s or b.selected
            if not self.fleet.lines:
                self.editor(None)
                return
            if not target and len(self.fleet.lines) == 1:
                target = next(iter(self.fleet.lines.values()))
            if not target:
                menu = self.menu()
                for item in self.fleet.lines.values():
                    self.option(menu, item.p['name']+'  ·  '+address(item.p), item.p['id'])
                sid = self.choose(menu)
                if not sid:
                    return
                self.action('pick:'+sid)
                target = self.fleet.lines[sid]
            self.action('extra' if key=='package1' else 'quota',target)
        elif key.startswith('view:'):
            b.focus_id = key.split(':')[1]
            self.refresh(True)
            self.reveal()
        elif key == 'back':
            b.focus_id = None
            self.refresh(True)
        elif key.startswith('menu:'):
            self.line_menu(self.fleet.lines[key.split(':')[1]])
        elif key == 'settings':
            self.settings()
        elif key == 'period':
            menu = self.menu()
            for i, title in enumerate(PERIODS):
                self.option(menu, title + ('速率' if i == 0 else '用量' if i != 4 else ''), i, self.cfg['period'] == i)
            selected = self.choose(menu)
            if selected is not None:
                self.commit(dict(self.cfg, period=selected))
        elif key.startswith('style'):
            if self.commit(dict(self.cfg, style=int(key[-1]))):
                self.refresh(True)
        elif key.startswith('pill:'):
            self.commit(dict(self.cfg, pill=key.split(':')[1]))
        elif key == 'pin':
            self.pinned = not self.pinned
            if self.dock.handle:
                if self.pinned:
                    self.dock.popup()
            else:
                b.setWindowFlag(Qt.WindowStaysOnTopHint, self.pinned)
                b.show()
        elif key == 'mode':
            mode = 'window' if self.cfg['ui_mode'] == 'taskbar' else 'taskbar'
            if self.commit(dict(self.cfg, ui_mode=mode)):
                self.show_mode()
        elif key == 'reset':
            self.commit(dict(self.cfg, bar_offset=8))
        elif key == 'autostart':
            try:
                startup.set_autostart(not startup.is_autostart_enabled())
            except Exception as exc:
                self.info('设置开机启动失败', str(exc))
        elif key == 'startup':
            try:
                os.startfile('ms-settings:startupapps')
            except Exception:
                self.info('启动设置', '请打开 Windows 设置 → 应用 → 启动。')
        elif key in ('first', 'add', 'edit'):
            self.editor(s if key == 'edit' else None)
        elif key == 'hide' and self.dock.handle:
            self.pinned = False
            b.hide()
        elif key == 'exit':
            self.close()
            return
        elif s:
            if key == 'line_menu':
                self.line_menu(s)
            elif key == 'login':
                self.login(s)
            elif key == 'pause':
                if self.store(dict(s.p, enabled=not s.p['enabled'])):
                    prev = s.task
                    if prev and s.p['enabled']:
                        self.fleet.start(s, prev.password, prev.keep)
                    else:
                        self.fleet.start(s)
                    if s.state == 'login':
                        self.login(s)
            elif key == 'history':
                dlg = History(b, s)
                self.modal(dlg.exec)
                dlg.deleteLater()
            elif key in ('quota', 'extra', 'recharge', 'topup'):
                if key == 'recharge' and (not s.online or not s.eff):
                    self.info('尚未取得读数', '请连接该服务器，等待读取流量后再记录充值。')
                    return
                dlg = TopUp(b,s) if key=='topup' else QuotaForm(b, s, key == 'recharge')
                if key=='extra':
                    dlg.extra.setFocus()
                    dlg.extra.selectAll()
                if self.modal(dlg.exec):
                    self.store(dlg.result_profile)
                dlg.deleteLater()
            elif key == 'clear':
                if self.info('恢复按月统计', '结束当前充值周期并存入历史？剩余流量将重新按本月用量计算。', True):
                    self.store(s.recharge(s.p.get('gb'), s.p['unit'], clear=True))
            elif key == 'setup' and s.online and s.task and s.needs:
                if self.info('配置 vnStat', '在 ' + address(s.p) +
                             ' 上安装或启用 vnStat，并设置随服务器启动？\n需具备管理权限，自动安装适用于 Debian / Ubuntu。', True):
                    if s.task:
                        s.task.install.set()
            elif key == 'forget':
                if self.info('清除登录凭据', '停止监控并删除 ' + address(s.p) + ' 在 Windows 中保存的密码？', True):
                    if self.delete_secret(s):
                        self.fleet.stop_one(s)
                        s.change('login', '请登录服务器')
            elif key == 'remove':
                if self.info('移除服务器', '从本机移除 ' + address(s.p) +
                             ' 的监控配置、充值记录和已保存的登录凭据？\n服务器本身不受影响。', True):
                    sid = s.p['id']
                    pill = 'all' if self.cfg['pill'] == sid else self.cfg['pill']
                    selected = 'all' if self.cfg.get('selected') == sid else self.cfg.get('selected', 'all')
                    data = dict(self.cfg, servers=[p for p in self.cfg['servers'] if p['id'] != sid], pill=pill, selected=selected)
                    if self.commit(data):
                        self.fleet.stop_one(s)
                        self.delete_secret(s)
                        del self.fleet.lines[sid]
                        b.focus_id = None
                        self.refresh(True)
            elif key == 'status':
                self.info(s.p['name'], address(s.p) + '\n' + s.msg +
                          (time.strftime('\n最后更新 %H:%M:%S', time.localtime(s.updated)) if s.updated else ''))
        self.refresh()

    def poll(self):
        if self.show_event and win32event.WaitForSingleObject(self.show_event, 0) == win32event.WAIT_OBJECT_0:
            if self.dock.handle:
                self.pinned = True
            self.reveal()
            self.board.update()
        dirty = False
        for s, kind, data in self.fleet.process():
            dirty = True
            if kind in ('warning', 'verify'):
                self.pending.append((s, s.task, kind, data))
        if dirty:
            pending_saves = [s for s in self.fleet.lines.values() if s.plan_dirty]
            if pending_saves and not self.busy and time.monotonic() >= self.save_retry:
                self.save_retry = time.monotonic() + 90
                if self.commit(self.cfg):
                    self.save_retry = 0
                    for item in pending_saves:
                        item.plan_dirty = False
            speeds = summarize(self.fleet.lines.values())[:2]
            now = time.monotonic()
            if speeds[0] is not None and now >= self.next_sample:
                self.samples.append(speeds)
                self.next_sample = now + 2.8
            if speeds[0] is None:
                self.samples.clear()
            self.refresh()
        if self.pending and not self.busy:
            s, task, kind, data = self.pending.popleft()
            if task is s.task and self.fleet.lines.get(s.p['id']) is s:
                if kind == 'verify':
                    self.verify(s, task, data)
                else:
                    self.info(s.p['name'], data)
                self.refresh()
        if self.dock.handle:
            self.dock.tick()

    def close(self):
        if self.finished:
            return
        self.finished = True
        self.timer.stop()
        self.fleet.close()
        self.dock.detach()
        self.app.quit()


def check(app, live=False):
    cfg = load_config() if live else initial()
    if not live:
        assert not cfg['servers']
        empty = Controller(app, cfg, True)
        assert not empty.board.grab().isNull()
        assert not ProfileEditor(empty.board, cfg).grab().isNull()
        cfg['servers'] = [profile('测试', '192.0.2.1', 22, 'demo', 4000, 'GB', [])]
    elif not cfg['servers']:
        raise RuntimeError('没有已配置的服务器')
    ctrl = Controller(app, cfg, True)
    line = next(iter(ctrl.fleet.lines.values()))
    if live:
        ctrl.fleet.start(line)
        deadline = time.monotonic()+45
        try:
            while time.monotonic() < deadline:
                list(ctrl.fleet.process())
                if line.state in ('login', 'error', 'key'):
                    raise RuntimeError(line.msg)
                if line.online and line.speed[0] is not None and line.day and line.month:
                    break
                time.sleep(.15)
            else:
                raise TimeoutError('未取得两次有效采样')
        finally:
            ctrl.fleet.close()
    else:
        line.update(('eth0', (15, 9), [(1, 2), (3000, 5000), (4000, 6000)],
                     (30000, 40000), 'vnstat', 'vnStat', False))
        assert line.used == 8000 and line.left == 4000e9-8000
    for style in range(3):
        ctrl.action('style' + str(style))
        assert not ctrl.board.grab().isNull()
    ctrl.board.focus_id = line.p['id']
    ctrl.refresh(True)
    assert not ctrl.board.grab().isNull()
    assert not ProfileEditor(ctrl.board, cfg, line).grab().isNull()
    ctrl.close()
    print('OK')


def main():
    if '--cleanup-startup' in sys.argv:
        startup.cleanup_installed_autostart()
        return 0
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName('线路流量监控')
    if '--test' in sys.argv or '--check-live' in sys.argv:
        check(app, '--check-live' in sys.argv)
        return 0
    api = ctypes.windll.kernel32
    api.CreateMutexW.restype = ctypes.c_void_p
    show_event = win32event.CreateEvent(None, False, False, r'Local\TrafficMonitor_Show_v2')
    mutex = api.CreateMutexW(None, False, r'Local\TrafficMonitor_Desktop_v2')
    if api.GetLastError() == 183:
        win32event.SetEvent(show_event)
        return 0
    try:
        cfg = load_config()
        if not CONFIG.exists():
            save_config(cfg)
    except Exception as exc:
        QMessageBox.critical(None, '无法打开监控配置', f'{CONFIG}\n{exc}\n原始文件已保留。')
        return 1
    ctrl = Controller(app, cfg)
    ctrl.show_event = show_event
    ctrl.launch()
    result = app.exec()
    if mutex:
        api.CloseHandle(ctypes.c_void_p(mutex))
    return result


if __name__ == '__main__':
    sys.exit(main())
