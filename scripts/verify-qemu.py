#!/usr/bin/env python3
"""Verify COLO and SPICE on a built or installed QEMU without a guest VM."""

import argparse
import json
from pathlib import Path
import subprocess
import tempfile


def run(qemu, *args, input_text=None):
    result = subprocess.run(
        [qemu, *args], input=input_text, text=True, capture_output=True, timeout=45
    )
    if result.returncode:
        raise RuntimeError(f"QEMU {' '.join(args)} failed: {result.stderr}{result.stdout}")
    return result.stdout + result.stderr


def verify(qemu):
    version = run(qemu, '--version').splitlines()[0]
    devices = run(qemu, '-device', 'help')
    chardevs = run(qemu, '-chardev', 'help')
    audio = run(qemu, '-audiodev', 'help')
    for name in ('qxl', 'qxl-vga'):
        if f'name "{name}"' not in devices:
            raise RuntimeError(f'Missing QXL device: {name}')
    for name in ('spicevmc', 'spiceport'):
        if name not in chardevs.split():
            raise RuntimeError(f'Missing SPICE character backend: {name}')
    if 'spice' not in audio.split():
        raise RuntimeError('Missing SPICE audio backend')

    requests = [
        {'execute': 'qmp_capabilities', 'id': 'init'},
        {'execute': 'query-commands', 'id': 'commands'},
        {'execute': 'qom-list-types', 'id': 'types'},
        {'execute': 'migrate-set-capabilities', 'arguments': {
            'capabilities': [{'capability': 'x-colo', 'state': True}]
        }, 'id': 'enable-colo'},
        {'execute': 'query-migrate-capabilities', 'id': 'capabilities'},
        {'execute': 'query-spice', 'id': 'spice'},
        {'execute': 'quit', 'id': 'quit'},
    ]
    with tempfile.TemporaryDirectory(prefix='qemu-spice-') as temp:
        output = run(
            qemu, '-machine', 'none', '-nodefaults', '-display', 'none', '-S',
            '-spice', f'unix=on,addr={temp}/spice.sock,disable-ticketing=on',
            '-audiodev', 'spice,id=spiceaudio', '-qmp', 'stdio',
            input_text='\n'.join(json.dumps(item) for item in requests) + '\n'
        )
    replies = {}
    for line in output.splitlines():
        if not line.startswith('{'):
            continue
        reply = json.loads(line)
        if 'id' in reply:
            if 'error' in reply:
                raise RuntimeError(f"QMP {reply['id']}: {reply['error']}")
            replies[reply['id']] = reply['return']
    missing = {item['id'] for item in requests} - replies.keys()
    if missing:
        raise RuntimeError(f'Missing QMP replies: {sorted(missing)}')
    if 'x-colo-lost-heartbeat' not in {item['name'] for item in replies['commands']}:
        raise RuntimeError('Missing COLO heartbeat command')
    if not any(item['capability'] == 'x-colo' and item['state']
               for item in replies['capabilities']):
        raise RuntimeError('x-colo could not be enabled')
    required_types = {'colo-compare', 'filter-mirror', 'filter-redirector', 'filter-rewriter'}
    if not required_types.issubset({item['name'] for item in replies['types']}):
        raise RuntimeError('Missing COLO proxy objects')
    if not replies['spice'].get('enabled'):
        raise RuntimeError('SPICE server is not enabled')
    return {'version': version, 'features': {
        'x-colo': True, 'colo-proxy': True, 'spice-server': True,
        'spice-audio': True, 'spicevmc': True, 'spiceport': True, 'qxl': True
    }}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--qemu', required=True)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    report = json.dumps(verify(args.qemu), indent=2) + '\n'
    if args.output:
        args.output.write_text(report)
    print(report, end='')


if __name__ == '__main__':
    main()
