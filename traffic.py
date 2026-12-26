"""Configuration, isolated live samples and per-server accounting."""
import ipaddress
import json
import math
import os
import queue
import re
import threading
import time
import uuid
from collections import deque
from pathlib import Path

import paramiko
import server
import plans
from plans import GB

CONFIG = Path(os.environ.get('APPDATA', str(Path.home()))) / 'TrafficMonitor' / 'servers.json'
STYLES = ('晴空白', '深海蓝', '薄荷简约')
PERIODS = ('实时', '今日', '本月', '充值后', '网卡累计')


def fmt(n):
    if n is None:
        return '—'
    for u in ('B', 'KB', 'MB', 'GB', 'TB', 'PB'):
        if n < (1000 if u == 'B' else 999.995) or u == 'PB':
            return ('%d' % n if u == 'B' else '%.2f' % n) + ' ' + u
        n /= 1000


def rate(n):
    return fmt(n) + '/s' if n is not None else '—'


def amount(gb, unit):
    return '' if gb is None else format(gb / 1000 if unit == 'TB' else gb, '.15g')


def quota(gb, unit):
    return amount(gb, unit) + ' ' + unit if gb else '未设配额'


def address(p):
    h = p['host']
    return ('[' + h + ']' if ':' in h else h) + ':' + str(p['port'])


def parse_quota(text, unit):
    if not text.strip():
        return None
    try:
        value = float(text) * (1000 if unit == 'TB' else 1)
        if math.isfinite(value) and 1 / GB <= value <= 1e12:
            return value
    except ValueError:
        pass
    raise ValueError('流量总量请填写正数，或留空取消配额。')


def profile(name, host, port, user, gb, unit, profiles, old=None):
    try:
        ip = ipaddress.ip_address(host.strip())
        if '%' in host or ip.is_unspecified or ip.is_multicast:
            raise ValueError
        host = str(ip)
    except ValueError:
        raise ValueError('请输入有效的 IPv4 或 IPv6 地址，端口请单独填写。')
    if not str(port).isdecimal() or not 1 <= int(port) <= 65535:
        raise ValueError('SSH 端口需在 1 到 65535 之间。')
    port = int(port)
    user = user.strip()
    if not user or re.search(r'[\s/@\\:\x00-\x1f]', user):
        raise ValueError('请填写有效的 SSH 用户名。')
    p = dict(old) if old is not None else dict(id=uuid.uuid4().hex, history=[], recharge=None, enabled=True)
    if any(s['id'] != p['id'] and (s['host'], s['port']) == (host, port) for s in profiles):
        raise ValueError('此 IP 和端口已在监控列表中，请直接编辑对应的服务器。')
    p.update(name=name.strip() or host, host=host, port=port, user=user, gb=gb, unit=unit)
    return p


def initial(legacy=None):
    if not legacy or not server.host:
        return dict(version=2, servers=[], style=1, period=0, selected='all',
                    bar_offset=8, ui_mode='window', pill='all')
    legacy = legacy or {}
    p = profile('主服务器', server.host, server.port, 'root', legacy.get('gb'), legacy.get('unit', 'GB'), [])
    p.update(id='original', pin=server.ORIGINAL_PIN, history=legacy.get('history', []), recharge=legacy.get('recharge'))
    return dict(version=2, servers=[p], style=1, period=0, selected='all', bar_offset=legacy.get('bar_offset', 8),
                ui_mode=legacy.get('ui_mode', 'taskbar'), pill='all')


