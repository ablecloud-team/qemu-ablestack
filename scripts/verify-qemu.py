#!/usr/bin/env python3
"""Verify an ABLESTACK QEMU build and optionally exercise two local COLO VMs."""

import argparse
from contextlib import contextmanager
import hashlib
import json
import math
from pathlib import Path
import select
import shutil
import socket
import subprocess
import tempfile
import time
import uuid


MIN_CHECKPOINTS = 5


def colo_request(version):
    if tuple(map(int, version.split('.'))) < (10, 1, 5):
        raise RuntimeError('Product FT requires QEMU 10.1.5 or later')
    return [{'capability': 'return-path', 'state': version != '10.1.5'},
            {'capability': 'x-colo', 'state': True}]


def check_caps(version, reply):
    if not isinstance(reply, list):
        raise RuntimeError('Missing query-migrate-capabilities result')
    states = {}
    for item in reply:
        if (not isinstance(item, dict) or not isinstance(item.get('capability'), str)
                or not isinstance(item.get('state'), bool) or item['capability'] in states):
            raise RuntimeError('Malformed migration capability list')
        states[item['capability']] = item['state']
    omitted = 'return-path' not in states
    if omitted and version == '10.1.5':
        states['return-path'] = False
    for cap in colo_request(version):
        if states.get(cap['capability']) is not cap['state']:
            raise RuntimeError(f"Unexpected {cap['capability']} for QEMU {version}: {states}")
    return {'x-colo': states['x-colo'], 'return-path': states['return-path'],
            'return_path_omitted': omitted}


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
    number = version.split()[3]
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
            'capabilities': colo_request(number)
        }, 'id': 'enable-colo'},
        {'execute': 'query-migrate-capabilities', 'id': 'capabilities'},
        {'execute': 'query-vnc', 'id': 'vnc'},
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
            *spice_args, '-object', 'tls-creds-anon,id=tls,endpoint=server',
            '-vnc', f'unix:{temp}/vnc.sock,tls-creds=tls', '-qmp', 'stdio',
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
    caps = check_caps(number, replies['capabilities'])
    if not replies['vnc']['enabled'] or replies['vnc']['auth'] != 'vencrypt+tls+none':
        raise RuntimeError('VNC VeNCrypt TLS initialization failed')
    required_types = {'colo-compare', 'filter-mirror', 'filter-redirector', 'filter-rewriter'}
    if not required_types.issubset({item['name'] for item in replies['types']}):
        raise RuntimeError('Missing COLO proxy objects')
    if expect_spice:
        if not replies['spice'].get('enabled'):
            raise RuntimeError('SPICE server is not enabled')
    elif 'query-spice' in commands:
        raise RuntimeError('COLO-only binary still exposes query-spice')
    return {'version': version, 'flavor': flavor, 'features': {
        **caps, 'vnc-tls': True, 'colo-proxy': True, 'spice-server': expect_spice,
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


@contextmanager
def vm(qemu, temp, role, accel, spice, drives, *, memory_test=False):
    """Keep QMP off the network, and collect each side's trace separately."""
    log = temp / f'{role}.log'
    args = [qemu, '-name', role, '-machine', f'pc,accel={accel}', '-m', '64M',
            '-nodefaults', '-display', 'none', '-nic', 'none', '-qmp', 'stdio',
            '-trace', 'enable=colo_*', *drives]
    if memory_test:
        args += ['-smp', '2']
    if spice:
        args += ['-spice', f'unix=on,addr={temp}/{role}.spice,disable-ticketing=on',
                 '-device', 'qxl-vga,id=video0', '-audiodev', 'spice,id=audio0']
    args += ['-incoming', 'defer'] if role == 'secondary' else ['-S']
    client, server = socket.socketpair()
    with client, server, log.open('wb') as err, client.makefile('rb') as stream, \
            subprocess.Popen(args, stdin=server, stdout=server, stderr=err) as process:
        server.close()
        client.settimeout(15)

        def command(name, **arguments):
            request = {'execute': name, 'arguments': arguments}
            client.sendall((json.dumps(request) + '\n').encode())
            while True:
                reply = json.loads(stream.readline())
                if 'event' in reply:
                    if reply['event'] == 'COLO_EXIT':
                        raise RuntimeError(f'Unexpected COLO exit: {reply}')
                    continue
                if 'error' in reply:
                    raise RuntimeError(f'{role} {name}: {reply["error"]}')
                return reply['return']

        try:
            if 'QMP' not in json.loads(stream.readline()):
                raise RuntimeError(f'{role} QMP greeting missing')
            command('qmp_capabilities')
            version = qmp_version(command)
            command('migrate-set-capabilities', capabilities=colo_request(version))
            check_caps(version, command('query-migrate-capabilities'))
            if spice and (not command('query-spice')['enabled'] or
                          command('qom-get', path='/machine/peripheral/video0',
                                  property='type') != 'qxl-vga'):
                raise RuntimeError(f'{role} SPICE/QXL initialization failed')
            command.pid = process.pid
            yield command
        except Exception as exc:
            raise RuntimeError(f'{role} trace:\n{log.read_text()[-1800:]}') from exc
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=10)


def qmp_version(command):
    version = command('query-version')['qemu']
    return '.'.join(str(version[field]) for field in ('major', 'minor', 'micro'))


def verify_quorum(io, temp):
    # Make the first child's data disagree so a read from only child 0 cannot pass.
    children = []
    for i, value in enumerate([0, 0x5a, 0x5a]):
        path = temp / f'vote{i}.raw'
        path.write_bytes(bytes([value]) * 4096)
        children.append({'driver': 'raw', 'file': {'driver': 'file', 'filename': str(path)}})
    opts = {'driver': 'quorum', 'vote-threshold': 2, 'children': children}
    run(io, '-r', '-c', 'read -P 0x5a 0 4096', 'json:' + json.dumps(opts))
    return {'children': 3, 'vote_threshold': 2, 'majority_read': True}


def make_disk(img, io, temp, name, test_rbd):
    if not test_rbd:
        run(img, 'create', '-f', 'qcow2', str(temp / name), '8M')
        return {'driver': 'qcow2', 'file.filename': str(temp / name)}
    # Only for an isolated, disposable loopback cluster. Never use host ceph.conf.
    conf = temp / 'client.conf'
    conf.write_text('[global]\nmon host = 127.0.0.1:6789\nauth client required = none\n')
    identifier = f'qemu-{name}-{uuid.uuid4().hex}'
    image = f'rbd:testpool/{identifier}:conf={conf}'
    run(img, 'create', '-f', 'raw', image, '8M')
    run(io, '-f', 'raw', '-c', 'write -P 0xa5 0 4096', '-c', 'flush', image)
    run(io, '-r', '-f', 'raw', '-c', 'read -P 0xa5 0 4096', image)
    return {'driver': 'rbd', 'pool': 'testpool', 'image': identifier, 'conf': str(conf)}


MEMORY_MARKS = (50, 100, 200, 500, 750, 1000, 1200)
BASELINE_MARKS = MEMORY_MARKS[:4]


def memory_sample(pid):
    proc = Path('/proc') / str(pid)
    # comm can contain spaces or parentheses. Field 22 is process start time.
    start = (proc / 'stat').read_text().rsplit(')', 1)[1].split()[19]
    fields = {}
    for line in (proc / 'smaps_rollup').read_text().splitlines():
        key, _, value = line.partition(':')
        if key in ('Pss_Anon', 'SwapPss'):
            number, unit = value.split()
            if unit != 'kB':
                raise RuntimeError('Unexpected smaps units')
            fields[key] = int(number)
    return {'pid': pid, 'start_ticks': int(start), 'anon_kib': fields['Pss_Anon'],
            'swap_kib': fields['SwapPss']}


def trace_count(stream, marker):
    """Consume new, complete records. A partial last line belongs to the next poll."""
    count = 0
    while True:
        pos = stream.tell()
        line = stream.readline()
        if not line.endswith(b'\n'):
            stream.seek(pos)
            return count
        count += marker in line


def paired_status(src, dst):
    if src('query-migrate')['status'] != 'colo':
        raise RuntimeError('Left COLO migration during sampling')
    for command, role in ((src, 'primary'), (dst, 'secondary')):
        if command('query-colo-status')['mode'] != role:
            raise RuntimeError(f'Lost {role} role')
        if command('query-xen-replication-status')['error']:
            raise RuntimeError(f'{role} replication failed')


def observe_memory(temp, src, dst, delay, marks=MEMORY_MARKS):
    """Use completed, matched loads as the independent variable, never timer ticks."""
    started = progress = time.monotonic()
    deadline = started + 90 + marks[-1] * (delay / 1000 + 0.35)
    samples = []
    received = sent = 0
    with (temp / 'primary.log').open('rb') as p, (temp / 'secondary.log').open('rb') as s:
        while len(samples) < len(marks):
            now = time.monotonic()
            if now > deadline or now - progress > max(60, delay / 100):
                raise RuntimeError(f'COLO checkpoint timeout ({sent} sent, {received} received)')
            previous = min(sent, received)
            received += trace_count(p, b"Receive 'vmstate-loaded'")
            sent += trace_count(s, b"Send 'vmstate-loaded'")
            if min(sent, received) > previous:
                progress = now
            if sent == received and received >= marks[len(samples)]:
                paired_status(src, dst)
                samples.append({'sent': sent, 'received': received,
                                'elapsed_s': round(now - started, 3),
                                'primary': memory_sample(src.pid),
                                'secondary': memory_sample(dst.pid)})
            else:
                time.sleep(min(0.2, max(0.005, delay / 5000)))
    return {'delay_ms': delay, 'samples': samples,
            'executables': {role: hashlib.sha256(Path(f'/proc/{q.pid}/exe').read_bytes()).hexdigest()
                            for role, q in (('primary', src), ('secondary', dst))}}


def memory_rate(trial, marks=MEMORY_MARKS):
    """Validate a single uninterrupted trial and return KiB per 1,000 completions."""
    samples = trial['samples']
    if len(samples) != len(marks):
        raise ValueError('Missing COLO memory samples')
    last_count, last_time = 0, 0
    identities = {}
    for row, mark in zip(samples, marks):
        n, elapsed = row['received'], row['elapsed_s']
        if (type(n) is not int or type(row['sent']) is not int or n != row['sent']
                or n < mark or n <= last_count or type(elapsed) not in (float, int)
                or not math.isfinite(elapsed) or elapsed <= last_time):
            raise ValueError('Unpaired or out-of-order COLO samples')
        last_count, last_time = n, elapsed
        for role in ('primary', 'secondary'):
            vm = row[role]
            identity = (vm['pid'], vm['start_ticks'])
            if (not all(type(x) is int and x > 0 for x in (*identity, vm['anon_kib']))
                    or type(vm['swap_kib']) is not int or vm['swap_kib'] != 0
                    or identities.setdefault(role, identity) != identity):
                raise ValueError(f'{role} changed, swapped or has invalid memory statistics')
    if identities['primary'][0] == identities['secondary'][0]:
        raise ValueError('Both samples came from one process')
    count = samples[-1]['received'] - samples[0]['received']
    if count < (1000 if marks == MEMORY_MARKS else 400):
        raise ValueError('Too few paired checkpoints after warmup')
    return (samples[-1]['primary']['anon_kib'] - samples[0]['primary']['anon_kib']) * 1000 / count


def validate_memory(control, candidate):
    for trial in (control, candidate):
        if trial['delay_ms'] != 10 or trial['executables']['primary'] != trial['executables']['secondary']:
            raise ValueError('Inconsistent memory comparison')
    if control['executables']['primary'] == candidate['executables']['primary']:
        raise ValueError('Expected distinct control and candidate binaries')
    before, after = memory_rate(control, BASELINE_MARKS), memory_rate(candidate)
    if before < 32 * 1024:
        raise ValueError('Control did not reproduce the leak')
    if after > min(5 * 1024, before * 0.05):
        raise ValueError('Excessive anonymous memory growth')
    return before, after


def memory_trial(qemu, spice, marks):
    if not Path('/dev/kvm').exists():
        raise RuntimeError('The COLO memory trial requires KVM')
    tools = Path(qemu).resolve().parent
    with tempfile.TemporaryDirectory(prefix='qemu-memory-') as directory:
        trial = verify_pair(qemu, tools / 'qemu-img', tools / 'qemu-io', Path(directory),
                            'kvm', spice, False, memory_marks=marks, delay=10)
    memory_rate(trial, marks)
    return trial


def verify_pair(qemu, img, io, temp, accel, spice, test_rbd, *,
                memory_marks=None, delay=250, secondary_qemu=None):
    for name in ('hidden', 'active'):
        run(img, 'create', '-f', 'qcow2', str(temp / name), '8M')
    local = make_disk(img, io, temp, 'primary', test_rbd)
    base = make_disk(img, io, temp, 'secondary', test_rbd)
    quorum = 'if=ide,id=disk0,driver=quorum,read-pattern=fifo,vote-threshold=1'
    primary = ['-drive', quorum + ''.join(f',children.0.{k}={v}' for k, v in local.items())]
    secondary = [
        '-drive', 'if=none,id=base' + ''.join(f',{k}={v}' for k, v in base.items()),
        '-drive', 'if=none,id=replica,driver=replication,mode=secondary,top-id=disk0,'
                  f'file.driver=qcow2,file.file.filename={temp}/active,'
                  f'file.backing.driver=qcow2,file.backing.file.filename={temp}/hidden,'
                  'file.backing.backing=base',
        '-drive', f'{quorum},children.0=replica']
    uri = f'unix:{temp}/migration'
    nbd = str(temp / 'nbd')
    with vm(secondary_qemu or qemu, temp, 'secondary', accel, spice, secondary,
            memory_test=bool(memory_marks)) as dst, \
            vm(qemu, temp, 'primary', accel, spice, primary,
               memory_test=bool(memory_marks)) as src:
        if qmp_version(src) != qmp_version(dst):
            raise RuntimeError('Mixed QEMU versions')
        dst('nbd-server-start', addr={'type': 'unix', 'data': {'path': nbd}})
        dst('nbd-server-add', device='base', writable=True)
        dst('migrate-incoming', uri=uri)
        src('blockdev-add', driver='nbd', server={'type': 'unix', 'path': nbd},
            export='base', **{'node-name': 'mirror'})
        src('blockdev-add', driver='replication', mode='primary', file='mirror',
            **{'node-name': 'replica'})
        src('x-blockdev-change', parent='disk0', node='replica')
        src('migrate-set-parameters', **{'x-checkpoint-delay': delay})
        src('cont')
        src('migrate', uri=uri)
        if memory_marks:
            return observe_memory(temp, src, dst, delay, memory_marks)
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            time.sleep(0.1)
            migration = src('query-migrate')
            if migration['status'] in ('failed', 'cancelled', 'completed'):
                raise RuntimeError(f'Expected ongoing COLO migration: {migration}')
            # Count completed state loads, never requests, timer ticks or elapsed time.
            received = (temp / 'primary.log').read_text().count("Receive 'vmstate-loaded'")
            sent = (temp / 'secondary.log').read_text().count("Send 'vmstate-loaded'")
            if min(sent, received) >= MIN_CHECKPOINTS:
                break
        else:
            raise RuntimeError('Timed out waiting for completed COLO checkpoints')
        modes = [qmp('query-colo-status')['mode'] for qmp in (src, dst)]
        if migration['status'] != 'colo' or modes != ['primary', 'secondary']:
            raise RuntimeError(f'Wrong COLO state: {migration}, {modes}')
        peers = {}
        for role, qmp in zip(modes, (src, dst)):
            status = qmp('query-xen-replication-status')
            if status['error']:
                raise RuntimeError(f'Disk replication failed: {status}')
            version = qmp_version(qmp)
            kvm = qmp('query-kvm')['enabled']
            if kvm is not (accel == 'kvm'):
                raise RuntimeError(f'{role} accelerator mismatch')
            peers[role] = {'version': version, 'kvm': kvm,
                           **check_caps(version, qmp('query-migrate-capabilities'))}
        if peers['primary']['version'] != peers['secondary']['version']:
            raise RuntimeError('Mixed QEMU versions')
        return {'accel': accel, 'roles': modes, 'migration': migration['status'],
                'peers': peers,
                'checkpoint_delay_ms': delay, 'secondary_loaded': sent,
                'primary_acknowledged': received, 'disk_replication': 'quorum+nbd',
                'base_disks': [local['driver'], base['driver']], 'spice_qxl': spice}


def verify_runtime(qemu, spice, accel, test_rbd):
    if test_rbd and {name for _, name in socket.if_nameindex()} != {'lo'}:
        raise RuntimeError('--test-rbd requires an isolated loopback-only network namespace')
    tools = Path(qemu).resolve().parent
    img, io = tools / 'qemu-img', tools / 'qemu-io'
    with tempfile.TemporaryDirectory(prefix='qemu-colo-') as directory:
        temp = Path(directory)
        if 'rbd' not in run(img, '--help').split():
            raise RuntimeError('Ceph RBD driver missing')
        report = {'quorum': verify_quorum(io, temp), 'rbd_driver': True,
                  'colo': verify_pair(qemu, img, io, temp, accel, spice, test_rbd)}
        if test_rbd:
            report['rbd_io'] = {'images': 2, 'write_flush_reopen_read_bytes': 4096}
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--qemu', required=True)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--flavor', choices=('spice', 'colo'), default='spice')
    parser.add_argument('--rpm-package')
    parser.add_argument('--rpm-file', type=Path, help='Record the tested RPM checksum')
    parser.add_argument('--build-commit')
    parser.add_argument('--rocky-version')
    parser.add_argument('--entrypoints', action='store_true')
    parser.add_argument('--runtime', action='store_true', help='Run two local test VMs')
    parser.add_argument('--accel', choices=('tcg', 'kvm'), default='tcg')
    parser.add_argument('--also-tcg', action='store_true')
    parser.add_argument('--memory-trial', choices=('control', 'candidate'),
                        help='Measure paired KVM checkpoint memory on a local disposable disk')
    parser.add_argument('--upgraded-from')
    parser.add_argument('--test-rbd', action='store_true',
                        help='Create a scratch image on a disposable loopback Ceph testpool')
    args = parser.parse_args()
    if args.test_rbd and not args.runtime:
        parser.error('--test-rbd requires --runtime')
    if args.also_tcg and (not args.runtime or args.accel != 'kvm'):
        parser.error('--also-tcg requires --runtime --accel kvm')
    result = verify(args.qemu, args.flavor, args.rpm_package)
    if args.build_commit:
        result['build_commit'] = args.build_commit
    if args.upgraded_from:
        result['upgraded_from'] = args.upgraded_from
    if args.rocky_version:
        os_release = dict(line.split('=', 1) for line in Path('/etc/os-release').read_text().splitlines()
                          if '=' in line)
        if (os_release['ID'].strip('"') != 'rocky' or
                os_release['VERSION_ID'].strip('"') != args.rocky_version):
            raise RuntimeError('Installed OS does not match --rocky-version')
        result['rocky_version'] = args.rocky_version
    if args.rpm_package:
        result['rpm_nevra'] = subprocess.check_output(
            ['rpm', '-q', '--qf', '%{NAME}-%{VERSION}-%{RELEASE}.%{ARCH}', args.rpm_package],
            text=True).strip()
    if args.rpm_file:
        if args.rpm_file.name != result.get('rpm_nevra', '') + '.rpm':
            parser.error('--rpm-file must match the installed --rpm-package')
        result['rpm_sha256'] = hashlib.sha256(args.rpm_file.read_bytes()).hexdigest()
    if args.entrypoints:
        result['entrypoints'] = verify_entrypoints()
    if args.memory_trial:
        marks = BASELINE_MARKS if args.memory_trial == 'control' else MEMORY_MARKS
        result['memory'] = memory_trial(args.qemu, args.flavor == 'spice', marks)
    if args.runtime:
        result['runtime'] = verify_runtime(args.qemu, args.flavor == 'spice', args.accel, args.test_rbd)
        if args.also_tcg:
            result['tcg_runtime'] = verify_runtime(args.qemu, args.flavor == 'spice', 'tcg', args.test_rbd)
    report = json.dumps(result, indent=2) + '\n'
    if args.output:
        args.output.write_text(report)
    print(report, end='')


if __name__ == '__main__':
    main()
