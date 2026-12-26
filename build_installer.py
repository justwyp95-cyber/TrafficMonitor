"""Produce a single, per-user x64 Windows Installer package (Python 3.12 on Windows)."""
import hashlib
import marshal
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
import warnings
from pathlib import Path

warnings.filterwarnings('ignore', category=DeprecationWarning, module='__main__')
import msilib as m
from msilib import schema, sequence
import win32com.client
import win32api

ROOT = Path(__file__).resolve().parent
PAYLOAD = ROOT/'dist/public'
EXE = PAYLOAD/'TrafficMonitor.exe'
VERSION = '2.1.0'
TITLE = '线路流量监控'
OUTPUT = ROOT/f'{TITLE}-安装版-{VERSION}-Windows-x64.msi'
GUID_SPACE = uuid.UUID('ca2138de-e441-4171-9191-26b59ad57723')
LAB = '--lab' in sys.argv
NAME = TITLE + (' 安装验证' if LAB else '')


def guid(key):
    return '{' + str(uuid.uuid5(GUID_SPACE, ('lab/' if LAB else 'app/') + key)).upper() + '}'


def verify_public():
    sys.path.insert(0, str(ROOT/'.buildtools'))
    from PyInstaller.archive.readers import CArchiveReader
    archive = CArchiveReader(str(EXE))
    lib = archive.open_embedded_archive('PYZ.pyz')
    assert not {'legacy_machine','verify','preview','desktop','live_check'}.intersection(lib.toc)
    assert not any(k.lower().endswith(('.json','.lnk','.pem','.key')) and 'trafficmonitor' in k.lower()
                   for k in archive.toc)
    paths = ('traffic','server','plans','dashboard','dialogs','dock','startup')
    code = archive.extract('monitor') + b''.join(marshal.dumps(lib.extract(k)) for k in paths)
    if (ROOT/'legacy_machine.py').is_file():
        import legacy_machine as local
        for marker in [local.host,local.host.replace('.','_'),local.ORIGINAL_PIN.split()[1]]:
            assert marker.encode() not in code and marker.encode() not in (PAYLOAD/'使用说明.txt').read_bytes()
    assert win32api.GetFileVersionInfo(str(EXE), r'\StringFileInfo\080404B0\ProductVersion') == VERSION
    print('Checked public bundle / version / application modules', flush=True)


def empty_db(dest, tmp):
    # Set the database string pool to Simplified Chinese, even on other system locales.
    idt = tmp/'locale.idt'
    idt.write_bytes(b'\r\n\r\n936\t_ForceCodepage\r\n')
    installer = win32com.client.Dispatch('WindowsInstaller.Installer')
    db = installer.OpenDatabase(str(dest), 3)
    db.Import(str(tmp), idt.name)
    db.Commit()
    del db
    db = m.OpenDatabase(str(dest), m.MSIDBOPEN_TRANSACT)
    for table in schema.tables:
        table.create(db)
    m.add_data(db, '_Validation', schema._Validation_records)
    props = db.GetSummaryInformation(20)
    for key, value in [(m.PID_CODEPAGE,936),(m.PID_TITLE,'Installation Database'),(m.PID_SUBJECT, NAME),
                       (m.PID_AUTHOR,TITLE),(m.PID_TEMPLATE,'x64;2052'),(m.PID_REVNUMBER,m.gen_uuid()),
                       (m.PID_WORDCOUNT,10),(m.PID_PAGECOUNT,500),(m.PID_APPNAME,'Windows Installer'),
                       (m.PID_COMMENTS,NAME+' '+VERSION+'  Windows x64')]:
        props.SetProperty(key,value)
    props.Persist()
    return db