def load_config(path=CONFIG):
    old = path.with_name('quota.json')
    if path.exists():
        d = json.loads(path.read_text(encoding='utf-8-sig'))
        if d['version'] != 2:
            raise ValueError('无法识别配置版本')
    else:
        d = initial(json.loads(old.read_text(encoding='utf-8-sig')) if server.host and old.exists() else None)
    seen = set()
    for p in d['servers']:
        if p['id'] in seen or not re.fullmatch(r'original|[a-f0-9]{32}', p['id']):
            raise ValueError('服务器编号无效或重复')
        seen.add(p['id'])
        if p['unit'] not in ('GB', 'TB') or not isinstance(p['history'], list):
            raise ValueError('流量配置无效')
        if p.get('gb') is not None:
            p['gb'] = parse_quota(str(p['gb']), 'GB')
        if p.get('extra_gb') is not None:
            p['extra_gb'] = parse_quota(str(p['extra_gb']), 'GB')
        if p.get('rule', plans.DEFAULT_RULE) not in plans.RULES or p.get('extra_unit','GB') not in ('GB','TB'):
            raise ValueError('额外套餐设置无效')
        if not 0 <= plans.prior_bytes(p) <= plans.extra_bytes(p):
            raise ValueError('额外套餐的上月末累计已用无效')
        if p.get('plan_month') and not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', p['plan_month']):
            raise ValueError('套餐月份格式无效')
        p.update(profile(p['name'], p['host'], p['port'], p['user'], p.get('gb'), p['unit'], d['servers'], p))
        if p.get('pin'):
            server.fingerprint(p['pin'])
        if p.get('recharge'):
            for key in ('rx', 'tx'):
                int(p['recharge'][key])
    d.setdefault('period', 0)
    if d['style'] not in range(len(STYLES)) or d['ui_mode'] not in ('window', 'taskbar') or d['period'] not in range(len(PERIODS)):
        raise ValueError('界面配置无效')
    if d.get('pill') not in seen:
        d['pill'] = 'all'
    if d.get('selected') not in seen:
        d['selected'] = 'all'
    return d


def save_config(data, path=CONFIG):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp-' + uuid.uuid4().hex)
    try:
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False), encoding='utf-8')
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def history(raw, date, with_months=False):
    traffic = json.loads(raw)['interfaces'][0]['traffic']
    result = []
    for k, size in [('day', 10), ('month', 7)]:
        value = None
        for item in traffic.get(k, []):
            d = item['date']
            if ('%04d-%02d-%02d' % (d['year'], d['month'], d.get('day', 1)))[:size] == date[:size]:
                value = int(item['rx']), int(item['tx'])
        result.append(value)
    tot = traffic.get('total')
    total = (int(tot['rx']), int(tot['tx'])) if tot and 'rx' in tot and 'tx' in tot else None
    if with_months:
        ledger = {f"{item['date']['year']:04d}-{item['date']['month']:02d}": int(item['rx']) + int(item['tx'])
                  for item in traffic.get('month', [])}
        return result, total, ledger
    return result, total


def total(pair):
    return sum(pair) if pair is not None else None


class Line:
    """Only the GUI thread updates this model. Workers only publish immutable snapshots."""
    def __init__(self, p):
        self.p = p
        self.task = None
        self.state = 'login' if p['enabled'] else 'paused'
        self.msg = '请登录服务器' if p['enabled'] else '已暂停监控'
        self.speed = (None, None)
        self.samples = deque(maxlen=60)
        self.day = self.month = self.nic = self.eff = self.src = self.iface = None
        self.needs = False
        self.updated = 0
        self.server_month = None
        self.plan_warning = ''
        self.plan_dirty = False

    @property
    def online(self):
        return self.state == 'ok'

    def change(self, state, msg):
        self.state, self.msg = state, msg
        if not self.online:
            self.speed = (None, None)
            self.samples.clear()
            self.needs = False

    def update(self, sample):
        self.iface, self.speed, rows, self.eff, self.src, msg, self.needs, *accounting = sample
        self.day, self.month, self.nic = rows
        if accounting:
            self.server_month, ledger = accounting
            if self.month is not None:
                try:
                    if plans.advance(self.p, self.server_month, ledger):
                        self.plan_dirty = True
                    self.plan_warning = ''
                except ValueError as exc:
                    self.plan_warning = str(exc)
        self.updated = time.time()
        self.change('ok', msg)
        if self.speed[0] is not None:
            self.samples.append(self.speed)

    def since(self):
        rc = self.p.get('recharge')
        if not rc or self.eff is None or rc.get('src', self.src) != self.src:
            return None
        delta = tuple(self.eff[i] - int(rc[k]) for i, k in enumerate(('rx', 'tx')))
        return delta if min(delta) >= 0 else None

    def period(self, index):
        return (self.speed, self.day, self.month, self.since(), self.nic)[index]

    @property
    def breakdown(self):
        meter = total(self.since() if self.p.get('recharge') else self.month)
        if self.plan_warning and plans.carries(self.p):
            meter = None
        return plans.split(self.p, meter)

    @property
    def used(self):
        return self.breakdown.used

    @property
    def limit(self):
        return (plans.base_bytes(self.p) + plans.extra_bytes(self.p)) or None

    @property
    def plan_label(self):
        if self.p.get('extra_gb'):
            return fmt(self.limit)
        return quota(self.p.get('gb'), self.p['unit'])

    @property
    def left(self):
        return self.limit - self.used if self.limit and self.used is not None else None

    def recharge(self, gb, unit, clear=False):
        if not clear and (not self.online or not self.eff or time.time() - self.updated > 30):
            raise ValueError('请等待服务器更新流量数据。')
        now = time.strftime('%Y-%m-%d %H:%M')
        p = dict(self.p)
        rc = p.get('recharge')
        if rc:
            ended = dict(at=rc.get('at', ''), end=now, gb=rc.get('gb'), unit=rc.get('unit', 'GB'),
                         extra_gb=rc.get('extra_gb'), extra_unit=rc.get('extra_unit','GB'),
                         used=total(self.since()) if self.online else None)
            p['history'] = (p['history'] + [ended])[-20:]
        p.update(gb=gb, unit=unit, recharge=None if clear else
                 dict(at=now, rx=self.eff[0], tx=self.eff[1], src=self.src, gb=gb, unit=unit,
                      extra_gb=p.get('extra_gb'), extra_unit=p.get('extra_unit','GB')))
        p.pop('prior_bytes', None)
        p.pop('plan_month', None)
        if plans.carries(p) and self.server_month:
            p['plan_month'] = self.server_month
        return p


