"""Check the installed payload and lifecycle without touching existing user shortcuts."""
import ctypes as ct
from pathlib import Path
import os
import sys
import subprocess
import tempfile
import time
import hashlib
import win32com.client
import shutil
import json

BASE = Path(__file__).resolve().parent
TEST = BASE/'build/inst-db'
LOG = TEST/'logs'
LOG.mkdir(parents=True, exist_ok=True)
MSI = TEST/'isolated.msi'
ID = '{6946DD74-3E1C-5E95-8B10-334568DF6CF1}'
INSTALL = Path(os.environ['LOCALAPPDATA']) / 'Programs/TrafficMonitorInstallTest'
EXE = INSTALL/'TrafficMonitor.exe'
EXEC = Path(os.environ['SystemRoot'])/'System32/msiexec.exe'
state = lambda: ct.windll.msi.MsiQueryProductStateW(ID)
sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()


def command(*args, log):
    file = LOG/(log+'.txt')
    r = subprocess.run([str(EXEC),*map(str,args),'/qn','/norestart','/L*V',str(file)],timeout=90)
    print(log,r.returncode,flush=True)
    if r.returncode:
        data=file.read_bytes()
        text=data.decode('utf-16' if data.startswith(b'\xff\xfe') else 'mbcs',errors='replace')
        print('\n'.join(row for row in text.splitlines() if any(s in row for s in
                   ('Error ', 'Return value 3', '错误', 'Product:','MainEngineThread', 'error code')))[:1500])
        raise RuntimeError(str(r.returncode))


def verify_files(root, check_links=True):
    exe = root/'TrafficMonitor.exe'
    for name in ['TrafficMonitor.exe','使用说明.txt']:
        assert sha(root/name)==sha(BASE/'dist/public'/name)
    print('exe and help identical',sha(exe),flush=True)
    if check_links:
        w=win32com.client.Dispatch('WScript.Shell')
        links=list(root.rglob('*.lnk'))
        assert len(links)==2,links
        for p in links:
            link=w.CreateShortcut(str(p))
            print('shortcut',p.name,link.TargetPath)
            assert Path(link.TargetPath).resolve()==exe.resolve()
    with tempfile.TemporaryDirectory(prefix='TrafficFirstRun_') as td:
        env=os.environ.copy()
        for k in ('PYTHONHOME','PYTHONPATH','VIRTUAL_ENV','QT_PLUGIN_PATH'):
            env.pop(k,None)
        env.update(APPDATA=td, PATH=str(EXEC.parent)+';'+os.environ['SystemRoot'])
        subprocess.run([str(exe),'--test'],cwd=td,env=env,check=True,timeout=40)
        print('clean application test passed',flush=True)


def lifecycle():
    print('before',state())
    assert not INSTALL.exists() and state()==-1
    try:
        command('/i',MSI,log='install')
        assert state()==5, state()
        verify_files(INSTALL)
        command('/fomus',ID,log='repair')
        assert sha(EXE)==sha(BASE/'dist/public/TrafficMonitor.exe')
    finally:
        if state()==5:
            command('/x',ID,log='uninstall')
    assert not INSTALL.exists() and state()==-1,(state(),INSTALL)
    print('uninstall verified')


def release(msi):
    with tempfile.TemporaryDirectory(prefix='TrafficInstaller_') as td:
        ext=Path(td)/'export'
        command('/a',msi,'TARGETDIR='+str(ext),log='release-extraction')
        [exe]=ext.rglob('TrafficMonitor.exe')
        verify_files(exe.parent,False)
        print('release files',[(x.relative_to(ext).as_posix(), x.stat().st_size) for x in ext.rglob('*') if x.is_file()])


if __name__=='__main__':
    if len(sys.argv)>1:
        release(Path(sys.argv[1]).resolve())
    else:
        lifecycle()