def ui(db):
    add = lambda table, *rows: m.add_data(db,table,rows)
    add('TextStyle',('Normal','Microsoft YaHei UI',9,0x3F2C1B,0),
        ('Heading','Microsoft YaHei UI',14,0x49301B,1),
        ('Small','Microsoft YaHei UI',8,0x745C4C,0),
        ('Strong','Microsoft YaHei UI',10,0x594E0A,1))
    add('Binary',('Badge',m.Binary(str(ROOT/'traffic.ico'))))
    add('CheckBox', ('STARTNOW','1'))
    def page(name, title, button, cancel=None, modeless=False):
        d = m.Dialog(db,name,50,50,362,215,1 if modeless else 3,NAME+' 安装程序',
                     button or 'Wait',button,cancel or button)
        d.control('AppIcon','Icon',17,15,31,31,1, None,'Badge',None,None)
        d.text('Heading',57,13,290,21,3,'{\\Heading}'+title)
        d.text('Version',58,35,290,15,3,'{\\Small}Windows x64     /     '+VERSION)
        d.line('Line1',15,56,332,1)
        d.line('Line2',15,172,332,1)
        return d

    d=page('Ready','安装'+NAME,'Install','Cancel')
    d.text('Body',21,68,322,17,3,'{\\Strong}为当前 Windows 用户安装')
    d.text('Description',21,91,322,33,3,'安装程序将在桌面和开始菜单创建快捷方式。首次打开后，请添加自己的 Linux 服务器。')
    d.text('PathTitle',21,128,316,13,3,'{\\Small}安装位置')
    d.text('Path',21,142,321,26,3,'{\\Small}[APPDIR]')
    d.pushbutton('Install',191,184,75,21,3,'安装(&I)','Cancel').event('EndDialog','Return')
    d.pushbutton('Cancel',274,184,73,21,3,'取消','Install').event('EndDialog','Exit')

    d=page('Maintenance','管理'+NAME,'Repair','Cancel')
    d.text('Description',21,74,322,44,3,'已经安装此版本。修复可恢复程序文件和快捷方式。卸载会保留当前用户的服务器设置、流量记录和已保存的凭据。')
    d.text('Note',21,133,320,28,3,'{\\Small}操作前，请先在监控面板右上角的菜单中退出程序。')
    btn=d.pushbutton('Repair',108,184,75,21,3,'修复(&R)','Remove')
    btn.event('[REINSTALLMODE]','ecmus','1',1)
    btn.event('[REINSTALL]','ALL','1',2)
    btn.event('EndDialog','Return','1',3)
    btn=d.pushbutton('Remove',191,184,75,21,3,'卸载(&U)','Cancel')
    btn.event('[REMOVE]','ALL','1',1)
    btn.event('EndDialog','Return','1',2)
    d.pushbutton('Cancel',274,184,73,21,3,'取消','Repair').event('EndDialog','Exit')

    d=page('Progress',NAME,None,modeless=True)
    d.text('Wait',21,77,318,22,3,'正在更新程序文件，请稍候…')
    bar=d.control('Bar','ProgressBar',21,105,320,13,65537,None,None,None,None)
    bar.mapping('SetProgress','Progress')
    d.text('Step',21,129,320,30,3,'{\\Small}').mapping('ActionText','Text')

    d=page('ExitDialog','安装完成','Finish')
    d.text('Description',21,75,321,38,3,'可以从桌面或开始菜单打开线路流量监控。在软件中添加服务器后，即可查看各个 IP 的流量和套餐余额。')
    d.checkbox('Start',21,132,310,20,3,'STARTNOW','立即打开线路流量监控','Finish')
    finish=d.pushbutton('Finish',272,184,75,21,3,'完成(&F)','Start')
    finish.event('DoAction','LaunchMonitor','STARTNOW AND NOT REMOVE',1)
    finish.event('EndDialog','Return','1',2)
    for key,title,text in [
        ('Removed','卸载完成','程序和快捷方式已移除。当前 Windows 用户的配置和已保存凭据仍保留在本机。'),
        ('FatalError','未能完成安装','请退出正在运行的监控程序，检查磁盘空间和目录权限后重新运行安装程序。'),
        ('UserExit','已取消操作','安装程序已停止。可随时重新运行此安装包。')]:
        d=page(key,title,'Close')
        d.text('Body',21,78,318,65,3,text)
        d.pushbutton('Close',272,184,75,21,3,'关闭','Close').event('EndDialog','Return')
    add('CustomAction',('LaunchMonitor',210,'MonitorExe',None),('CleanStartup',82,'MonitorExe','--cleanup-startup'))
    add('InstallUISequence',
        ('FindRelatedProducts',None,100),('LaunchConditions',None,120),
        ('CostInitialize',None,800),('FileCost',None,900),('CostFinalize',None,1000),
        ('Ready','NOT Installed AND NOT RESUME AND NOT REMOVE',1100),
        ('Maintenance','Installed AND NOT (REMOVE OR REINSTALL OR RESUME)',1110),
        ('Progress',None,1190),('ExecuteAction',None,1300),
        ('ExitDialog','NOT REMOVE',-1),('Removed','REMOVE',-1),('UserExit',None,-2),('FatalError',None,-3))
    add('ActionText',('InstallFiles','正在安装程序文件',None),('CreateShortcuts','正在创建快捷方式',None),
        ('RemoveFiles','正在移除程序文件',None),('RegisterProduct','正在登记应用',None),
        ('InstallFinalize','正在完成设置',None),('RemoveShortcuts','正在移除快捷方式',None))


