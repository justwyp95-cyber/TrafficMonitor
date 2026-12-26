"""SSH transport and Windows credential storage. Keep the original host pin for upgrades."""
import base64
import hashlib

import paramiko
import win32cred

# The installer never contains local machine settings.
import sys
host = port = ORIGINAL_PIN = target = None
if not getattr(sys, 'frozen', False):
    try:
        from legacy_machine import host, port, ORIGINAL_PIN
        target = f'TrafficMonitor/{host}:{port}'
    except ImportError:
        pass


def save_password(password, name=None, username='root'):
    win32cred.CredWrite(dict(Type=1, TargetName=name or target, UserName=username,
                            CredentialBlob=password, Persist=2), 0)


def read_password(name=None):
    blob = win32cred.CredRead(name or target, 1)['CredentialBlob']
    return blob.decode('utf-16le') if isinstance(blob, bytes) else blob


def forget_password(name):
    try:
        win32cred.CredDelete(name, 1, 0)
    except Exception as exc:
        if getattr(exc, 'winerror', None) != 1168:
            raise


def credential(profile):
    address, port, user = profile['host'], profile['port'], profile['user']
    if profile['id'] == 'original' and user == 'root' and profile.get('pin'):
        return f'TrafficMonitor/{address}:{port}'
    return f"TrafficMonitor/v2/{profile['id']}/{user}@[{address}]:{port}"


def fingerprint(pin):
    key = base64.b64decode(pin.split()[1], validate=True)
    return 'SHA256:' + base64.b64encode(hashlib.sha256(key).digest()).decode('ascii').rstrip('=')


class VerifyKey(Exception):
    """An untrusted host must be approved before Paramiko may authenticate."""


class RequestApproval(paramiko.MissingHostKeyPolicy):
    def missing_host_key(self, client, hostname, key):
        raise VerifyKey(key.get_name() + ' ' + key.get_base64())


def connect(password=None, profile=None):
    if profile is None:
        if host is None:
            raise ValueError('请先添加服务器。')
        profile = dict(id='original', host=host, port=port, user='root', pin=ORIGINAL_PIN)
    if password is None:
        password = read_password(credential(profile))
    client = paramiko.SSHClient()
    address, ssh_port = profile['host'], profile['port']
    if profile.get('pin'):
        kind, encoded = profile['pin'].split()
        key = paramiko.PKey.from_type_string(kind, base64.b64decode(encoded, validate=True))
        client.get_host_keys().add(address if ssh_port == 22 else f'[{address}]:{ssh_port}', kind, key)
    else:
        client.set_missing_host_key_policy(RequestApproval())
    try:
        client.connect(address, ssh_port, profile['user'], password, allow_agent=False, look_for_keys=False,
                       timeout=10, banner_timeout=12, auth_timeout=12)
    except Exception:
        client.close()
        raise
    return client


def run(client, cmd):
    _, stdout, stderr = client.exec_command(cmd, timeout=180 if 'apt-get' in cmd else 15)
    output = stdout.read().decode('utf-8', 'replace')
    if stdout.channel.recv_exit_status():
        raise RuntimeError(stderr.read().decode('utf-8', 'replace')[:180])
    return output.strip()