def aggregate(lines, getter):
    values = [getter(s) for s in lines if s.online]
    values = [v for v in values if v is not None]
    return sum(values) if values else None


def summarize(lines):
    return (aggregate(lines, lambda s: s.speed[0]), aggregate(lines, lambda s: s.speed[1]),
            aggregate(lines, lambda s: total(s.day)), aggregate(lines, lambda s: total(s.month)))


def bar_summary(lines, selected):
    items = [s for s in lines if selected in ('all', s.p['id'])]
    if not items:
        return '线路流量  ·  新增服务器', 'muted'
    active = [s for s in items if s.online]
    known = [s for s in active if s.used is not None]
    prefix = '' if len(items) == 1 else f'{len(active)}/{len(items)}  '
    if selected != 'all':
        prefix = items[0].p['name'][:6] + '  '
    if not known:
        if active:
            return prefix + '↓ ' + rate(aggregate(active, lambda s: s.speed[0])), 'warn'
        state = dict(login='待登录', error='重连中', key='待验证', paused='已暂停', connecting='连接中')
        return prefix + ('线路流量 · ' if not prefix else '') + state.get(items[0].state, '未连接'), 'warn'
    title = '充后' if len(items) == 1 and items[0].p.get('recharge') else '已用'
    text = prefix + title + ' ' + fmt(sum(s.used for s in known))
    color = 'good' if len(known) == len(items) else 'warn'
    if len(known) != len(active):
        return text + '（部分）', 'warn'
    if all(s.limit for s in known):
        left = sum(s.left for s in known)
        text += ' · ' + ('剩 ' if left >= 0 else '超 ') + fmt(abs(left))
        if any(s.left <= s.limit * .2 for s in known):
            color = 'warn'
    return text, color


