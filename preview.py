"""Render sample data using the production widgets without opening SSH or changing user files."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent / '.buildtools'))
import math
from types import SimpleNamespace
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage, QPainter, QColor
from traffic import Fleet, profile, summarize, GB
from dashboard import Dashboard, app_icon


def samples(a, b, j):
    def signal(i, offset):
        return 1 + .28*math.sin(i*.43 + offset) + .22*math.sin(i*.92 + offset*.5) + .06*math.cos(i*2.54) + .33*math.cos(i*.14+offset*.8)
    return [(a*signal(i, j*.6), b*signal(i, 2+j*.8)) for i in range(60)]


def example():
    data = [
        ('洛杉矶 · 主线', '192.0.2.18', 2222, 1, 1322.8, 39.69, 15.62, 5.21),
        ('东京 · 备用', '203.0.113.26', 22, 1, 854.2, 18.26, 3.28, 2.41),
        ('新加坡', '198.51.100.8', 22, 2, 768.3, 26.39, 9.6, 4.18),
        ('法兰克福', '192.0.2.96', 2222, 3, 451.4, 14.16, 2.78, .56),
    ]
    cfg = dict(style=0, ui_mode='taskbar', servers=[])
    for name, host, port, limit, *_ in data:
        cfg['servers'].append(profile(name, host, port, 'root', limit*1000, 'TB', cfg['servers']))
    cfg['servers'][0].update(extra_gb=1000, extra_unit='GB', rule='base_carry',
                             plan_month='2026-12', prior_bytes=87500000000)
    cfg['servers'][2].update(extra_gb=500, extra_unit='GB', rule='base_carry',
                             plan_month='2026-12', prior_bytes=60400000000)
    fleet = Fleet(cfg['servers'])
    for j, (s, (*_, used, day, a, b)) in enumerate(zip(fleet.lines.values(), data)):
        series = samples(a*1e6, b*1e6, j)
        s.samples.extend(series[:-1])
        rows = [(int(n*GB*.52), int(n*GB*.48)) for n in (day, used, used*1.5)]
        s.update(('eth0', series[-1], rows, rows[-1], 'vnstat', 'vnStat · 2026-12-26', False))
    lines = list(fleet.lines.values())
    totals = [tuple(sum(v[k] for v in col) for k in (0,1)) for col in zip(*(s.samples for s in lines))]
    return SimpleNamespace(cfg=cfg, fleet=fleet, pinned=False, samples=totals)


if __name__ == '__main__':
    app = QApplication([])
    ctrl = example()
    board = Dashboard(ctrl)
    out = Path('预览')
    out.mkdir(exist_ok=True)
    app_icon().pixmap(128,128).save('traffic.ico', 'ICO')
    for i, stem in enumerate(['A-晴空白', 'B-深海蓝', 'C-薄荷简约','D-单台详情']):
        ctrl.cfg['style'] = 1 if i==3 else i
        if i == 3:
            board.focus_id = next(iter(ctrl.fleet.lines))
        board.layout_view()
        assert board.grab().save(str(out/(stem+'.png')))
    if '--dialogs' in sys.argv:
        from dialogs import ProfileEditor, QuotaForm, TopUp
        board.focus_id = None
        ctrl.cfg['selected'] = next(iter(ctrl.fleet.lines))
        board.layout_view()
        assert board.grab().save(str(out/'G-选中IP.png'))
        line = board.selected
        for stem, dlg in [('H-流量套餐', QuotaForm(board,line)), ('I-追加额外流量',TopUp(board,line))]:
            dlg.adjustSize()
            assert dlg.grab().save(str(out/(stem+'.png')))
        for i, line in enumerate([None, next(iter(ctrl.fleet.lines.values()))]):
            dlg = ProfileEditor(board, ctrl.cfg, line)
            dlg.adjustSize()
            assert dlg.grab().save(str(out/('F-修改IP.png' if i else 'E-新增服务器.png')))
