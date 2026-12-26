"""Native input controls and per-server settings."""
import time
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QVBoxLayout, QMessageBox, QWidget, QTextBrowser
)

import server
import plans
from dashboard import PALETTES
from traffic import address, amount, parse_quota, profile, quota, fmt


def skin(c):
    return f"""
    QDialog, QMessageBox {{ background: {c['bg']}; }}
    QWidget {{ color: {c['fg']}; font: 13px 'Microsoft YaHei UI'; }}
    QLabel#heading {{ font-size: 19px; font-weight: bold; }}
    QLabel#muted {{ color: {c['sub']}; font-size: 12px; }}
    QLabel#error {{ color: {c['bad']}; font-size: 12px; }}
    QLineEdit, QComboBox, QTextBrowser {{
        background: {c['card']}; padding: 7px 10px; min-height: 20px; border-radius: 7px;
        border: 1px solid {c['stroke']}; selection-background-color: {c['accent']};
        selection-color: {c['on']}; }}
    QLineEdit:focus, QComboBox:focus {{ border: 1px solid {c['accent']}; }}
    QComboBox QAbstractItemView {{ background: {c['card']}; selection-background-color: {c['soft']};
        selection-color: {c['fg']}; }}
    QCheckBox {{ spacing: 8px; padding: 4px 0; }}
    QPushButton {{ background: {c['card']}; border-radius: 8px; padding: 9px 17px;
        border: 1px solid {c['stroke']}; }}
    QPushButton:hover, QPushButton:focus {{ border: 1px solid {c['accent']}; }}
    QPushButton#primary {{ background: {c['accent']}; color: {c['on']}; font-weight: bold; }}
    QPushButton#primary:hover {{ border: 1px solid {c['sub']}; }}
    QMenu {{ background: {c['card']}; padding: 5px; border: 1px solid {c['stroke']}; }}
    QMenu::item {{ padding: 8px 24px; border-radius: 6px; }}
    QMenu::item:selected {{ background: {c['soft']}; color: {c['accent']}; }}
    QMenu::separator {{ height: 1px; background: {c['stroke']}; margin: 4px 8px; }}
    """


def label(text, style=''):
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(style)
    return w


def field(title, widget, row, weight=1):
    col = QVBoxLayout()
    col.setSpacing(6)
    col.addWidget(label(title))
    col.addWidget(widget)
    row.addLayout(col, weight)


def entry(value, hint, length=80):
    box = QLineEdit(str(value))
    box.setMaxLength(length)
    box.setPlaceholderText(hint)
    box.setMinimumWidth(20)
    return box


