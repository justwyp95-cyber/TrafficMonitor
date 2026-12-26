"""Local regression checks. No contact with a real host or edits to existing profiles."""
from contextlib import nullcontext
import json
from pathlib import Path
import runpy
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import patch, Mock
import uuid

import paramiko
import server
import plans
from plans import GB
from traffic import (Fleet, Line, Sampler, bar_summary, fmt, history, initial, load_config, parse_quota,
                     profile, save_config, summarize)

main = runpy.run_path('monitor.pyw')
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from dialogs import ProfileEditor, QuotaForm, TopUp

Controller = main['Controller']
app = QApplication([])
app.setQuitOnLastWindowClosed(False)
_TEST_KEY = paramiko.ECDSAKey.generate()
TEST_PIN = _TEST_KEY.get_name() + ' ' + _TEST_KEY.get_base64()


def profiles(n=3):
    return [profile('测试' + str(i), f'192.0.2.{i+1}', 22, 'user', 100, 'GB', []) for i in range(n)]


def sample(n=1):
    return ('eth0', (n, 2*n), [(n, n), (n*3, n*4), (n*4, n*5)], (10*n, 11*n), 'vnstat', 'OK', False)


class ConfigTests(unittest.TestCase):
    def test_upgrade(self):
        with (tempfile.TemporaryDirectory() as tmp,
              patch.object(server, 'host', '198.51.100.1'),
              patch.object(server, 'port', 2222),
              patch.object(server, 'ORIGINAL_PIN', TEST_PIN),
              patch.object(server, 'target', 'TrafficMonitor/198.51.100.1:2222')):
            path = Path(tmp) / 'servers.json'
            old = path.with_name('quota.json')
            original = dict(unit='TB', gb=4500, ui_mode='window', bar_offset=209, history=[dict(at='a', end='b')],
                            recharge=dict(at='2026-12-25', rx=1000, tx=3000, src='vnstat'))
            text = json.dumps(original)
            old.write_text(text)
            cfg = load_config(path)
            p = cfg['servers'][0]
            for k in ('unit','gb','recharge','history'):
                self.assertEqual(original[k], p[k])
            self.assertEqual(server.credential(p), server.target)
            self.assertEqual(p['pin'], server.ORIGINAL_PIN)
            cfg['servers'] += profiles()
            cfg['pill'] = cfg['servers'][1]['id']
            cfg['style'] = 2
            save_config(cfg, path)
            self.assertEqual(load_config(path), cfg)
            self.assertEqual(old.read_text(), text)
            self.assertNotIn('password', path.read_text())
            path.write_text('{')
            self.assertRaises(ValueError, load_config, path)
            self.assertEqual(path.read_text(), '{')

    def test_validation(self):
        p = profiles()[0]
        for addr, port in [('0.0.0.0', 22),('224.0.0.1', 22), ('x', 1), ('10.0.1.1', 65536),
                           (p['host'], 22), ('192.0.2.5', '22.5')]:
            with self.assertRaises(ValueError):
                profile('', addr, port, 'root', None, 'TB', [p])
        v6 = profile('', '2001:0db8:0:0::1', 65535, 'user', None, 'GB', [])
        self.assertEqual(v6['host'], '2001:db8::1')
        self.assertEqual(parse_quota('1.5', 'TB'), 1500)
        for bad in ('-1', '0', 'nan', 'inf', 'abcd'):
            self.assertRaises(ValueError, parse_quota, bad, 'GB')

    def test_secret_isolation(self):
        p1, p2 = profiles(2)
        k1, k2 = [server.credential(p) for p in (p1,p2)]
        self.assertNotEqual(k1, k2)
        self.assertNotEqual(k1, server.credential(dict(p1, host='192.0.2.100')))
        self.assertNotEqual(k1, server.credential(dict(p1, user='other')))
        self.assertNotEqual(k1, server.credential(dict(p1, port=2222)))
        try:
            server.save_password('示例✨', k1, 'user')
            server.save_password('测试二', k2, 'user')
            self.assertEqual(server.read_password(k1), '示例✨')
            self.assertEqual(server.read_password(k2), '测试二')
        finally:
            server.forget_password(k1)
            server.forget_password(k2)

    def test_new_key_requires_confirmation(self):
        key = paramiko.PKey.from_type_string(_TEST_KEY.get_name(), server.base64.b64decode(TEST_PIN.split()[1]))
        with self.assertRaises(server.VerifyKey):
            server.RequestApproval().missing_host_key(None, None, key)
        with patch('paramiko.SSHClient.connect') as connect:
            p = dict(profiles(1)[0], pin=TEST_PIN)
            with server.connect('test', p) as ssh:
                self.assertEqual(ssh.get_host_keys()[p['host']][_TEST_KEY.get_name()], key)
            self.assertEqual(connect.call_args.args[:3], (p['host'],22,'user'))

    def test_history(self):
        d = dict(date=dict(year=2026,month=12,day=19),rx=1000,tx=2000)
        raw = json.dumps(dict(interfaces=[dict(traffic=dict(day=[d],month=[d],total=d))]))
        self.assertEqual(history(raw,'2026-12-19'), ([(1000,2000)]*2,(1000,2000)))
        self.assertEqual(history(raw,'2027-01-01')[0], [None,None])

    def test_line_accounting(self):
        a,b = map(Line, profiles(2))
        a.update(sample(10))
        b.update(sample(20))
        self.assertEqual(summarize([a,b]), (30,60,60,210))
        a.p = a.recharge(.0000001,'GB')
        self.assertEqual(a.used,0)
        a.update(sample(16))
        self.assertEqual(a.used,126)
        self.assertEqual(a.left,-26)
        self.assertIn('超 26 B',bar_summary([a,b], a.p['id'])[0])
        self.assertEqual(b.used,140)
        a.p = a.recharge(3,'GB')
        self.assertEqual(a.p['history'][0]['used'],126)
        self.assertEqual(b.p['history'],[])
        a.src = 'nic'
        self.assertIsNone(a.used)
        a.change('error','offline')
        self.assertEqual(summarize([a,b]),(20,40,40,140))
        self.assertRaises(ValueError, a.recharge, 4,'GB')
        self.assertIn('1/2', bar_summary([a,b],'all')[0])


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.p = dict(profiles(1)[0],gb=1000, extra_gb=500,extra_unit='GB',
                      plan_month='2026-12',rule='base_carry')

    def test_base_then_extra_and_overrun(self):
        for value, base, extra, over in [(0,0,0,0), (800,800,0,0), (1000,1000,0,0),
                                        (1200,1000,200,0), (1500,1000,500,0), (1550,1000,500,50)]:
            result = plans.split(self.p,value*GB)
            self.assertEqual((result.base_used,result.extra_used,result.over), (base*GB,extra*GB,over*GB))
            self.assertEqual(result.used,value*GB)
        self.assertIsNone(plans.split(self.p,None).used)

    def test_month_rollover_idle_months_and_restart(self):
        p = self.p
        ledger = {'2026-12':1200*GB,'2027-01':850*GB,'2027-02':1100*GB}
        self.assertTrue(plans.advance(p, '2027-01', ledger))
        result = plans.split(p,0)
        self.assertEqual((result.base_used,result.extra_used,result.limit-result.used), (0,200*GB,1300*GB))
        self.assertFalse(plans.advance(p, '2027-01', ledger))
        with tempfile.TemporaryDirectory() as temp:
            config = dict(initial(),servers=[p],selected=p['id'])
            path = Path(temp)/'servers.json'
            save_config(config, path)
            saved = load_config(path)
            self.assertEqual(saved['selected'],p['id'])
            p = saved['servers'][0]
        self.assertTrue(plans.advance(p, '2027-03', ledger))
        self.assertEqual(p['prior_bytes'], 300*GB)
        result = plans.split(p, 1150*GB)
        self.assertEqual((result.base_used,result.extra_used,result.limit-result.used),(1000*GB,450*GB,50*GB))
        self.assertFalse(plans.advance(p, '2027-03', ledger))

    def test_missing_history_and_manual_balance(self):
        s = Line(self.p)
        data = (*sample(),'2027-01',{})
        s.update(data)
        self.assertIn('2026-12', s.plan_warning)
        self.assertIsNone(s.left)
        self.assertEqual(s.p['plan_month'],'2026-12')
        cfg = dict(initial(), servers=[self.p])
        ctrl = Controller(app, cfg, True)
        s = next(iter(ctrl.fleet.lines.values()))
        s.update(data)
        f = QuotaForm(ctrl.board, s)
        f.prior.setText('220')
        f.accept()
        self.assertTrue(ctrl.store(f.result_profile))
        self.assertFalse(s.plan_warning)
        self.assertEqual(s.left,1280*GB-7)
        s.update(data)
        self.assertEqual(s.left,1280*GB-7)
        ctrl.close()

    def test_monthly_history_and_independent_persistence(self):
        items=[dict(date=dict(year=2026,month=12),rx=920*GB,tx=280*GB),
               dict(date=dict(year=2027,month=1),rx=3*GB,tx=2*GB)]
        raw = json.dumps(dict(interfaces=[dict(traffic=dict(month=items))]))
        hist, _, ledger=history(raw, '2027-01-02', with_months=True)
        self.assertEqual(hist[1],(3*GB,2*GB))
        cfg = dict(initial(), servers=[self.p,dict(profiles(1)[0],gb=1000,host='192.0.2.33')])
        ctrl=Controller(app,cfg,True)
        s,t=ctrl.fleet.lines.values()
        data=list(sample())
        data[2][1]=hist[1]
        s.task=Sampler(ctrl.fleet.events,s.p,'example',False)
        s.task.send('data', (*data,'2027-01',ledger))
        with patch.object(ctrl,'commit',wraps=ctrl.commit) as write:
            ctrl.poll()
            write.assert_called_once()
            self.assertEqual(s.left,1295*GB)
            self.assertFalse(s.plan_dirty)
            self.assertNotIn('prior_bytes',t.p)
            s.task.send('data', (*data,'2027-01',ledger))
            ctrl.poll()
            write.assert_called_once()
        ctrl.close()

    def test_other_rules(self):
        reset = dict(self.p, rule='base_reset')
        self.assertFalse(plans.advance(reset,'2027-01',{'2026-12':1200*GB}))
        self.assertEqual(plans.split(reset,0).used,0)
        first = dict(self.p, rule='extra_carry',prior_bytes=150*GB)
        result = plans.split(first,450*GB)
        self.assertEqual((result.extra_used,result.base_used),(500*GB,100*GB))


