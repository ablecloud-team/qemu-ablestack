#!/usr/bin/env python3
"""Manage Rocky's qemu-kvm entry point while preserving the original runtime."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

TARGET = '/opt/ablestack/qemu/bin/qemu-kvm'


def exists(path):
    return os.path.lexists(path)


def copy_atomic(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.ablestack-qemu-', dir=destination.parent) as temp:
        staged = Path(temp) / 'file'
        shutil.copy2(source, staged, follow_symlinks=False)
        info = source.lstat()
        os.chown(staged, info.st_uid, info.st_gid, follow_symlinks=False)
        os.replace(staged, destination)


def manage(action, root=Path('/')):
    target = root / TARGET.lstrip('/')
    entry = root / 'usr/libexec/qemu-kvm'
    state = root / 'var/lib/qemu-ablestack/entrypoint'
    backup = state / 'original-qemu-kvm'
    ours = entry.is_symlink() and os.readlink(entry) == TARGET
    if action == 'install':
        if not target.is_file():
            raise RuntimeError(f'Missing ABLESTACK runtime: {target}')
        state.mkdir(parents=True, exist_ok=True, mode=0o700)
        if exists(entry) and not ours:
            if not entry.is_file() and not entry.is_symlink():
                raise RuntimeError(f'Refusing to replace non-file entry point: {entry}')
            copy_atomic(entry, backup)
        entry.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.ablestack-qemu-', dir=entry.parent) as temp:
            link = Path(temp) / 'qemu-kvm'
            link.symlink_to(TARGET)
            os.replace(link, entry)
        if root == Path('/') and subprocess.run(['/usr/sbin/selinuxenabled']).returncode == 0:
            if backup.is_file():
                subprocess.run(['/usr/bin/chcon', '--reference', str(backup), str(target)], check=True)
            else:
                context = subprocess.check_output(
                    ['/usr/sbin/matchpathcon', '-n', '/usr/libexec/qemu-kvm'], text=True
                ).strip()
                subprocess.run(['/usr/bin/chcon', context, str(target)], check=True)
            subprocess.run(['/usr/sbin/restorecon', str(entry)], check=True)
    elif action == 'restore':
        if ours:
            if exists(backup):
                copy_atomic(backup, entry)
                backup.unlink()
            else:
                entry.unlink()
        elif exists(backup):
            raise RuntimeError(f'Entry point changed externally; backup retained at {backup}')
        if state.exists() and not any(state.iterdir()):
            state.rmdir()
    else:
        raise ValueError(action)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('install', 'restore'))
    manage(parser.parse_args().action)
