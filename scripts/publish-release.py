#!/usr/bin/env python3
"""Append a verified flavor to a release without replacing assets or moving tags."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile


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


def verify_reports(args, package, targets):
    expected = {f'verification-{args.flavor}-r{args.rpm_release}-rocky-{os}.json': os
                for os in targets}
    if {path.name for path in args.dist.glob('verification-*.json')} != set(expected):
        raise RuntimeError('Expected one verification report per target')
    for name, os in expected.items():
        data = json.loads((args.dist / name).read_text())
        nevra = f'{package}-{args.version}-{args.rpm_release}.el{os.replace(".", "_")}.x86_64'
        runtime = data['runtime']
        colo = runtime['colo']
        if not (data['build_commit'] == args.commit and data['rocky_version'] == os
                and data['rpm_nevra'] == nevra and data['flavor'] == args.flavor
                and digest(args.dist / (nevra + '.rpm')) == 'sha256:' + data['rpm_sha256']
                and data['version'].split()[3] == args.version
                and data['entrypoints']['process_name'] == 'qemu-kvm'
                and data['features']['return-path'] and data['features']['x-colo']
                and colo['spice_qxl'] == (args.flavor == 'spice')
                and colo['base_disks'] == ['rbd', 'rbd']
                and colo['roles'] == ['primary', 'secondary'] and colo['migration'] == 'colo'
                and min(colo['secondary_loaded'], colo['primary_acknowledged']) >= 5
                and runtime['quorum']['majority_read'] and runtime['rbd_driver']
                and runtime['rbd_io']['write_flush_reopen_read_bytes'] == 4096):
            raise RuntimeError(f'Invalid runtime evidence: {name}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', required=True)
    parser.add_argument('--version', required=True)
    parser.add_argument('--flavor', choices=('spice', 'colo'), required=True)
    parser.add_argument('--commit', required=True)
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
    verify_reports(args, package, expected_targets)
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
    section = '\n'.join([
        start, f'## {title} ({revision})',
        f'- Rocky Linux {args.targets} (x86_64)용 `{package}` 패키지입니다.',
        f'- QEMU {args.version}에서 {features}',
        f'- 빌드 커밋은 `{args.commit}`입니다.',
        f'- 체크섬은 `{checksum}`, 검증 도구는 `{verifier}`입니다.',
        '- `/usr/libexec/qemu-kvm`으로 실행하고 실제 프로세스 이름 `qemu-kvm`을 확인했습니다.',
        '- Rocky별로 quorum 2/3 다수결 읽기와 격리된 Ceph RBD 쓰기·플러시·재열기·읽기를 검증했습니다.',
        '- 두 VM에서 return-path와 x-colo를 켜고 primary·secondary 역할, quorum/NBD 디스크 복제와 '
        '체크포인트 5회 이상의 상태 로드 및 응답을 확인했습니다.',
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
               '--title', f'ABLESTACK QEMU Release {tag}', '--draft', '--notes-file', str(notes))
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
        gh('release', 'edit', tag, '--repo', args.repo, '--notes-file', str(notes), '--draft=false')
        if tag_sha(args.repo, tag) != (original_tag or args.commit):
            raise RuntimeError('Published tag does not match the expected commit')
    print(published['html_url'])


if __name__ == '__main__':
    main()
