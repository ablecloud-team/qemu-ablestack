#!/usr/bin/env python3
"""Append a verified flavor to a release without replacing assets or moving tags."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile


CONTROL_RPMS = {
    '9.8': '078620355854767d01ef3b17f00260a371b64ea63feea0a4636fa616a407e1c0',
    '9.9': '60a9c477993b65898ef2d99aa0cbe9c82007cd5c50ef70cad13791a592ad2ef6',
}


def gh(*args):
    result = subprocess.run(['gh', *args], text=True, capture_output=True, check=True)
    return result.stdout


def api(path, *args):
    return json.loads(gh('api', path, *args))


def digest(path):
    return 'sha256:' + hashlib.sha256(path.read_bytes()).hexdigest()


def tag_sha(repo, tag):
    refs = api(f'repos/{repo}/git/matching-refs/tags/{tag}')
    return next((item['object']['sha'] for item in refs
                 if item['ref'] == f'refs/tags/{tag}'), None)


def pending_uploads(existing_assets, files):
    existing = {asset['name']: asset for asset in existing_assets}
    pending = []
    for path in files:
        if path.name in existing:
            if existing[path.name].get('digest') != digest(path):
                raise RuntimeError(f'Refusing to replace existing release asset: {path.name}')
        else:
            pending.append(path)
    return pending


def valid_caps(values, version):
    omitted = values.get('return_path_omitted')
    return (values.get('x-colo') is True
            and values.get('return-path') is (version != '10.1.5')
            and isinstance(omitted, bool) and (not omitted or version == '10.1.5'))


def verify_runtime(data, version, spice, both):
    features = data['features']
    if (tuple(map(int, version.split('.'))) < (10, 1, 5)
            or data['version'].split()[3] != version
            or data['entrypoints']['canonical'] != '/usr/libexec/qemu-kvm'
            or data['entrypoints']['process_name'] != 'qemu-kvm'
            or not valid_caps(features, version)
            or features['vnc-tls'] is not True or features['colo-proxy'] is not True
            or any(features[key] is not spice for key in
                   ('spice-server', 'spice-audio', 'spicevmc', 'spiceport', 'qxl'))):
        raise RuntimeError(f'Invalid QEMU {version} features')
    runs = [(data['runtime'], 'kvm' if both else data['runtime']['colo']['accel'])]
    if both:
        runs.append((data['tcg_runtime'], 'tcg'))
    for runtime, accel in runs:
        colo = runtime['colo']
        if not (accel in ('kvm', 'tcg') and colo['accel'] == accel
                and colo['spice_qxl'] is spice and colo['base_disks'] == ['rbd', 'rbd']
                and colo['roles'] == ['primary', 'secondary'] and colo['migration'] == 'colo'
                and colo['disk_replication'] == 'quorum+nbd'
                and all(type(colo[key]) is int and colo[key] >= 5 for key in
                        ('secondary_loaded', 'primary_acknowledged'))
                and runtime['quorum'] == {'children': 3, 'vote_threshold': 2, 'majority_read': True}
                and runtime['rbd_driver'] is True and runtime['rbd_io']['images'] == 2
                and runtime['rbd_io']['write_flush_reopen_read_bytes'] == 4096):
            raise RuntimeError(f'Invalid QEMU {version} {accel} runtime evidence')
        for role in ('primary', 'secondary'):
            peer = colo['peers'][role]
            if (peer['version'] != version or peer['kvm'] is not (accel == 'kvm')
                    or not valid_caps(peer, version)):
                raise RuntimeError(f'Invalid {role} capabilities for {version} {accel}')


def verify_reports(args, package, targets):
    expected = {f'verification-{args.flavor}-r{args.rpm_release}-rocky-{os}.json': os
                for os in targets}
    if {path.name for path in args.dist.glob('verification-*.json')} != set(expected):
        raise RuntimeError('Expected one verification report per target')
    reports = {}
    for name, os in expected.items():
        data = json.loads((args.dist / name).read_text())
        nevra = f'{package}-{args.version}-{args.rpm_release}.el{os.replace(".", "_")}.x86_64'
        if not (data['build_commit'] == args.commit and data['rocky_version'] == os
                and data['rpm_nevra'] == nevra and data['flavor'] == args.flavor
                and digest(args.dist / (nevra + '.rpm')) == 'sha256:' + data['rpm_sha256']):
            raise RuntimeError(f'Invalid runtime evidence: {name}')
        legacy = args.version == '10.1.5'
        verify_runtime(data, args.version, args.flavor == 'spice', legacy)
        if args.version == '11.1.4':
            if (data.get('upgraded_from') != f'{package}-11.1.4-4.el{os.replace(".", "_")}.x86_64'
                    or data.get('memory_control_sha256') != CONTROL_RPMS[os]
                    or data['runtime']['colo']['accel'] != 'kvm'):
                raise RuntimeError('Missing verified r4 upgrade or KVM evidence')
            validate = runpy.run_path(str(Path(__file__).with_name('verify-qemu.py')))['validate_memory']
            validate(data['memory_control'], data['memory'])
        reports[os] = data
        if legacy:
            suffix = f'el{os.replace(".", "_")}.x86_64'
            regression = data['regression']
            if (data['upgraded_from'] != f'qemu-ablestack-10.1.0-2.{suffix}'
                    or regression['rpm_nevra'] != f'qemu-ablestack-11.1.4-1.{suffix}'
                    or regression['rocky_version'] != os or regression['flavor'] != 'spice'):
                raise RuntimeError('Invalid upgrade or 11.1.4 regression target')
            verify_runtime(regression, '11.1.4', True, True)
    return reports


def europa_summary(evidence, reports, build_run):
    """Bind operator-observed Europa results to both immutable candidate RPMs."""
    if (set(reports) != set(CONTROL_RPMS) or evidence.get('candidate_run_id') != build_run
            or evidence.get('rpm_sha256') != {os: r['rpm_sha256'] for os, r in reports.items()}
            or evidence.get('host_os') not in reports):
        raise ValueError('Wrong candidate, RPM digests or host OS')
    binary = reports[evidence['host_os']]['memory']['executables']['primary']
    if (evidence.get('executables') != {'primary': binary, 'secondary': binary}
            or evidence.get('roles') != ['primary', 'secondary']
            or not all(evidence.get(key) is True for key in (
                'rbd', 'guest_ok', 'mixed_revisions', 'migration', 'primary_failover',
                'secondary_failure', 'reverse_direction', 'single_writer', 'failback',
                'reprotected', 'integrity', 'clean_release', 'memory_stable'))):
        raise ValueError('Missing Europa FT checks or unexpected running binary')
    for key, minimum in [('seconds', 600), ('sent', 5), ('received', 5),
                         ('transactions', 1), ('reprotect_sent', 5), ('reprotect_received', 5)]:
        if type(evidence.get(key)) is not int or evidence[key] < minimum:
            raise ValueError(f'Missing or insufficient {key}')
    if (evidence['sent'] != evidence['received']
            or evidence['reprotect_sent'] != evidence['reprotect_received']
            or any(type(evidence.get(k)) is not int or evidence[k] != 0
                   for k in ('replication_errors', 'missing', 'duplicates', 'corrupt'))):
        raise ValueError('Unpaired checkpoints, replication or integrity errors')
    return [
        '- 최초 장치 설명 전송 후 COLO 진입 시 원본의 JSON 작성기를 해제합니다. '
        '실행 중인 기존 프로세스는 별도 전환이 필요합니다.',
        '- 두 Rocky 환경에서 r4 대비 KVM 메모리 회귀 시험을 통과했습니다. '
        '예열 후 1,000회 이상 완료한 원본의 익명 PSS를 비교했습니다.',
        f"- Rocky {evidence['host_os']} Europa RBD 시험에서 {evidence['seconds']}초간 "
        f"체크포인트 {evidence['received']}쌍과 트랜잭션 {evidence['transactions']}건을 확인했습니다. "
        '양방향 장애 전환과 재보호를 검증했습니다.',
    ]


def mold_summary(evidence, rpm):
    if (evidence['rpm_sha256'] != digest(rpm).split(':')[1]
            or not all(evidence[key] is True for key in
                       ('mold_ui', 'guest_ok', 'same_pid', 'automatic_ports', 'clean_release'))
            or evidence['state'] != 'colo_running / mirroring / primary'):
        raise RuntimeError('Mold verification does not match the candidate')
    lines = []
    for key, title in [('initial', '최초 등록'), ('reprotect', '재보호')]:
        sent, received, warnings = evidence[key]
        if not (all(type(n) is int for n in (sent, received, warnings))
                and min(sent, received) >= 5 and warnings >= 0):
            raise RuntimeError('Insufficient Mold checkpoint evidence')
        lines.append(f'- {title} 시 체크포인트 송신 {sent}회, 수신 {received}회, '
                     f'`filter_mirror_send_failed` 경고 {warnings}건')
    return ['- Rocky 9.8 호스트 쌍의 Mold 장애보호 화면에서 i440FX와 로컬 QCOW2, 자동 포트로 '
            '최초 등록 및 원본 재시작 없는 재보호 후 각각 정상 해제를 확인했습니다.', *lines]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', required=True)
    parser.add_argument('--version', required=True)
    parser.add_argument('--flavor', choices=('spice', 'colo'), required=True)
    parser.add_argument('--commit', required=True)
    parser.add_argument('--build-run', required=True, type=int)
    parser.add_argument('--publish-run', required=True, type=int)
    parser.add_argument('--targets', required=True)
    parser.add_argument('--dist', required=True, type=Path)
    parser.add_argument('--rpm-release', type=int, default=1)
    args = parser.parse_args()
    tag = 'v' + args.version
    revision = f'r{args.rpm_release}'
    checksum = f'SHA256SUMS-{args.flavor}-{revision}'
    verifier = f'verify-qemu-{args.flavor}-{revision}.py'
    files = sorted(args.dist.glob('*.rpm'))
    files += sorted(args.dist.glob('verification-*.json'))
    files += [args.dist / checksum, args.dist / verifier]
    if not files or any(not path.is_file() for path in files):
        raise RuntimeError('Missing verified artifacts')
    expected_targets = args.targets.split(',')
    package = 'qemu-ablestack-colo' if args.flavor == 'colo' else 'qemu-ablestack'
    expected_rpms = {f'{package}-{args.version}-{args.rpm_release}.el{os.replace(".", "_")}.x86_64.rpm'
                     for os in expected_targets}
    if {path.name for path in files if path.suffix == '.rpm'} != expected_rpms:
        raise RuntimeError('RPM assets do not match the requested flavor and targets')
    reports = verify_reports(args, package, expected_targets)
    legacy = args.version == '10.1.5'
    latest_options = ['--latest=false'] if legacy else []
    extra = []
    if legacy or args.version == '11.1.4':
        if (args.flavor != 'spice' or expected_targets != ['9.8', '9.9']
                or args.build_run == args.publish_run or args.rpm_release < 5):
            raise RuntimeError('A separate tested Rocky 9.8/9.9 SPICE candidate is required')
    if args.version == '11.1.4':
        extra = europa_summary(json.loads(os.environ['MOLD_EVIDENCE']), reports, args.build_run)
    if legacy:
        rpm = args.dist / f'{package}-10.1.5-{args.rpm_release}.el9_8.x86_64.rpm'
        extra = mold_summary(json.loads(os.environ['MOLD_EVIDENCE']), rpm)
        if api(f'repos/{args.repo}/releases/latest')['tag_name'] != 'v11.1.4':
            raise RuntimeError('Expected v11.1.4 as Latest before publishing')
    pages = api(f'repos/{args.repo}/releases?per_page=100', '--paginate', '--slurp')
    release = next((item for page in pages for item in page if item['tag_name'] == tag), None)
    original_tag = tag_sha(args.repo, tag)
    if not release and original_tag and original_tag != args.commit:
        raise RuntimeError('Existing tag points to a different build commit')
    if release and release['draft'] and release['target_commitish'] != args.commit:
        raise RuntimeError('Existing draft targets a different build commit')
    originals = release['assets'] if release else []
    pending = pending_uploads(originals, files)
    start = f'<!-- qemu-ablestack:{args.flavor}:{args.version}:{revision}:start -->'
    end = f'<!-- qemu-ablestack:{args.flavor}:{args.version}:{revision}:end -->'
    title = 'COLO 전용 변형 (SPICE 제외)' if args.flavor == 'colo' else 'COLO 및 SPICE 변형'
    features = ('COLO/x-colo 활성화, SPICE 서버·프로토콜·오디오·채널·QXL 제외'
                if args.flavor == 'colo' else 'COLO/x-colo 및 SPICE 서버·프로토콜·오디오·QXL 활성화')
    runs = f'https://github.com/{args.repo}/actions/runs'
    path_state = '비활성' if legacy else '활성'
    section = '\n'.join([
        start, f'## {title} ({revision})',
        f'- Rocky Linux {args.targets} (x86_64)용 `{package}` 패키지입니다.',
        f'- QEMU {args.version}에서 {features}',
        f'- 빌드 커밋은 `{args.commit}`입니다.',
        f'- [빌드 및 검증]({runs}/{args.build_run}) · [게시]({runs}/{args.publish_run})',
        f'- 체크섬은 `{checksum}`, 검증 도구는 `{verifier}`입니다.',
        '- `/usr/libexec/qemu-kvm`으로 실행하고 실제 프로세스 이름 `qemu-kvm`을 확인했습니다.',
        '- Rocky별로 quorum 2/3 다수결 읽기와 격리된 Ceph RBD 쓰기·플러시·재열기·읽기를 검증했습니다.',
        f'- 두 VM에서 x-colo 활성, return-path {path_state}, VNC TLS 초기화, '
        'primary·secondary 역할, quorum/NBD 디스크 복제와 '
        '체크포인트 5회 이상의 상태 로드 및 응답을 확인했습니다.',
        *extra,
        '- 10.1.5 미만은 제품 FT 미지원입니다. 기존 VM을 시작하기 전에 머신 타입을 확인하세요.',
        '- OS별 실행 결과는 verification JSON을 참조하세요. 실제 호스트 장애 전환과 '
        'SPICE 클라이언트 화면·음성 품질은 검증 범위에서 제외했습니다.', end
    ])
    body = release.get('body') or '' if release else ''
    if start in body:
        body = re.sub(re.escape(start) + '.*?' + re.escape(end), lambda _: section,
                      body, flags=re.DOTALL)
    else:
        body = body.rstrip() + '\n\n' + section + '\n'
    with tempfile.TemporaryDirectory(prefix='qemu-release-notes-') as temp:
        notes = Path(temp) / 'notes.md'
        notes.write_text(body, encoding='utf-8')
        if release is None:
            gh('release', 'create', tag, '--repo', args.repo, '--target', args.commit,
               '--title', f'ABLESTACK QEMU Release {tag}', '--draft', '--notes-file', str(notes),
               *latest_options)
        if pending:
            gh('release', 'upload', tag, '--repo', args.repo, *(str(path) for path in pending))
        # A draft may not have a public tag until it is published.
        release_id = gh('release', 'view', tag, '--repo', args.repo,
                        '--json', 'databaseId', '--jq', '.databaseId').strip()
        published = api(f'repos/{args.repo}/releases/{release_id}')
        assets = {asset['name']: asset for asset in published['assets']}
        for asset in originals:
            current = assets.get(asset['name'])
            if not current or any(current.get(key) != asset.get(key)
                                  for key in ('id', 'digest', 'size')):
                raise RuntimeError(f'Existing asset changed: {asset["name"]}')
        for path in files:
            if assets.get(path.name, {}).get('digest') != digest(path):
                raise RuntimeError(f'Published checksum mismatch: {path.name}')
        if tag_sha(args.repo, tag) not in (original_tag, original_tag or args.commit):
            raise RuntimeError('Release tag moved unexpectedly')
        gh('release', 'edit', tag, '--repo', args.repo, '--notes-file', str(notes), '--draft=false',
           *latest_options)
        if legacy and api(f'repos/{args.repo}/releases/latest')['tag_name'] != 'v11.1.4':
            raise RuntimeError('Latest changed unexpectedly')
        if tag_sha(args.repo, tag) != (original_tag or args.commit):
            raise RuntimeError('Published tag does not match the expected commit')
    print(published['html_url'])


if __name__ == '__main__':
    main()
