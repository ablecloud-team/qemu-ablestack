#!/usr/bin/env python3
"""Offline migration compatibility of two QEMU 11.1.4 package revisions."""
import argparse
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import runpy
import socket
import tempfile
import time


verify = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/verify-qemu.py'))


@contextmanager
def ordinary(exe, directory, role):
    with verify['vm'](str(exe), directory, role, 'kvm', False, [], memory_test=True) as qmp:
        if verify['qmp_version'](qmp) != '11.1.4':
            raise RuntimeError('Expected QEMU 11.1.4')
        qmp('migrate-set-capabilities', capabilities=[
            {'capability': name, 'state': False} for name in ('x-colo', 'return-path')])
        yield qmp


def wait_for(qmp, expected):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        state = qmp('query-migrate')
        if state['status'] == expected:
            return
        if state['status'] in {'completed', 'cancelled', 'failed'}:
            raise RuntimeError(state)
        time.sleep(0.03)
    raise TimeoutError(expected)


def parse_description(path):
    # The final section is 0x06, a big-endian uint32 length, then JSON.
    data = path.read_bytes()
    found = []
    pos = 0
    while True:
        pos = data.find(b'\x06', pos)
        if pos < 0:
            break
        length = int.from_bytes(data[pos + 1:pos + 5], 'big')
        start = pos + 5
        if data[start:start + 1] == b'{' and 0 < length <= len(data) - start:
            try:
                desc = json.loads(data[start:start + length])
            except (ValueError, UnicodeError):
                pass
            else:
                if isinstance(desc, dict) and desc.get('devices'):
                    found.append((length, [d['name'] for d in desc['devices']]))
        pos += 1
    if len(found) != 1:
        raise RuntimeError(f'Found {len(found)} device descriptions')
    return found[0]


def transfer(src, dst, retry):
    with tempfile.TemporaryDirectory(prefix='qemu-stream-') as tmp:
        directory = Path(tmp)
        path = directory / 'state'
        uri = 'file:' + str(path)
        with ordinary(src, directory, 'primary') as qmp:
            qmp('cont')
            if retry:
                # Closed listener, then a stalled receiver on a private socket.
                qmp('migrate', uri='unix:' + str(directory / 'absent'))
                wait_for(qmp, 'failed')
                with socket.socket(socket.AF_UNIX) as server:
                    sock = str(directory / 'stalled')
                    server.settimeout(10)
                    server.bind(sock)
                    server.listen(1)
                    qmp('migrate', uri='unix:' + sock)
                    with server.accept()[0]:
                        wait_for(qmp, 'active')
                        qmp('migrate_cancel')
                        wait_for(qmp, 'cancelled')
            qmp('migrate', uri=uri)
            wait_for(qmp, 'completed')
        length, devices = parse_description(path)
        with ordinary(dst, directory, 'secondary') as qmp:
            qmp('migrate-incoming', uri=uri)
            wait_for(qmp, 'completed')
            if not qmp('query-status')['running']:
                raise RuntimeError('Destination did not resume')
        return length, devices


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('previous', type=Path, nargs='+')
    args = parser.parse_args()
    new = args.candidate.resolve(strict=True)
    expected = None
    pairs = [(new, new)]
    for old in args.previous:
        old = old.resolve(strict=True)
        pairs.extend([(new, old), (old, new)])
    for src, dst in pairs:
        length, devices = transfer(src, dst, src == dst)
        if expected is not None and devices != expected:
            raise RuntimeError('Device list changed')
        expected = devices
        print(json.dumps(dict(source=hashlib.sha256(src.read_bytes()).hexdigest(),
                              destination=hashlib.sha256(dst.read_bytes()).hexdigest(),
                              description_bytes=length, devices=len(devices),
                              retry=src == dst, running=True)), flush=True)


if __name__ == '__main__':
    main()