class ConcurrencyTests(unittest.TestCase):
    def test_workers(self):
        fleet = Fleet(profiles(4))
        items = list(fleet.lines.values())
        barrier = threading.Barrier(4, timeout=4)
        def connect(password,p):
            barrier.wait()
            if p == items[2].p:
                raise paramiko.AuthenticationException()
            if p == items[3].p:
                raise OSError()
            return nullcontext(int(p['host'].split('.')[-1]))
        def run(index, cmd):
            if cmd.startswith('ip '):return 'eth0'
            if cmd.startswith('if '):return 'missing'
            if cmd.startswith('cat '):return f'{index} {index*2} 123.3 2026-12-19'
            raise AssertionError(cmd)
        with patch.object(server,'connect',connect),patch.object(server,'run',run),patch.object(server,'save_password',side_effect=OSError()):
            try:
                for s in items:
                    fleet.start(s,'dummy',s is items[0])
                deadline = time.monotonic()+5
                kinds = []
                while time.monotonic()<deadline and any(s.state == 'connecting' for s in items):
                    kinds.extend(k for _,k,_ in fleet.process())
                    time.sleep(.025)
                self.assertIn('warning', kinds)
                self.assertEqual([s.state for s in items],['ok','ok','login','error'])
                self.assertEqual(items[0].nic,(1,2))
                self.assertEqual(items[1].nic,(2,4))
                old = items[0].task
                fleet.stop_one(items[0])
                items[0].p['host']='192.0.2.250'
                fleet.events.put((old, 'data', sample(999)))
                fleet.events.put((old, 'remember', None))
                self.assertEqual(list(fleet.process()), [])
                self.assertEqual(items[0].nic,(1,2))
            finally:
                fleet.close()

    def test_mock_auth_and_pin(self):
        cfg = dict(initial(), servers=profiles(1))
        ctrl = Controller(app, cfg, testing=True)
        s = next(iter(ctrl.fleet.lines.values()))
        s.task = Sampler(ctrl.fleet.events,s.p,'temporary',True)
        with patch.object(ctrl,'info',return_value=False), patch.object(ctrl.fleet,'start') as start:
            ctrl.verify(s,s.task,TEST_PIN)
            start.assert_not_called()
            self.assertNotIn('pin',s.p)
            self.assertEqual(s.state,'login')
        s.task = Sampler(ctrl.fleet.events,s.p,'temporary',True)
        with patch.object(ctrl,'info',return_value=True), patch.object(ctrl.fleet,'start') as start:
            ctrl.verify(s,s.task,TEST_PIN)
            start.assert_called_once_with(s,'temporary',True)
            self.assertEqual(s.p['pin'],TEST_PIN)
            self.assertNotIn('temporary',json.dumps(cfg))
        ctrl.close()