class Sampler(threading.Thread):
    def __init__(self, events, p, password, keep):
        super().__init__(daemon=True, name='Traffic-' + p['id'])
        self.p = dict(p)
        self.password = password
        self.keep = keep
        self.events = events
        self.stop = threading.Event()
        self.install = threading.Event()

    def send(self, kind, data):
        if not self.stop.is_set():
            self.events.put((self, kind, data))

    def run(self):
        while not self.stop.is_set():
            try:
                with server.connect(self.password, self.p) as client:
                    if self.stop.is_set():
                        return
                    if self.keep:
                        self.send('remember', None)
                        self.keep = False
                    self.read(client)
            except server.VerifyKey as exc:
                self.send('verify', str(exc))
                return
            except paramiko.BadHostKeyException:
                self.send('login', '主机密钥与已保存的指纹不符，已阻止登录。请核实服务器身份。')
                return
            except paramiko.AuthenticationException:
                self.send('login', '登录失败，请核对用户名和密码。')
                return
            except Exception as exc:
                self.send('error', '读取失败，15 秒后重试 · ' + str(exc)[:120])
                self.stop.wait(15)

    def read(self, client):
        def run(cmd):
            if self.stop.is_set():
                raise InterruptedError()
            return server.run(client, cmd)

        family = '-6 ' if ':' in self.p['host'] else ''
        iface = run("ip " + family + """-o route show default | awk '{for(i=1;i<=NF;i++) if($i=="dev"){print $(i+1);exit}}'""")
        if not re.fullmatch('[a-zA-Z0-9_.-]+', iface):
            raise ValueError('未识别默认网卡')
        path = '/sys/class/net/' + iface + '/statistics/'
        prev = anchor = old_total = None
        due = 0
        hist_date = None
        while not self.stop.is_set():
            if self.install.is_set():
                self.install.clear()
                self.send('connecting', '正在配置 vnStat…')
                try:
                    run('command -v vnstat >/dev/null || DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l apt-get -y --no-remove --no-install-recommends install vnstat')
                    run('systemctl enable --now vnstat')
                except Exception as exc:
                    self.send('warning', '无法启用 vnStat · ' + str(exc)[:180])
                due = 0
            if time.monotonic() >= due:
                state = run('if command -v vnstat >/dev/null; then systemctl is-active vnstat || true; else echo missing; fi')
                needs = state != 'active'
                hist, vn_total, hist_date, ledger = [None, None], None, None, {}
                msg = '未安装 vnStat' if state == 'missing' else 'vnStat 未运行'
                if not needs:
                    try:
                        hist_date, data = run('date +%F; vnstat --json -i ' + iface).split('\n', 1)
                        hist, vn_total, ledger = history(data, hist_date, with_months=True)
                        msg = 'vnStat · ' + hist_date if hist[0] else '等待 vnStat 写入今日记录'
                    except Exception:
                        msg = 'vnStat 数据暂不可用'
                due = time.monotonic() + 30
            a, b, uptime, date = run('cat ' + path + 'rx_bytes ' + path + 'tx_bytes; cut -d" " -f1 /proc/uptime; date +%F').split()
            pair, now = (int(a), int(b)), float(uptime)
            speed = (None, None)
            if prev and now > prev[0] and all(x >= y for x, y in zip(pair, prev[1])):
                speed = tuple((x - y) / (now - prev[0]) for x, y in zip(pair, prev[1]))
            prev = now, pair
            if vn_total is not None:
                if vn_total != old_total or anchor is None or any(x < y for x, y in zip(pair, anchor)):
                    old_total, anchor = vn_total, pair
                eff = tuple(t + x - y for t, x, y in zip(vn_total, pair, anchor))
                src = 'vnstat'
            else:
                eff, src = pair, 'nic'
            if hist_date and hist_date != date:
                hist = [None, hist[1] if hist_date[:7] == date[:7] else None]
                due = 0
            self.send('data', (iface, speed, hist + [pair], eff, src, msg, needs, date[:7], ledger))
            self.stop.wait(3)


class Fleet:
    def __init__(self, profiles):
        self.lines = {p['id']: Line(p) for p in profiles}
        self.events = queue.Queue()

    def start(self, line, password=None, keep=False):
        self.stop_one(line)
        if not line.p['enabled']:
            line.change('paused', '已暂停监控')
            return
        if password is None:
            try:
                password = server.read_password(server.credential(line.p))
            except Exception:
                line.change('login', '请登录服务器')
                return
        line.change('connecting', '正在连接…')
        line.task = Sampler(self.events, line.p, password, keep)
        line.task.start()

    def stop_one(self, line):
        if line.task:
            line.task.stop.set()
            line.task = None

    def close(self):
        for line in self.lines.values():
            self.stop_one(line)

    def process(self):
        while True:
            try:
                task, kind, data = self.events.get_nowait()
            except queue.Empty:
                break
            line = self.lines.get(task.p['id'])
            if not line or line.task is not task:
                continue
            if kind == 'data':
                line.update(data)
            elif kind == 'remember':
                try:
                    server.save_password(task.password, server.credential(line.p), line.p['user'])
                except Exception:
                    kind, data = 'warning', 'Windows 未能保存密码，本次监控继续。'
            elif kind == 'verify':
                line.change('key', '等待核对 SSH 主机指纹')
            elif kind in ('error', 'login', 'connecting'):
                line.change(kind, data)
                if kind == 'login':
                    self.stop_one(line)
            yield line, kind, data