def make(dest, tmp):
    db = empty_db(dest,tmp)
    add = lambda table, *rows: m.add_data(db,table,rows)
    props = dict(ProductName=NAME, ProductVersion=VERSION, ProductLanguage='2052',
                 ProductCode=guid('product/'+VERSION), UpgradeCode=guid('upgrade'),
                 Manufacturer=TITLE, ARPPRODUCTICON='TrafficMonitor.exe', ARPNOMODIFY='1',
                 DefaultUIFont='Normal', INSTALLLEVEL='1', STARTNOW='1',
                 SecureCustomProperties='NEWERFOUND;OLDPRODUCTS')
    m.add_data(db,'Property',list(props.items()))
    add('LaunchCondition',('Installed OR VersionNT64 >= 603','请在 64 位 Windows 10 或 Windows 11 上安装。'),
        ('Installed OR NOT NEWERFOUND','已经安装了更高版本。'))
    add('Upgrade',(guid('upgrade'),None,VERSION,None,0,None,'OLDPRODUCTS'),
        (guid('upgrade'),VERSION,None,None,2,None,'NEWERFOUND'))
    # Unset ALLUSERS selects the current user. All folders and registry keys are per-user.
    add('Directory', ('TARGETDIR',None,'SourceDir'),('LocalAppDataFolder','TARGETDIR','.'),
        ('LocalPrograms','LocalAppDataFolder','Programs'),
        ('APPDIR','LocalPrograms','TMONITOR|TrafficMonitor' if not LAB else 'TMTEST|TrafficMonitorInstallTest'),
        ('DesktopFolder','TARGETDIR','.'),('ProgramMenuFolder','TARGETDIR','.'),
        ('MONDESKTOP','DesktopFolder' if not LAB else 'APPDIR','.' if not LAB else 'Desktop'),
        ('MONMENU','ProgramMenuFolder' if not LAB else 'APPDIR','.' if not LAB else 'Menu'))
    add('Feature',('Main',None,NAME,'多服务器流量监控和套餐管理',1,1,'APPDIR',0))
    reg = r'Software\TrafficMonitor\Installer' + ('Test' if LAB else '')
    add('Registry',('InstalledPath',1,reg,'Location','[APPDIR]','App'),
        ('InstalledLinks',1,reg,'Shortcuts','1','Links'))
    add('Component',('App',guid('exe'),'APPDIR',260,None,'InstalledPath'),
        ('Links',guid('links'),'APPDIR',260,None,'InstalledLinks'))
    add('FeatureComponents',('Main','App'),('Main','Links'))
    add('Icon',('TrafficMonitor.exe',m.Binary(str(ROOT/'traffic.ico'))))
    add('Shortcut', *((key,folder,'TMONITOR|'+NAME,'Links','[#MonitorExe]',None,
                       '监控服务器的流量和套餐余额',None,'TrafficMonitor.exe',0,1,'APPDIR')
                      for key,folder in [('DesktopShortcut','MONDESKTOP'),('StartShortcut','MONMENU')]))
    files=[('MonitorExe',EXE,'TRAFFI~1.EXE|TrafficMonitor.exe',VERSION+'.0','2052'),
           ('Guide',PAYLOAD/'使用说明.txt','README.TXT|使用说明.txt',None,None)]
    cabinet = tmp/'app.cab'
    packed = []
    for n,(ident,path,longname,ver,lang) in enumerate(files,1):
        destfile = tmp/ident
        shutil.copyfile(path,destfile)
        packed.append((str(destfile),ident))
        add('File',(ident,'App',longname,path.stat().st_size,ver,lang,512,n))
    m.FCICreate(str(cabinet),packed)
    add('Media',(1,len(files),None,'#payload.cab',None,None))
    m.add_stream(db,'payload.cab',str(cabinet))
    ui(db)
    execute = [row for row in sequence.InstallExecuteSequence
               if row[0] not in ('LaunchConditions','FindRelatedProducts','RemoveExistingProducts')]
    execute += [('FindRelatedProducts',None,100),('LaunchConditions',None,120),
                ('RemoveExistingProducts','OLDPRODUCTS',1510),
                ('CleanStartup','Installed AND REMOVE~="ALL" AND NOT UPGRADINGPRODUCTCODE',3100)]
    m.add_data(db,'InstallExecuteSequence',execute)
    m.add_data(db,'AdminExecuteSequence',sequence.AdminExecuteSequence)
    m.add_data(db,'AdminUISequence',[r for r in sequence.AdminUISequence if r[1] is None])
    db.Commit()
    db.Close()


if __name__ == '__main__':
    os.chdir(ROOT)
    subprocess.run([sys.executable,'package_windows.py','--manual'],check=True)
    verify_public()
    target = ROOT/'build/inst-db/isolated.msi' if LAB else OUTPUT
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='TrafficPack_',ignore_cleanup_errors=True) as work:
        tmp=Path(work)
        make(tmp/'install.msi',tmp)
        shutil.copyfile(tmp/'install.msi',target.with_suffix('.next.msi'))
        os.replace(target.with_suffix('.next.msi'),target)
    print(target, guid('product/'+VERSION),target.stat().st_size,hashlib.sha256(target.read_bytes()).hexdigest())