class Form(QDialog):
    def __init__(self, owner, title, subtitle):
        super().__init__(owner)
        self.setWindowTitle(title)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setStyleSheet(skin(owner.c))
        self.setFixedWidth(434)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(24, 22, 24, 22)
        self.box.setSpacing(13)
        self.box.addWidget(label(title, 'heading'))
        self.subtitle = label(subtitle, 'muted')
        self.subtitle.setWordWrap(True)
        self.box.addWidget(self.subtitle)
        self.error = label('', 'error')
        self.error.setWordWrap(True)
        self.error.hide()

    def row(self):
        row = QHBoxLayout()
        row.setSpacing(12)
        self.box.addLayout(row)
        return row

    def buttons(self, caption):
        self.box.addWidget(self.error)
        row = self.row()
        row.addStretch()
        if caption:
            cancel = QPushButton('取消')
            cancel.clicked.connect(self.reject)
            cancel.setAutoDefault(False)
            row.addWidget(cancel)
        self.ok = QPushButton(caption or '关闭')
        self.ok.setObjectName('primary')
        self.ok.setDefault(True)
        self.ok.clicked.connect(self.accept)
        row.addWidget(self.ok)

    def quota_fields(self, p, line=None, adjust=False, recharge=False):
        self.line = line
        self.recharge = recharge
        self.prior = None
        self.old_prior = plans.prior_bytes(p)
        self.plan_month = p.get('plan_month')
        row = self.row()
        def part(title, value, unit):
            group = QVBoxLayout()
            group.setSpacing(6)
            group.addWidget(label(title))
            controls = QHBoxLayout()
            controls.setSpacing(5)
            box = entry(amount(value,unit), '未设置', 22)
            combo = QComboBox()
            combo.addItems(['GB', 'TB'])
            combo.setCurrentText(unit)
            combo.setFixedWidth(70)
            controls.addWidget(box, 1)
            controls.addWidget(combo)
            group.addLayout(controls)
            row.addLayout(group, 1)
            return box, combo
        self.gb, self.unit = part('基础流量', p.get('gb'), p.get('unit', 'GB'))
        self.extra, self.extra_unit = part('额外流量套餐', p.get('extra_gb'), p.get('extra_unit','GB'))
        self.rule = QComboBox()
        for key, txt in plans.RULES.items():
            self.rule.addItem(txt, key)
        self.rule.setCurrentIndex(self.rule.findData(p.get('rule', plans.DEFAULT_RULE)))
        if recharge or p.get('recharge'):
            self.rule.setItemText(0, '先用基础流量，再用额外套餐')
            self.rule.setItemText(2, '先用额外套餐，再用基础流量')
            for i in (1,3):
                self.rule.view().setRowHidden(i, True)
            self.rule.setCurrentIndex(2 if plans.priority(p) else 0)
        field('扣费顺序' if recharge or p.get('recharge') else '扣费与结转', self.rule, self.row())
        if adjust and not recharge and not p.get('recharge'):
            self.prior_group = QWidget()
            group = QVBoxLayout(self.prior_group)
            group.setContentsMargins(0, 0, 0, 0)
            group.setSpacing(6)
            group.addWidget(label('额外套餐在上月末累计已用（GB）'))
            self.prior = entry(amount(self.old_prior / plans.GB, 'GB') if self.old_prior else '', '自动结转，首次使用可留空', 25)
            group.addWidget(self.prior)
            self.box.addWidget(self.prior_group)
            if line.plan_warning:
                self.prior.setPlaceholderText('请核实后填写，没有已用请填 0')
                self.prior.clear()
            def visibility():
                self.prior_group.setVisible(bool(self.extra.text().strip()) and self.rule.currentData().endswith('carry'))
                self.adjustSize()
            self.rule.currentIndexChanged.connect(visibility)
            self.extra.textChanged.connect(visibility)
            visibility()

    def apply_package(self, p, reset=False):
        unit = self.extra_unit.currentText()
        extra = parse_quota(self.extra.text(), unit)
        rule = self.rule.currentData()
        if self.recharge or p.get('recharge'):
            rule = rule.split('_')[0] + '_' + p.get('rule',plans.DEFAULT_RULE).split('_')[1]
        prior = None
        month = self.line.server_month if self.line and not reset else None
        if self.prior is not None and extra and rule.endswith('carry'):
            text = self.prior.text().strip()
            if self.line.plan_warning and not text:
                raise ValueError('缺少历史数据，请填写上月末累计已用，可以为 0。')
            if self.plan_month != self.line.p.get('plan_month') or self.old_prior != plans.prior_bytes(self.line.p):
                raise ValueError('结转记录已更新，请重新打开套餐设置。')
            try:
                prior = 0 if not text or float(text) == 0 else round(parse_quota(text, 'GB') * plans.GB)
            except ValueError:
                raise ValueError('上月末累计已用请填写非负数。')
            if month and self.line.plan_warning:
                p = dict(p, plan_month=month)
        if self.recharge and not self.extra.text().strip():
            extra, unit = p.get('extra_gb'), p.get('extra_unit','GB')
        p = plans.set_package(p, extra, unit, rule, month, prior, reset)
        if self.recharge:
            p['recharge'].update(extra_gb=extra, extra_unit=unit)
        return p

    def login_fields(self, p, hint):
        self.user = entry(p.get('user', 'root'), 'SSH 用户名', 60)
        self.password = entry('', hint, 512)
        self.password.setEchoMode(QLineEdit.Password)
        row = self.row()
        field('SSH 用户名', self.user, row, 2)
        field('登录密码', self.password, row, 4)
        self.remember = QCheckBox('登录成功后保存到 Windows 凭据管理器')
        self.box.addWidget(self.remember)

    def invalid(self, message):
        self.error.setText(str(message))
        self.error.show()
        self.adjustSize()


