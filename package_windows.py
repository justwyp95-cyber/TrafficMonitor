"""Build a public portable release or export its help for Windows Installer."""
from zipfile import ZipFile, ZIP_DEFLATED
from pathlib import Path
import hashlib
import os
import subprocess
import sys
import tempfile

exe = Path('dist/public/TrafficMonitor.exe')
out = Path('线路流量监控-Windows-x64.zip')
temp = out.with_suffix('.next.zip')
name = '线路流量监控.exe'
doc = r"""线路流量监控  |  多服务器版  |  Windows x64

首次启动
从桌面或开始菜单打开「线路流量监控」。免安装版请解压后双击程序。无需安装 Python。初次使用时，点击「添加第一台服务器」。若当前 Windows 账户已经用过多服务器版，程序会继续读取本机已有的服务器列表。
在任务栏模式下，鼠标移到任务栏流量条上即可展开，双击程序也能重新打开面板。升级或卸载前，请从右上角「…」菜单退出程序。

管理服务器
• 点「新增服务器」填写名称、IPv4 或 IPv6、SSH 端口、用户名、密码及可选的流量总量。支持通过 SSH 密码登录的 Linux 服务器，默认端口为 22。登录密码可以留空，稍后再连接。
• 首次连接请核对服务商或管理员提供的 SSH 主机指纹，一致后才确认。遇到主机密钥变化，程序会停止登录，请先核实。只有勾选保存密码且验证登录成功后，才会写入当前 Windows 用户的凭据管理器。
• 每台服务器行末点「…」可登录、暂停或恢复、调整套餐、追加流量、查看历史、清除该台凭据或移除服务器。暂停不会影响其他服务器，也不会停止服务器上的 vnStat。
• 「… → 编辑服务器 / 更改 IP」可以修改本机监控地址、端口和用户名。更改连接信息需重新输入该地址的密码，不会修改远端网络配置。原服务器换 IP 默认保留指纹与充值数据。若为不同主机，建议单独新增。如取消勾选「同一台服务器换地址」并确认替换，旧条目的充值起点和历史会被清空，需核对新主机指纹。旧地址的凭据不会被发送到新地址，可在 Windows 凭据管理器中按需移除。

按 IP 选择
• 顶部每台服务器有独立的 IP 按钮。选中后，上面的曲线、今日、本月、基础流量和额外套餐切换到这台服务器。底部列表保留其他服务器的监控，并高亮选中的 IP。选「全部」恢复汇总。IP 较多可用两侧箭头或鼠标滚轮切换。
• 选择会在本机保存。任务栏状态条可通过右键单独设置要显示的 IP。绿色圆点表示在线，橙色表示需要连接或验证，灰色表示已暂停。

基础流量和额外套餐
• 单击基础流量或额外流量套餐卡片，分别输入配额和单位，点击「保存套餐」。如果选的是「全部」且有多台服务器，先从菜单选择要修改的 IP。原单项配额沿用为基础流量，原有服务器未填的额外套餐默认为空。
• 默认按服务器日历月先使用基础流量，用完再扣额外套餐。每月基础额度重置，额外余额跨月保留。各台可单独调整扣费顺序和结转规则。额外套餐输入购买总额，不是当下余额。中途接入已在使用的套餐时，可填写截至上月末累计用掉的额外流量，本月用量由程序分摊。
• 例如每月基础 1000 GB，额外包 500 GB，本月共用 1200 GB，则基础用完，额外剩 300 GB。下月开始基础恢复 1000 GB，额外仍剩 300 GB。列表中的套餐已用包含上月末已消耗的额外额度，本月读数只含当月实际用量。
• 购买新包时点「追加流量」，只需输入本次增加的额度。追加不会清空本月用量和结转数据，累计最多保留 100 条追加记录。套餐超额会在服务器列表和详情的合计中显示。
• 跨月结转依据服务器 vnStat 的月历史，程序关闭期间可从历史补算。若历史缺失，程序会提示校准。套餐是根据网卡总量和设置的规则估算，实际扣费请以服务商为准。
• 原有自定义充值周期仍可从行末「…」进入。它会将两项用量同时从零开始计算，跨月不重置，适用于固定充值周期。恢复按月统计时按当前月用量重新计算，请核对上月末已用。按月使用额外流量包时用「追加流量」即可。

查看用量
• 顶部太阳、月亮、列表图标分别切换晴空白、深海蓝、薄荷简约。程序会记住布局。顶部汇总只统计在线且具备对应读数的服务器，缺失数据时不会把未知值当作 0。
• 列表中点「实时」可将所有服务器的收发列切换为今日、本月、充值后或网卡累计。点击某台服务器查看其曲线及各周期明细。实时速率约每 3 秒采样一次，首次速率需两次读数。曲线保留最近 60 个有效采样点。
• 配额和用量采用十进制，1 TB = 1000 GB。用量达 80% 显示橙色，达到或超过配额显示红色。每台单独设定 GB 或 TB，留空代表不设该项配额。时间按服务器日期统计，手动追加和充值时间按本机时间记录。
• 日月用量依赖服务器已运行的 vnStat，约每 30 秒读取一次，读数可能因服务器写入间隔而滞后。没有 vnStat 时仍可看实时速率及网卡累计。详情里的「启用 vnStat」仅在确认后尝试在有权限的 Debian / Ubuntu 主机上安装或启用。无法补算安装前的日月流量。
• 按每个 SSH 端点的默认网卡统计。同一网卡绑定多个 IP 时，流量属于整张网卡，重复纳入可能重复累计。网卡累计可能随重启清零。缺少 vnStat 或统计来源改变时，充值用量可能不可用，核实后再设起点。

任务栏与配置
• 移到任务栏状态条上方可展开，单击固定，再次单击收起。左右拖动可调整位置。右键状态条或点面板右上角「…」可选择汇总或单台显示、切换窗口、设置开机启动、退出。
• 任务栏汇总使用各台当前计费周期。仅在在线服务器都有配额和用量时显示合计剩余。右键可只看指定服务器。
• 配置与充值历史在 %APPDATA%\TrafficMonitor\servers.json，原 quota.json 保持不变。清除凭据只作用于所选服务器。请仅在可信设备上选择保存密码。
• 可从 Windows 设置中的应用列表卸载。卸载保留当前账户的配置、充值记录和已保存的凭据，以便重装。若要清除这些数据，卸载前先在程序中逐一移除服务器，并在 Windows 凭据管理器核对旧凭据。
"""
if '--manual' in sys.argv:
    dest = Path('dist/public/使用说明.txt')
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(doc.replace('\n','\r\n').encode('utf-8-sig'))
    sys.exit(0)
