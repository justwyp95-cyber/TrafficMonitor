"""Install or refresh the desktop link using the packaged monitor when available."""
import os
from pathlib import Path
import sys
import win32com.client

if __name__ == '__main__':
    base = Path(__file__).resolve().parent
    shell = win32com.client.Dispatch('WScript.Shell')
    path = Path(shell.SpecialFolders('Desktop')) / '线路流量监控.lnk'
    link = shell.CreateShortcut(str(path))
    exe = base / 'dist' / 'TrafficMonitor.exe'
    if exe.is_file():
        link.TargetPath = str(exe)
        link.Arguments = ''
        link.IconLocation = str(exe) + ',0'
    else:
        link.TargetPath = str(Path(sys.executable).with_name('pythonw.exe'))
        link.Arguments = '"' + str(base / 'monitor.pyw') + '"'
        link.IconLocation = str(base / 'traffic.ico') + ',0'
    link.WorkingDirectory = str(base)
    link.Save()
    print(path)
    if '--launch' in sys.argv:
        os.startfile(path)
