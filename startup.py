import sys, winreg
from pathlib import Path

RUN_KEY=r'Software\Microsoft\Windows\CurrentVersion\Run'
APPROVED_KEY=r'Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run'
RUN_NAME='TrafficMonitor'

def autostart_cmd(frozen=None,executable=None,script=None):
    is_frozen=getattr(sys,'frozen',False) if frozen is None else frozen
    exe=Path(sys.executable if executable is None else executable).resolve()
    if is_frozen:
        return '"%s"'%exe
    pyw=exe.with_name('pythonw.exe')
    runner=pyw if pyw.exists() else exe
    scr=Path(sys.argv[0] if script is None else script).resolve()
    return '"%s" "%s"'%(runner,scr)

def is_startup_approved(data):
    if not data:return True
    return (data[0] & 1)==0

def cleanup_installed_autostart():
    """Remove only a startup entry that points at the executable being uninstalled."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            saved, _ = winreg.QueryValueEx(k, RUN_NAME)
        if saved.strip().casefold() == autostart_cmd().casefold():
            set_autostart(False)
    except OSError:
        pass

def is_autostart_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,RUN_KEY,0,winreg.KEY_READ) as k:
            val,_=winreg.QueryValueEx(k,RUN_NAME)
        if not val:return False
    except OSError:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,APPROVED_KEY,0,winreg.KEY_READ) as k:
            data,_=winreg.QueryValueEx(k,RUN_NAME)
        return is_startup_approved(data)
    except OSError:
        return True

def set_autostart(enable):
    if enable:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER,RUN_KEY) as k:
            winreg.SetValueEx(k,RUN_NAME,0,winreg.REG_SZ,autostart_cmd())
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,APPROVED_KEY,0,winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k,RUN_NAME)
        except OSError:
            pass
    else:
        for sub in (RUN_KEY,APPROVED_KEY):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER,sub,0,winreg.KEY_SET_VALUE) as k:
                    winreg.DeleteValue(k,RUN_NAME)
            except OSError:
                pass