class GuiTests(unittest.TestCase):
    def setUp(self):
        self.ctrl = Controller(app, dict(initial(), servers=profiles(2)), testing=True)
        self.board = self.ctrl.board
        self.s = next(iter(self.ctrl.fleet.lines.values()))
        self.s.update(sample())

    def tearDown(self):
        self.ctrl.close()

    def test_click_layouts_and_detail(self):
        def click(key):
            self.board.grab()
            box = next(r for r,k,_ in self.board.actions if k==key)
            QTest.mouseClick(self.board, Qt.LeftButton, Qt.NoModifier, box.center().toPoint())
        for i in (0,1,2):
            click('style'+str(i))
            self.assertEqual(self.ctrl.cfg['style'],i)
            with patch.object(self.ctrl,'reveal'):
                click('view:'+self.s.p['id'])
            self.assertEqual(self.board.focus_id,self.s.p['id'])
            click('back')
            self.assertIsNone(self.board.focus_id)
        for p in profiles(12)[2:]:
            self.ctrl.store(p)
        self.ctrl.refresh(True)
        self.assertGreater(self.board.scroller.maximum(), 0)
        self.board.scroller.setValue(self.board.scroller.maximum())
        self.board.grab()

    def test_add_edit_pause_remove(self):
        ctrl = self.ctrl
        def fill():
            f = app.activeModalWidget()
            f.host.setText('203.0.113.92')
            f.name.setText('东京')
            f.port.setText('2022')
            f.gb.setText('2.5')
            f.unit.setCurrentText('TB')
            f.accept()
        with patch.object(ctrl,'reveal'), patch.object(server,'read_password',side_effect=OSError()):
            QTimer.singleShot(0,fill)
            ctrl.action('add')
        self.assertEqual(len(ctrl.cfg['servers']),3)
        p = ctrl.cfg['servers'][-1]
        added = ctrl.fleet.lines[p['id']]
        self.assertEqual((p['gb'],p['port'],p['name']),(2500,2022,'东京'))
        self.assertEqual(added.state,'login')
        def edit():
            f = app.activeModalWidget()
            f.host.setText('203.0.113.173')
            f.accept()
            if f.isVisible():
                f.password.setText('temporary')
                f.accept()
        with patch.object(ctrl,'reveal'), patch.object(ctrl.fleet,'start') as start:
            QTimer.singleShot(0,edit)
            ctrl.action('edit',added)
            s = ctrl.fleet.lines[p['id']]
            start.assert_called_once_with(s,'temporary',False)
            self.assertEqual(s.p['host'],'203.0.113.173')
            self.assertIsNone(s.used)
        ctrl.action('pause',s)
        self.assertEqual(s.state,'paused')
        self.assertTrue(self.s.online)
        with patch.object(ctrl,'info',return_value=True),patch.object(server,'forget_password') as delete:
            ctrl.action('remove',s)
            delete.assert_called_once_with(server.credential(s.p))
        self.assertEqual(len(ctrl.cfg['servers']),2)
        self.assertTrue(self.s.online)

    def test_forms_and_limits(self):
        f = ProfileEditor(self.board,self.ctrl.cfg,self.s)
        f.host.setText('bad')
        f.accept()
        self.assertNotEqual(f.error.text(),'')
        f = QuotaForm(self.board,self.s,False)
        f.gb.setText('0.5')
        f.unit.setCurrentText('TB')
        f.accept()
        self.assertEqual(f.result_profile['gb'],500)
        self.assertEqual(self.s.p['gb'],100)

    def test_period_choice(self):
        s = self.s
        for i, values in enumerate([s.speed, s.day, s.month, None, s.nic]):
            with patch.object(self.ctrl, 'choose', return_value=i):
                self.ctrl.action('period')
            self.assertEqual(self.ctrl.cfg['period'], i)
            self.assertEqual(s.period(i), values)
            self.assertFalse(self.board.grab().isNull())

    def test_ip_pills_overflow_and_remove(self):
        def click(key):
            self.board.grab()
            box=next(r for r,k,_ in self.board.actions if k==key)
            QTest.mouseClick(self.board, Qt.LeftButton, Qt.NoModifier,box.center().toPoint())
        for p in profiles(16)[2:]:
            self.ctrl.store(p)
        self.ctrl.refresh(True)
        click('pick:'+self.s.p['id'])
        self.assertIs(self.board.selected,self.s)
        click('chips_next')
        self.assertGreater(self.board.first_chip,0)
        last=list(self.ctrl.fleet.lines.values())[-1]
        self.ctrl.action('pick:'+last.p['id'])
        self.board.grab()
        self.assertIn('pick:'+last.p['id'],[k for _,k,_ in self.board.actions])
        self.assertEqual(self.board.scroller.value(),self.board.scroller.maximum())
        click('pick:all')
        self.assertIsNone(self.board.selected)
        click('pick:'+self.s.p['id'])
        with patch.object(self.ctrl,'info',return_value=True),patch.object(server,'forget_password'):
            self.ctrl.action('remove',self.s)
        self.assertEqual(self.ctrl.cfg['selected'],'all')

    def test_plan_form_and_addition_dont_reset_usage(self):
        s = self.s
        s.month = (900*GB,300*GB)
        s.server_month='2026-12'
        def edit():
            f=app.activeModalWidget()
            f.gb.setText('1')
            f.unit.setCurrentText('TB')
            f.extra.setText('500')
            f.extra_unit.setCurrentText('GB')
            f.accept()
        self.ctrl.action('pick:'+s.p['id'])
        QTimer.singleShot(0,edit)
        self.ctrl.action('package1')
        self.assertEqual(s.left,300*GB)
        self.assertEqual(s.p['plan_month'],'2026-12')
        f=TopUp(self.board,s)
        f.value.setText('100')
        f.accept()
        self.ctrl.store(f.result_profile)
        self.assertEqual(s.left,400*GB)
        self.assertEqual(s.used,1200*GB)
        self.assertEqual(s.breakdown.extra_used,200*GB)
        self.assertEqual(s.p['additions'][0]['gb'],100)
        self.assertIsNone(s.p['recharge'])
        f=QuotaForm(self.board, s, recharge=True)
        f.accept()
        self.assertEqual(f.result_profile['recharge']['extra_gb'],600)
        self.assertIsNone(s.p['recharge'])