with ZipFile(temp, 'w', ZIP_DEFLATED, compresslevel=6) as z:
    z.write(exe, name)
    z.writestr('使用说明.txt', doc.replace('\n','\r\n').encode('utf-8-sig'))
    for p in sorted(Path('预览').glob('[A-I]-*.png')):
        z.write(p, '界面预览（示例数据）/' + p.name)
with tempfile.TemporaryDirectory(prefix='monitor_') as tmp:
    with ZipFile(temp) as z:
        assert z.testzip() is None
        assert len(z.namelist()) == 11
        z.extractall(tmp)
    copy = Path(tmp)/name
    assert copy.read_bytes() == exe.read_bytes()
    env = os.environ.copy()
    for k in ['PYTHONPATH','PYTHONHOME','VIRTUAL_ENV','QT_PLUGIN_PATH']:
        env.pop(k,None)
    base = os.environ['SYSTEMROOT']
    env['PATH'] = base+'\\System32;'+base
    for flag in ['--test'] + (['--check-live'] if '--live' in sys.argv else []):
        subprocess.run([str(copy),flag],cwd=tmp,env=env,check=True,timeout=65)
        print(flag,'PASS',flush=True)
os.replace(temp, out)
print(out.stat().st_size, hashlib.sha256(out.read_bytes()).hexdigest())