class ProfileEditor(Form):
    def __init__(self, owner, cfg, line=None):
        self.old = line.p if line else None
        p = self.old or {}
        self.cfg = cfg
        super().__init__(owner, '编辑服务器' if line else '新增服务器',
                         '仅修改本机监控配置。更改地址或用户名后需重新输入密码。' if line else
                         '通过 SSH 读取 Linux 默认网卡流量。首次连接需核对主机指纹。')
        self.name = entry(p.get('name', ''), '例如，洛杉矶主线', 36)
        field('服务器名称', self.name, self.row())
        self.host = entry(p.get('host', ''), 'IPv4 或 IPv6 地址', 64)
        self.port = entry(p.get('port', 22), '22', 12)
        row = self.row()
        field('IP 地址', self.host, row, 3)
        field('SSH 端口', self.port, row)
        self.login_fields(p, '留空保持当前登录' if line else '可保存后再登录')
        self.quota_fields(p, line)
        self.same = QCheckBox('同一台服务器换地址，沿用主机指纹与充值记录')
        self.same.setChecked(True)
        self.same.hide()
        self.box.addWidget(self.same)
        self.buttons('保存修改' if line else '添加服务器')
        self.host.textChanged.connect(self.sync)
        self.port.textChanged.connect(self.sync)
        self.user.textChanged.connect(self.sync)
        self.password.textChanged.connect(self.sync)
        self.sync()

    def sync(self):
        p = self.old
        addr_changed = bool(p and (self.host.text().strip(), self.port.text().strip()) != (p['host'], str(p['port'])))
        self.same.setVisible(addr_changed)
        if p:
            changed = addr_changed or self.user.text().strip() != p['user']
            self.password.setPlaceholderText('请重新填写密码' if changed else '留空保持当前登录')
        self.remember.setEnabled(bool(self.password.text()))
        self.adjustSize()

    def accept(self):
        try:
            unit = self.unit.currentText()
            gb = parse_quota(self.gb.text(), unit)
            p = profile(self.name.text(), self.host.text(), self.port.text(), self.user.text(),
                        gb, unit, self.cfg['servers'], self.old)
            reset = False
            if self.old and (p['host'], p['port']) != (self.old['host'], self.old['port']):
                if not self.same.isChecked():
                    if QMessageBox.question(self, '替换服务器',
                          '这会清除该条目的充值起点及本地充值历史，并重新验证新主机。确定替换？',
                          QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                        return
                    p.update(recharge=None, history=[], additions=[])
                    reset = True
                    p.pop('pin', None)
            if self.old and not self.password.text() and server.credential(self.old) != server.credential(p):
                raise ValueError('更改连接信息时请重新输入该服务器的 SSH 密码。')
            self.result_profile = self.apply_package(p, reset)
        except ValueError as exc:
            self.invalid(exc)
            return
        super().accept()


class Login(Form):
    def __init__(self, owner, line):
        super().__init__(owner, '登录服务器', address(line.p) + '  ·  ' + line.msg)
        self.login_fields(line.p, '请输入 SSH 密码')
        self.user.setReadOnly(True)
        self.buttons('连接')
        self.password.setFocus()

    def accept(self):
        if not self.password.text():
            self.invalid('请填写登录密码。')
            return
        super().accept()


class QuotaForm(Form):
    def __init__(self, owner, line, recharge=False):
        self.line = line
        self.recharge = recharge
        hint = ('以当前读数为新起点，两项已用同时归零，跨月不重置。留空沿用原配额。' if recharge else
                '当前按充值周期统计。修改总量不改变起点。' if line.p.get('recharge') else
                '基础流量每月重置。填写套餐总量，留空取消该项。')
        if recharge and line.src == 'nic':
            hint += ' 当前无 vnStat，网卡重置后需重新记录起点。'
        super().__init__(owner, '记录新充值' if recharge else '流量套餐设置',
                         line.p['name'] + '  ·  ' + address(line.p) + '\n' + (line.plan_warning or hint))
        self.quota_fields(line.p, line, adjust=True, recharge=recharge)
        self.buttons('确认充值' if recharge else '保存套餐')
        self.gb.selectAll()

    def accept(self):
        try:
            unit = self.unit.currentText()
            gb = parse_quota(self.gb.text(), unit)
            if self.recharge:
                self.result_profile = self.line.recharge(gb or self.line.p.get('gb'), unit)
            else:
                self.result_profile = dict(self.line.p, gb=gb, unit=unit)
            self.result_profile = self.apply_package(self.result_profile)
        except ValueError as exc:
            self.invalid(exc)
            return
        super().accept()


class TopUp(Form):
    def __init__(self, owner, line):
        self.line = line
        p = line.p
        super().__init__(owner, '追加额外流量', p['name'] + '  ·  ' + address(p) + '\n'
                         '当前额外套餐总量 ' + fmt(plans.extra_bytes(p)) + '。追加后保留基础流量和已用记录。')
        self.value = entry('', '本次购买的流量', 20)
        self.unit = QComboBox()
        self.unit.addItems(['GB', 'TB'])
        self.unit.setCurrentText(p.get('extra_unit','GB'))
        row = self.row()
        field('本次追加', self.value, row, 3)
        field('单位', self.unit, row, 1)
        self.buttons('确认追加')

    def accept(self):
        p = self.line.p
        unit = self.unit.currentText()
        try:
            gb = parse_quota(self.value.text(), unit)
            if not gb:
                raise ValueError('请填写追加流量。')
            new_total = parse_quota(str((p.get('extra_gb') or 0)+gb), 'GB')
            edited = plans.set_package(p, new_total, unit, p.get('rule', plans.DEFAULT_RULE),
                                       self.line.server_month)
            addition = dict(at=time.strftime('%Y-%m-%d %H:%M'), gb=gb, unit=unit)
            edited['additions'] = (p.get('additions', []) + [addition])[-100:]
            self.result_profile = edited
        except ValueError as exc:
            self.invalid(exc)
            return
        super().accept()


class History(Form):
    def __init__(self, owner, line):
        super().__init__(owner, '充值历史', line.p['name'] + '  ·  ' + address(line.p))
        p = line.p
        rows = []
        for a in reversed(p.get('additions', [])):
            rows.append(a['at'] + '    追加额外套餐  +' + quota(a['gb'],a['unit']))
        if p.get('recharge'):
            rows.append('当前周期   ' + p['recharge']['at'] + ' 起\n' +
                        line.plan_label + '   ·   已用 ' + fmt(line.used))
        for item in reversed(p['history']):
            rows.append(item['at'] + '  至  ' + item['end'] + '\n' +
                        (fmt(plans.base_bytes(item)+plans.extra_bytes(item)) if item.get('extra_gb') else
                         quota(item.get('gb'), item.get('unit', 'GB'))) + '   ·   已用 ' + fmt(item.get('used')))
        view = QTextBrowser()
        view.setPlainText('\n\n'.join(rows) if rows else '暂无追加流量或自定义充值周期记录。')
        view.setFixedHeight(245)
        self.box.addWidget(view)
        self.buttons(None)
