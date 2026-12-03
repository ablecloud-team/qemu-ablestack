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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', required=True)
    parser.add_argument('--version', required=True)
    parser.add_argument('--flavor', choices=('spice', 'colo'), required=True)
    parser.add_argument('--commit', required=True)
    parser.add_argument('--targets', required=True)
    parser.add_argument('--dist', required=True, type=Path)
    parser.add_argument('--rpm-release', type=int, default=2)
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
    pages = api(f'repos/{args.repo}/releases?per_page=100', '--paginate', '--slurp')
    release = next((item for page in pages for item in page if item['tag_name'] == tag), None)
    original_tag = tag_sha(args.repo, tag)
    originals = release['assets'] if release else []
    pending = pending_uploads(originals, files)
    start = f'<!-- qemu-ablestack:{args.flavor}:{args.version}:{revision}:start -->'
    end = f'<!-- qemu-ablestack:{args.flavor}:{args.version}:{revision}:end -->'
    title = 'COLO 전용 변형 (SPICE 제외)' if args.flavor == 'colo' else 'COLO 및 SPICE 변형'
    features = ('COLO/x-colo 활성화; SPICE 서버·프로토콜·오디오·채널·QXL 제외'
                if args.flavor == 'colo' else 'COLO/x-colo 및 SPICE 서버·프로토콜·오디오·QXL 활성화')
    section = '\n'.join([
        start, f'## {title} ({revision})', f'- QEMU: {args.version}',
        f'- 대상 OS: Rocky Linux {args.targets} (x86_64)', f'- 패키지: `{package}`',
        f'- 기능: {features}', f'- 빌드 커밋: `{args.commit}`',
        f'- 체크섬: `{checksum}`; 검증 도구: `{verifier}`',
        '- 실행 진입점: `/usr/libexec/qemu-kvm`, `qemu-kvm`; 실제 프로세스 이름도 qemu-kvm입니다.',
        '- OS별 설치 후 기능 검증 결과는 첨부된 verification JSON에 포함됩니다.', end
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
        published = api(f'repos/{args.repo}/releases/tags/{tag}')
        assets = {asset['name']: asset for asset in published['assets']}
        for asset in originals:
            current = assets.get(asset['name'])
            if not current or any(current.get(key) != asset.get(key)
                                  for key in ('id', 'digest', 'size')):
                raise RuntimeError(f'Existing asset changed: {asset["name"]}')
        for path in files:
            if assets.get(path.name, {}).get('digest') != digest(path):
                raise RuntimeError(f'Published checksum mismatch: {path.name}')
        if tag_sha(args.repo, tag) != (original_tag or args.commit):
            raise RuntimeError('Release tag moved unexpectedly')
        gh('release', 'edit', tag, '--repo', args.repo, '--notes-file', str(notes), '--draft=false')
    print(published['html_url'])


if __name__ == '__main__':
    main()