class FixtureSSH(paramiko.ServerInterface):
    """Two test-only loopback connections, with fixed counters and no shell."""
    def __init__(self, index):
        self.key = paramiko.ECDSAKey.generate()
        self.index = index
        self.events = threading.Event()
        self.auth_count = 0
        self.done = threading.Event()
        self.sock = socket.socket()
        self.sock.bind((f'127.0.0.{index}', 0))
        self.sock.listen(2)
        self.sock.settimeout(10)
        self.host, self.port = self.sock.getsockname()
        self.secret = uuid.uuid4().hex
        self.thread = threading.Thread(target=self.listen, daemon=True)
        self.thread.start()

    def check_auth_password(self, username, password):
        self.auth_count += 1
        return paramiko.AUTH_SUCCESSFUL if password == self.secret else paramiko.AUTH_FAILED

    def check_channel_request(self, kind, chanid):
        return paramiko.OPEN_SUCCEEDED if kind == 'session' else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED

    def check_channel_exec_request(self, channel, command):
        self.command = command
        self.events.set()
        return True

    def listen(self):
        n = 0
        for i in range(2):
            client, _ = self.sock.accept()
            with paramiko.Transport(client) as transport:
                transport.add_server_key(self.key)
                if i == 0:
                    # The initial connection ends deliberately before authentication
                    # while the client waits for approval of the server's host key.
                    import logging
                    logging.getLogger('fixture.keycheck').addHandler(logging.NullHandler())
                    transport.set_log_channel('fixture.keycheck')
                try:
                    transport.start_server(server=self)
                except (ConnectionResetError,EOFError):
                    if i == 0 and self.auth_count == 0:
                        continue
                    raise
                while transport.is_active() and not self.done.is_set():
                    ch = transport.accept(.25)
                    if ch is None:
                        continue
                    if not self.events.wait(2):
                        break
                    self.events.clear()
                    if self.command.startswith(b'ip '):
                        out = 'eth0'
                    elif self.command.startswith(b'if '):
                        out = 'active'
                    elif self.command.startswith(b'date '):
                        d = dict(date=dict(year=2026,month=12,day=23),rx=self.index*100,tx=20)
                        out = '2026-12-23\n' + json.dumps(dict(interfaces=[dict(traffic=dict(day=[d],month=[d],total=d))]))
                    elif self.command.startswith(b'cat '):
                        n += 1
                        out = f'{n*300*self.index} {n*150} {300+n*3} 2026-12-23'
                    else:
                        break
                    ch.sendall(out.encode())
                    ch.send_exit_status(0)
                    ch.shutdown_write()
                    ch.close()


