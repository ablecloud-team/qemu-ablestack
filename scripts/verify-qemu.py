#!/usr/bin/env python3
"""Verify COLO and the expected presence or absence of SPICE without a guest VM."""

import argparse
import json
from pathlib import Path
import select
import shutil
import subprocess
import tempfile


def run(qemu, *args, input_text=None):
    result = subprocess.run(
        [qemu, *args], input=input_text, text=True, capture_output=True, timeout=45
    )
    if result.returncode:
        raise RuntimeError(f"QEMU {' '.join(args)} failed: {result.stderr}{result.stdout}")
    return result.stdout + result.stderr


def verify(qemu, flavor='spice', rpm_package=None):
    expect_spice = flavor == 'spice'
    version = run(qemu, '--version').splitlines()[0]
    devices = run(qemu, '-device', 'help')
    chardevs = run(qemu, '-chardev', 'help')
    audio = run(qemu, '-audiodev', 'help')
    for name in ('qxl', 'qxl-vga'):
        if (f'name "{name}"' in devices) != expect_spice:
            raise RuntimeError(f'Unexpected QXL device availability for {flavor}: {name}')
    for name in ('spicevmc', 'spiceport'):
        if (name in chardevs.split()) != expect_spice:
            raise RuntimeError(f'Unexpected SPICE character backend for {flavor}: {name}')
    if ('spice' in audio.split()) != expect_spice:
        raise RuntimeError(f'Unexpected SPICE audio backend availability for {flavor}')
    if rpm_package:
        if rpm_package != ('qemu-ablestack' if expect_spice else 'qemu-ablestack-colo'):
            raise RuntimeError('RPM package does not match the selected flavor')
        for query in ('--list', '--requires', '--provides'):
            metadata = subprocess.check_output(['rpm', '-q', query, rpm_package], text=True)
            if not expect_spice and ('libspice-server' in metadata or 'bundled(spice' in metadata):
                raise RuntimeError(f'COLO-only RPM contains a SPICE file/dependency: {query}')

    requests = [
        {'execute': 'qmp_capabilities', 'id': 'init'},
        {'execute': 'query-commands', 'id': 'commands'},
        {'execute': 'qom-list-types', 'id': 'types'},
        {'execute': 'migrate-set-capabilities', 'arguments': {
            'capabilities': [{'capability': 'x-colo', 'state': True}]
        }, 'id': 'enable-colo'},
        {'execute': 'query-migrate-capabilities', 'id': 'capabilities'},
        {'execute': 'quit', 'id': 'quit'},
    ]
    if expect_spice:
        requests.insert(-1, {'execute': 'query-spice', 'id': 'spice'})
    with tempfile.TemporaryDirectory(prefix='qemu-spice-') as temp:
        spice_args = [
            '-spice', f'unix=on,addr={temp}/spice.sock,disable-ticketing=on',
            '-audiodev', 'spice,id=spiceaudio'
        ] if expect_spice else []
        output = run(
            qemu, '-machine', 'none', '-nodefaults', '-display', 'none', '-S',
            *spice_args, '-qmp', 'stdio',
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
    commands = {item['name'] for item in replies['commands']}
    if 'x-colo-lost-heartbeat' not in commands:
        raise RuntimeError('Missing COLO heartbeat command')
    if not any(item['capability'] == 'x-colo' and item['state']
               for item in replies['capabilities']):
        raise RuntimeError('x-colo could not be enabled')
    required_types = {'colo-compare', 'filter-mirror', 'filter-redirector', 'filter-rewriter'}
    if not required_types.issubset({item['name'] for item in replies['types']}):
        raise RuntimeError('Missing COLO proxy objects')
    if expect_spice:
        if not replies['spice'].get('enabled'):
            raise RuntimeError('SPICE server is not enabled')
    elif 'query-spice' in commands:
        raise RuntimeError('COLO-only binary still exposes query-spice')
    return {'version': version, 'flavor': flavor, 'features': {
        'x-colo': True, 'colo-proxy': True, 'spice-server': expect_spice,
        'spice-audio': expect_spice, 'spicevmc': expect_spice,
        'spiceport': expect_spice, 'qxl': expect_spice
    }}


def verify_entrypoints():
    target = Path('/opt/ablestack/qemu/bin/qemu-kvm')
    command = shutil.which('qemu-kvm')
    if not command:
        raise RuntimeError('qemu-kvm is not in PATH')
    paths = ['/usr/libexec/qemu-kvm', '/usr/bin/qemu-kvm', command]
    for path in paths:
        if Path(path).resolve() != target.resolve():
            raise RuntimeError(f'Wrong qemu-kvm entry point: {path}')
        run(path, '--version')
    process_names = {}
    for entry in ['/usr/libexec/qemu-kvm', '/usr/local/bin/ablestack-qemu',
                  '/opt/ablestack/qemu/bin/qemu-system-x86_64']:
        process_names[entry] = verify_process(entry, target)
    return {'canonical': '/usr/libexec/qemu-kvm', 'command': command,
            'executable': str(target), 'process_name': 'qemu-kvm',
            'aliases': process_names}


def verify_process(entry, target):
    args = [entry, '-machine', 'none', '-nodefaults',
            '-display', 'none', '-S', '-qmp', 'stdio']
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True) as process:
        try:
            if not select.select([process.stdout], [], [], 15)[0]:
                raise RuntimeError('qemu-kvm QMP greeting timeout')
            greeting = process.stdout.readline()
            if not greeting or 'QMP' not in json.loads(greeting):
                raise RuntimeError('qemu-kvm did not start a QMP server')
            executable = Path(f'/proc/{process.pid}/exe').resolve()
            name = Path(f'/proc/{process.pid}/comm').read_text().strip()
            if executable != target.resolve() or name != 'qemu-kvm':
                raise RuntimeError(f'Wrong running QEMU process: {name} {executable}')
            _, errors = process.communicate(
                '{"execute":"qmp_capabilities"}\n{"execute":"quit"}\n', timeout=15)
            if process.returncode:
                raise RuntimeError(f'qemu-kvm process failed: {errors}')
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()
    return name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--qemu', required=True)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--flavor', choices=('spice', 'colo'), default='spice')
    parser.add_argument('--rpm-package')
    parser.add_argument('--build-commit')
    parser.add_argument('--rocky-version')
    parser.add_argument('--entrypoints', action='store_true')
    args = parser.parse_args()
    result = verify(args.qemu, args.flavor, args.rpm_package)
    if args.build_commit:
        result['build_commit'] = args.build_commit
    if args.rocky_version:
        result['rocky_version'] = args.rocky_version
    if args.rpm_package:
        result['rpm_nevra'] = subprocess.check_output(
            ['rpm', '-q', '--qf', '%{NAME}-%{VERSION}-%{RELEASE}.%{ARCH}', args.rpm_package],
            text=True).strip()
    if args.entrypoints:
        result['entrypoints'] = verify_entrypoints()
    report = json.dumps(result, indent=2) + '\n'
    if args.output:
        args.output.write_text(report)
    print(report, end='')


if __name__ == '__main__':
    main()