class SSHTests(unittest.TestCase):
    def test_two_loopback_ips(self):
        fixtures = [FixtureSSH(i) for i in (1, 2)]
        fleet = Fleet([profile('本机测试', f.host, f.port, 'example', 1, 'GB', []) for f in fixtures])
        lines = list(fleet.lines.values())
        try:
            for line, f in zip(lines, fixtures):
                fleet.start(line, f.secret)
            deadline = time.monotonic() + 12
            while time.monotonic() < deadline:
                for s, kind, value in fleet.process():
                    self.assertNotIn(kind, ('error', 'login'), value)
                    if kind == 'verify':
                        f = fixtures[lines.index(s)]
                        self.assertEqual(f.auth_count, 0)
                        self.assertEqual(value, f.key.get_name() + ' ' + f.key.get_base64())
                        s.p['pin'] = value
                        fleet.start(s, f.secret)
                if all(s.speed[0] is not None for s in lines):
                    break
                time.sleep(.02)
            self.assertEqual([s.speed for s in lines], [(100,50),(200,50)])
            self.assertEqual([s.used for s in lines], [120,220])
            self.assertEqual(summarize(lines), (300,100,340,340))
            self.assertEqual([f.auth_count for f in fixtures], [1,1])
        finally:
            fleet.close()
            for f in fixtures:
                f.done.set()
                f.thread.join(1)
                f.sock.close()


if __name__ == '__main__':
    unittest.main(verbosity=2)
