# qemu-ablestack

ABLESTACK용 QEMU RPM 빌드 및 배포 저장소입니다. QEMU 10.1.0에 COLO/x-colo,
io_uring, vhost-vdpa, Ceph RBD 등의 기본 기능을 유지하며, SPICE 포함 여부를 선택합니다.

| 변형 | 패키지 | COLO/x-colo | SPICE 서버·프로토콜·오디오·QXL |
| --- | --- | --- | --- |
| `spice` | `qemu-ablestack` | 활성화 | 활성화 |
| `colo` | `qemu-ablestack-colo` | 활성화 | 제외 |

한 호스트에는 한 변형만 설치합니다. 두 변형 모두 Rocky 기본 진입점인
`/usr/libexec/qemu-kvm`과 `qemu-kvm` 명령을 사용하며 실제 프로세스 이름도
`qemu-kvm`입니다. 아래 안내는 이 자동 설정을 포함한 **RPM 리비전 2** 기준입니다.
기존 리비전 1의 SPICE RPM은 릴리즈에 보존되어 있습니다.

- [설치](#설치)
- [저장소와 배포](#저장소와-배포)
- [업그레이드](#업그레이드)
- [설치 후 검증](#설치-후-검증)
- [x-colo 활성화와 검증](#x-colo-활성화와-검증)
- [SPICE 활성화와 검증](#spice-활성화와-검증)
- [libvirt 관리 VM에 적용](#libvirt-관리-vm에-적용)
- [문제 해결](#문제-해결)
- [소스와 빌드](#소스와-빌드)

## 저장소와 배포

| 역할 | 저장소 | 용도 |
| --- | --- | --- |
| upstream | [ablecloud-team/qemu-ablestack](https://github.com/ablecloud-team/qemu-ablestack) | 공식 소스, PR 병합, 빌드·릴리즈 게시 |
| origin | [dhslove/qemu-ablestack](https://github.com/dhslove/qemu-ablestack) | upstream의 개발용 포크, 작업 브랜치 푸시 |

공식 RPM·체크섬·검증 도구는
[조직 릴리즈](https://github.com/ablecloud-team/qemu-ablestack/releases)에서 배포합니다.
포크에서는 빌드·설치 검증을 실행할 수 있고, 릴리즈 게시 작업은 조직 저장소에서만 실행됩니다.

개발은 원격을 가져온 뒤 로컬 `main`을 `upstream/main`으로 갱신하고,
그 로컬 `main`에서 작업 브랜치를 생성하는 순서로 진행합니다. 변경은
`origin`의 작업 브랜치에 푸시하고 `ablecloud-team/qemu-ablestack`의 `main`으로
PR을 제출합니다. 병합 후에는 포크와 로컬 기본 브랜치를 다시 동기화합니다.

```bash
git remote -v
git fetch upstream --tags
git fetch origin --tags
git switch main
git merge --ff-only upstream/main
git rev-list --left-right --count main...upstream/main  # 정상: 0 0
```

새 내용으로 공식 RPM을 다시 배포할 때는 조직 저장소의 Actions에서 실행하고
`rpm_release`를 증가시켜 기존 파일명을 유지합니다. 예를 들어 현재 리비전 2
이후의 새 빌드는 리비전 3을 사용합니다. 기존 릴리즈 파일을 다른 내용으로
덮어쓰는 게시 요청은 거부됩니다.

## 설치

### OS별 RPM 선택

[릴리즈 v10.1.0](https://github.com/ablecloud-team/qemu-ablestack/releases/tag/v10.1.0)은
아래 네 OS의 **x86_64**용 RPM을 제공합니다. 설치할 호스트의
`/etc/os-release`에 있는 `VERSION_ID`와 일치하는 파일을 사용합니다.

| Rocky Linux | COLO/SPICE (`spice`) | COLO Only (`colo`) | 설치 버전 |
| --- | --- | --- | --- |
| 9.8 | [RPM](https://github.com/ablecloud-team/qemu-ablestack/releases/download/v10.1.0/qemu-ablestack-10.1.0-2.el9_8.x86_64.rpm) | [RPM](https://github.com/ablecloud-team/qemu-ablestack/releases/download/v10.1.0/qemu-ablestack-colo-10.1.0-2.el9_8.x86_64.rpm) | `10.1.0-2.el9_8` |
| 9.9 | [RPM](https://github.com/ablecloud-team/qemu-ablestack/releases/download/v10.1.0/qemu-ablestack-10.1.0-2.el9_9.x86_64.rpm) | [RPM](https://github.com/ablecloud-team/qemu-ablestack/releases/download/v10.1.0/qemu-ablestack-colo-10.1.0-2.el9_9.x86_64.rpm) | `10.1.0-2.el9_9` |
| 10.2 | [RPM](https://github.com/ablecloud-team/qemu-ablestack/releases/download/v10.1.0/qemu-ablestack-10.1.0-2.el10_2.x86_64.rpm) | [RPM](https://github.com/ablecloud-team/qemu-ablestack/releases/download/v10.1.0/qemu-ablestack-colo-10.1.0-2.el10_2.x86_64.rpm) | `10.1.0-2.el10_2` |
| 10.3 | [RPM](https://github.com/ablecloud-team/qemu-ablestack/releases/download/v10.1.0/qemu-ablestack-10.1.0-2.el10_3.x86_64.rpm) | [RPM](https://github.com/ablecloud-team/qemu-ablestack/releases/download/v10.1.0/qemu-ablestack-colo-10.1.0-2.el10_3.x86_64.rpm) | `10.1.0-2.el10_3` |

| 설치 항목 | 경로 또는 이름 |
| --- | --- |
| 패키지 이름 | `qemu-ablestack` 또는 `qemu-ablestack-colo` |
| 실제 QEMU 실행 파일 | `/opt/ablestack/qemu/bin/qemu-kvm` |
| Rocky 기본 진입점 | `/usr/libexec/qemu-kvm` |
| 명령 | `/usr/bin/qemu-kvm` |
| 호환 실행 래퍼 | `/usr/local/bin/ablestack-qemu`, `/opt/ablestack/qemu/bin/qemu-system-x86_64` |
| qemu-img 등 도구 | `/opt/ablestack/qemu/bin/` |
| SPICE 변형에만 포함된 라이브러리 | `/opt/ablestack/qemu/lib/libspice-server.so.1` |

RPM 설치 시 기존 `/usr/libexec/qemu-kvm` 파일을
`/var/lib/qemu-ablestack/entrypoint/original-qemu-kvm`에 보관하고 새 런타임으로
연결합니다. 기본 `qemu-kvm-core`를 재설치·업데이트해도 RPM 트리거가 연결을
유지합니다. 기본 파일의 소유 패키지인 `qemu-kvm-core`를 의존성으로 유지하며,
마지막 ABLESTACK 변형을 삭제하면 보관된 기본 파일을 복구합니다.
실행 중인 VM은 유지보수 절차에 따라 완전히 종료·시작해야 새 런타임을 사용합니다.

### 공통 준비 및 다운로드

아래 블록은 **Bash**에서 실행합니다. 이후 설치·업그레이드 명령도 같은 셸에서
실행해 `rpm_file`, `work_dir`, `dnf_target` 변수를 이어서 사용합니다.

2026-12-03 기준으로 9.8/10.2는 공식 Vault, 9.9/10.3은 공식 일반 저장소를 사용합니다.
아래 설정은 다운로드 디렉터리에 저장하며, DNF 명령마다 해당 OS 저장소와
EPEL을 명시적으로 선택합니다. `spice` 변형의 SPICE 서버는 RPM에 포함되어 있습니다.

```bash
set -euo pipefail
. /etc/os-release
arch=$(uname -m)
case "$ID:$VERSION_ID:$arch" in
  rocky:9.8:x86_64|rocky:9.9:x86_64|rocky:10.2:x86_64|rocky:10.3:x86_64) ;;
  *) echo "지원 대상은 Rocky 9.8/9.9/10.2/10.3 x86_64입니다." >&2; exit 1 ;;
esac

flavor=colo  # SPICE 포함 버전은 spice로 변경
case "$flavor" in
  spice) package=qemu-ablestack ;;
  colo) package=qemu-ablestack-colo ;;
  *) echo "flavor는 spice 또는 colo여야 합니다." >&2; exit 1 ;;
esac
checksum_file="SHA256SUMS-${flavor}-r2"
major=${VERSION_ID%%.*}
case "$VERSION_ID" in
  9.9|10.3) repo_root="https://dl.rockylinux.org/pub/rocky/$VERSION_ID" ;;
  *) repo_root="https://dl.rockylinux.org/vault/rocky/$VERSION_ID" ;;
esac
work_dir="$HOME/qemu-ablestack-v10.1.0-${flavor}-rocky-$VERSION_ID"
mkdir -p "$work_dir/repos"
cd "$work_dir"
: > repos/rocky.repo
for repo in BaseOS AppStream CRB devel extras; do
  cat >> repos/rocky.repo <<EOF
[qemu-${repo}]
name=Rocky Linux ${VERSION_ID} - ${repo}
baseurl=${repo_root}/${repo}/${arch}/os/
enabled=1
gpgcheck=1
gpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-Rocky-${major}
EOF
done

dnf_target=(sudo dnf --setopt="reposdir=$work_dir/repos,/etc/yum.repos.d"
  '--disablerepo=*' '--enablerepo=qemu-*')
"${dnf_target[@]}" install -y epel-release curl python3

release_url=https://github.com/ablecloud-team/qemu-ablestack/releases/download/v10.1.0
rpm_file="${package}-10.1.0-2.el${VERSION_ID//./_}.x86_64.rpm"
curl -fL --retry 3 "$release_url/$rpm_file" -o "$rpm_file"
curl -fL --retry 3 "$release_url/$checksum_file" -o "$checksum_file"
awk -v file="$rpm_file" '$2 == file || $2 == "./" file {print}' \
  "$checksum_file" > selected.sha256
test -s selected.sha256
sha256sum -c selected.sha256
rpm -qp --qf '%{NAME} %{VERSION}-%{RELEASE} %{ARCH}\n' "$rpm_file"
```

`sha256sum` 결과가 선택한 RPM의 `OK`이고, 마지막 출력이 위 표의 버전과
일치해야 합니다. 현재 릴리즈 RPM에는 RPM GPG 서명이 없으므로, 로컬 RPM
서명을 강제하는 환경에서는 조직의 패키지 서명 절차를 먼저 적용합니다.

### 신규 설치

두 ABLESTACK 변형이 모두 설치되지 않은 호스트에서 실행합니다.

```bash
"${dnf_target[@]}" --enablerepo=epel install -y "./$rpm_file"
rpm -q "$package"
qemu-kvm --version
```

QEMU 버전은 `10.1.0`이어야 합니다. 계속해서 [설치 후 검증](#설치-후-검증)을
실행하고, libvirt 관리 VM은 [실행 경로 적용](#libvirt-관리-vm에-적용)도 확인합니다.

## 업그레이드

1. `rpm -qa 'qemu-ablestack*'`으로 현재 변형·버전을 기록하고, 이전 RPM과 VM 설정을 보관합니다.
2. 이 패키지의 QEMU를 사용하는 VM은 유지보수 절차에 따라 정상 종료하거나 검증된 대상에 이동합니다.
3. [공통 준비 및 다운로드](#공통-준비-및-다운로드)를 실행해 **현재 호스트 OS에 맞는** RPM과 체크섬을 준비합니다.
4. 같은 Bash 셸에서 아래 명령으로 패키지를 갱신하고 검증합니다.

```bash
rpm -q "$package"
"${dnf_target[@]}" --enablerepo=epel upgrade -y "./$rpm_file"
rpm -q "$package"
qemu-kvm --version
```

위 명령은 같은 변형의 업그레이드에 사용합니다. 동일한 `10.1.0-2.elX_Y`를
이미 설치했다면 업그레이드할 항목이 없습니다.
동일 RPM을 복구 설치할 때는 유지보수 상태에서 다음 명령을 사용합니다.

```bash
"${dnf_target[@]}" --enablerepo=epel reinstall -y "./$rpm_file"
```

### 변형 교체

VM을 유지보수 상태로 전환한 뒤 공통 준비의 `flavor`를 설치할 변형으로 선택해
대상 RPM을 다운로드합니다. 두 변형을 동시에 설치하지 않고 다음 트랜잭션으로
기존 변형을 교체합니다.

```bash
case "$package" in
  qemu-ablestack-colo) previous=qemu-ablestack ;;
  qemu-ablestack) previous=qemu-ablestack-colo ;;
esac
"${dnf_target[@]}" --enablerepo=epel swap -y "$previous" "./$rpm_file"
rpm -q "$package"
qemu-kvm --version
```

COLO Only로 교체할 때는 VM의 SPICE 그래픽·오디오·spicevmc/spiceport·QXL
설정을 제거하고, 필요한 콘솔을 VNC와 표준 VGA 또는 virtio 그래픽으로 구성한 뒤
새로 시작합니다. `x-colo` 활성화·검증 방법은 두 변형에 공통입니다.

기존 버전이 `10.2.1`처럼 더 높다면 v10.1.0 적용은 **다운그레이드**입니다.
위 업그레이드 명령으로 강제 변경하지 않으며, VM·디스크·머신 타입 호환성을
별도로 검토해야 합니다. OS 마이너 버전을 변경한 경우에는 OS 전환을 마친 후
새 OS에 맞는 RPM을 선택합니다. el9 RPM을 el10 전환용으로 사용하지 않습니다.

패키지 갱신은 이미 실행 중인 QEMU 프로세스를 교체하지 않습니다. 검증 후
VM을 완전히 종료했다가 새로 시작해야 새 실행 파일을 사용합니다. 게스트 OS
안에서 재부팅하는 것만으로는 QEMU 프로세스가 바뀌지 않습니다.

### 기존 VM의 머신 타입 확인

기본 진입점이 새 런타임으로 연결되므로 VM을 다시 시작하기 전에 기존 도메인의
머신 타입을 새 QEMU의 지원 목록과 대조합니다. Rocky의 `pc-q35-rhel...` 같은
배포판 전용 이름과 upstream QEMU의 머신 타입을 구분해야 합니다.

```bash
qemu-kvm -machine help
virsh dumpxml VM_NAME | grep '<type '
```

기존 머신 타입이 목록에 없다면 VM을 시작하기 전에 검증된 머신 타입 전환
절차를 마련하거나 이전 패키지로 복구합니다. RPM은 VM의 CPU·머신 타입·디스크
설정을 자동 변경하지 않습니다. 이 릴리즈의 빌드 검증은 진입점과 기능·설치
동작을 확인하며 기존 모든 게스트 구성의 호환성을 대신하지 않습니다.

## 설치 후 검증

설치된 파일과 SPICE 라이브러리 경로를 확인합니다.

```bash
rpm -qa 'qemu-ablestack*'
command -v qemu-kvm
readlink -f /usr/libexec/qemu-kvm
qemu-kvm --version
ldd /usr/libexec/qemu-kvm
```

기본 진입점은 `/opt/ablestack/qemu/bin/qemu-kvm`을 가리켜야 합니다.
SPICE 변형은 `/opt/ablestack/qemu/bin/../lib/`의 SPICE 라이브러리를 사용하며,
COLO Only 변형은 SPICE 라이브러리 의존성이 없어야 합니다.

다음은 릴리즈 빌드에 사용한 자동 검사입니다. 일반 사용자로 실행할 수 있고,
KVM이나 게스트 디스크 없이 임시 QEMU 프로세스와 Unix 소켓을 사용합니다.

```bash
if rpm -q qemu-ablestack-colo >/dev/null 2>&1; then
  flavor=colo; package=qemu-ablestack-colo
else
  flavor=spice; package=qemu-ablestack
fi
release_url=https://github.com/ablecloud-team/qemu-ablestack/releases/download/v10.1.0
verifier="verify-qemu-${flavor}-r2.py"
checksum_file="SHA256SUMS-${flavor}-r2"
curl -fL --retry 3 "$release_url/$verifier" -o "$verifier"
curl -fL --retry 3 "$release_url/$checksum_file" -o "$checksum_file"
awk -v file="$verifier" '$2 == file || $2 == "./" file {print}' \
  "$checksum_file" > verifier.sha256
test -s verifier.sha256
sha256sum -c verifier.sha256
python3 "$verifier" --qemu /usr/libexec/qemu-kvm \
  --flavor "$flavor" --rpm-package "$package" --entrypoints \
  --output verification-local.json
cat verification-local.json
```

정상 결과는 버전 `QEMU emulator version 10.1.0`, 진입점 검증의
`process_name: qemu-kvm`입니다. `spice` 변형은 아래 항목이 모두 `true`입니다.

```json
{
  "x-colo": true,
  "colo-proxy": true,
  "spice-server": true,
  "spice-audio": true,
  "spicevmc": true,
  "spiceport": true,
  "qxl": true
}
```

`colo` 변형도 `x-colo`, `colo-proxy`는 `true`이며 나머지 SPICE·QXL 항목은
모두 `false`여야 합니다. 검증 도구는 단순히 SPICE를 실행하지 않는 경우와
SPICE 지원 자체가 빠진 경우를 구분하고, RPM 파일·의존성에 SPICE가 없는지도 검사합니다.

릴리즈에는 RPM 설치 후 생성한 `verification-<변형>-r2-rocky-<OS>.json`도
포함되어 있습니다. 이 검사는 기능 제공과 기본 동작을 확인합니다. 다중 VM의
COLO 장애 전환과 실제 SPICE 클라이언트 화면·오디오는 운영 구성을 갖춘 테스트
VM에서 별도로 확인합니다.

## x-colo 활성화와 검증

빌드에는 `--enable-replication`과 `--enable-colo-proxy`가 적용되어 있습니다.
QMP는 JSON 명령으로 QEMU를 제어하는 관리 인터페이스입니다.
`--enable-x-colo`라는 빌드 옵션은 없습니다. **x-colo는 VM별 QMP
마이그레이션 기능**이므로 RPM 설치 후에도 사용할 VM에서 활성화해야 합니다.

### 독립 검사 프로세스에서 활성화

터미널에서 다음 전용 검사 프로세스를 시작합니다.

```bash
qemu-kvm \
  -machine none -nodefaults -display none -S -qmp stdio
```

QMP 인사말이 나온 뒤 아래 JSON을 한 줄씩 입력합니다.

```json
{"execute":"qmp_capabilities"}
{"execute":"migrate-set-capabilities","arguments":{"capabilities":[{"capability":"x-colo","state":true}]}}
{"execute":"query-migrate-capabilities"}
{"execute":"query-colo-status"}
```

설정 명령은 `{"return":{}}`를 반환하고, 기능 조회 배열에
`{"capability":"x-colo","state":true}`가 있어야 합니다.
연결된 보조 VM이 없는 이 검사에서는 COLO 모드가 `none`인 것이 정상입니다.
검사 프로세스를 종료할 때만 다음 명령을 입력합니다.

```json
{"execute":"quit"}
```

### 실제 VM에 적용

실제 COLO 구성은 주 VM과 보조 VM의 CPU·머신 타입·디스크 구성을 맞춘 뒤,
디스크 복제 경로, COLO 네트워크 필터, 마이그레이션 채널, 외부 하트비트와
장애 전환 처리를 함께 구성합니다. 양쪽 QMP에서 위 `x-colo` 설정을 적용합니다.

`state:true`는 기능이 켜졌다는 뜻입니다. 실제 복제와 장애 전환은
`query-migrate`, `query-colo-status` 및 게스트 서비스 연속성으로 별도 검증합니다.
`x-colo-lost-heartbeat`는 장애 전환을 유발하는 명령이므로 단순 상태 조회에
사용하지 않습니다. 구체적인 주·보조 VM 구성은
[QEMU 10.1.0 COLO 문서](https://github.com/qemu/qemu/blob/v10.1.0/docs/COLO-FT.txt)를 따릅니다.

## SPICE 활성화와 검증

이 절은 `spice` 변형에 해당합니다. COLO Only에서는 SPICE 옵션과 QXL을 사용할 수 없습니다.

SPICE 서버·프로토콜·오디오, QXL, `spicevmc`, `spiceport`를 제공합니다.
기존 USB 리디렉션·스마트카드·OpenGL 빌드 옵션도 유지합니다. SPICE 오디오
드라이버는 SPICE 라이브러리가 발견되면 포함되므로 `audio-drv-list`에 별도로
`spice`를 넣지 않습니다. 이 릴리즈는 virglrenderer를 비활성화한 구성입니다.

### 클라이언트 연결용 검사 프로세스

아래 명령은 **게스트 디스크를 연결하지 않는 BIOS 콘솔 시험**입니다.
일반 사용자로 실행하며 기존 VM과 별도 프로세스를 만듭니다. 포트 5930을
사용 중이면 다른 비어 있는 포트로 바꿉니다.

```bash
qemu-kvm \
  -name spice-check -machine q35,accel=tcg -m 512M \
  -nodefaults -display none -device qxl-vga \
  -spice addr=127.0.0.1,port=5930,disable-ticketing=on \
  -audiodev spice,id=spiceaudio \
  -device ich9-intel-hda -device hda-duplex,audiodev=spiceaudio \
  -device virtio-serial-pci \
  -chardev spicevmc,id=vdagent,name=vdagent \
  -device virtserialport,chardev=vdagent,name=com.redhat.spice.0 \
  -qmp stdio
```

QMP에서 아래 명령으로 서버 상태를 확인합니다.

```json
{"execute":"qmp_capabilities"}
{"execute":"query-spice"}
```

응답에서 `enabled:true`, 호스트 `127.0.0.1`, 포트 `5930`을 확인합니다.
SPICE를 지원하는 클라이언트가 있는 같은 컴퓨터에서 다음과 같이 접속합니다.

```bash
remote-viewer spice://127.0.0.1:5930
```

다른 컴퓨터에서 접속할 때는 클라이언트 측 터미널에서 SSH 터널을 만들고
로컬 포트로 연결합니다. `USER@HOST`는 QEMU 검사 프로세스가 있는 서버입니다.

```bash
ssh -N -L 15930:127.0.0.1:5930 USER@HOST
# 터널을 유지한 채 다른 클라이언트 터미널에서 실행
remote-viewer spice://127.0.0.1:15930
```

이 예제는 인증 없이 접속하는 구성을 **루프백 주소에 한정**합니다. 네트워크에
직접 제공할 서비스는 인증·TLS가 설정된 운영 구성으로 연결합니다.
BIOS 화면과 접속 후 `query-spice`의 채널 정보를 확인하고, 위 검사 프로세스의
QMP에 `{"execute":"quit"}`를 입력해 종료합니다.

게스트 화면·오디오·클립보드를 시험할 때는 실제 테스트 VM에 같은 SPICE
서버·오디오·QXL·에이전트 채널 설정을 적용합니다. 게스트에 QXL 드라이버와
SPICE 에이전트가 필요한 기능을 구분해 준비한 뒤 화면, 소리 재생·녹음,
클립보드와 해상도 변경을 각각 확인합니다. 위 BIOS 시험은 이 게스트 기능을
검증하지 않습니다. 채널과 게스트 구성은
[SPICE 공식 사용자 문서](https://www.spice-space.org/spice-user-manual.html)를 참고합니다.

## libvirt 관리 VM에 적용

먼저 선택한 QEMU에 대한 호스트 libvirt의 기능을 조회합니다.

```bash
virsh domcapabilities \
  --emulatorbin /usr/libexec/qemu-kvm \
  --arch x86_64 --machine q35 --virttype kvm
```

SPICE를 사용할 경우 graphics 종류에 `spice`가 제공되어야 합니다.
Rocky의 libvirt가 SPICE 지원 없이 빌드된 경우에는 QEMU RPM만 교체해도
SPICE XML이 허용되지 않습니다. 관리 계층의 지원과 `/opt/ablestack/qemu`에
대한 SELinux·파일 접근 정책도 함께 확인합니다.

기존 도메인 XML이 아래 Rocky 기본 경로를 사용하면 RPM이 설정한 런타임으로
연결됩니다. 다른 경로를 사용 중이면 VM을 정상 종료한 상태에서 관리 계층의
`<devices>` 아래 경로를 맞춥니다. 그래픽·오디오·채널 설정은 해당 libvirt가
지원하는 [도메인 XML](https://libvirt.org/formatdomain.html#graphics-devices)에 맞춰 적용합니다.

```xml
<emulator>/usr/libexec/qemu-kvm</emulator>
```

설정 적용 후 VM을 새로 시작하고, 실행 중인 도메인 XML과 QMP를 확인합니다.
`VM_NAME`은 실제 VM 이름으로 바꿉니다. libvirt 연결에서는 QMP 협상이 처리되므로
`qmp_capabilities`를 별도로 보내지 않습니다.

```bash
virsh dumpxml VM_NAME | grep '<emulator>'
virsh qemu-monitor-command VM_NAME --pretty '{"execute":"query-migrate-capabilities"}'
```

SPICE 포함 변형은 `virsh qemu-monitor-command VM_NAME --pretty '{"execute":"query-spice"}'`도
확인합니다. COLO Only에서 이 명령이 제공되지 않는 것은 정상입니다.

실제 COLO 구성 절차에서 VM 관리 계층과 설정을 맞춘 후 주·보조 VM 각각의
`VM_NAME`에 다음 명령을 적용합니다. 이어서 위 기능·COLO 상태 조회로 확인합니다.

```bash
virsh qemu-monitor-command VM_NAME --pretty \
  '{"execute":"migrate-set-capabilities","arguments":{"capabilities":[{"capability":"x-colo","state":true}]}}'
virsh qemu-monitor-command VM_NAME --pretty '{"execute":"query-colo-status"}'
```

이 기능 설정과 상태 조회만으로 디스크·네트워크 복제가 구성되지는 않습니다.

## 문제 해결

| 증상 | 확인 및 조치 |
| --- | --- |
| DNF가 의존성을 찾지 못함 | 공통 준비의 OS별 저장소와 EPEL 설정을 같은 셸에서 사용했는지 확인합니다. `--nodeps`로 우회하지 않습니다. |
| 저장소 메타데이터가 404임 | 해당 마이너 버전이 보관 저장소로 이동했는지 확인합니다. 공통 준비의 `repo_root` 분기를 같은 버전의 공식 Vault 경로로 수정하고 다시 준비합니다. |
| 업그레이드할 항목이 없음 | 설치된 패키지 버전과 선택 RPM 버전을 비교합니다. 동일 버전 재설치와 높은 버전에서의 다운그레이드를 구분합니다. |
| QEMU 버전 또는 기능이 예상과 다름 | `qemu-kvm`, `/usr/libexec/qemu-kvm`과 libvirt의 `<emulator>`를 확인하고, VM 프로세스를 새로 시작했는지 확인합니다. |
| `libspice-server.so.1`을 찾지 못함 | 패키지의 `/opt/ablestack/qemu/lib` 파일과 실행 파일이 함께 설치되어 있는지 확인하고 동일 RPM을 재설치합니다. |
| `x-colo`가 `false`임 | 사용할 VM의 QMP에서 활성화했는지 확인합니다. 빌드 지원과 VM별 활성화는 별도입니다. |
| `query-colo-status`의 모드가 `none`임 | 기능 검사 프로세스에서는 정상입니다. 실제 주·보조 VM의 복제 연결과 마이그레이션 상태를 확인합니다. |
| libvirt가 SPICE 구성을 거부함 | 호스트 libvirt의 SPICE 지원과 domcapabilities를 확인합니다. |
| SPICE 연결 또는 게스트 기능이 동작하지 않음 | 포트·터널·클라이언트 연결을 먼저 확인한 뒤 게스트 드라이버·에이전트·오디오·채널 설정을 각각 점검합니다. |

## 소스와 빌드

기본 소스는 Rocky 9.8/9.9/10.2/10.3의 공식 `qemu-kvm`과 같은 기반 버전인
**QEMU 10.1.0**입니다. 이 저장소는 QEMU upstream tarball에 ABLESTACK 빌드
옵션을 적용합니다. Rocky 소스 RPM의 배포판 패치 세트를 가져오는 방식은
아니므로 Rocky 공식 RPM과 동일한 패키지는 아닙니다.

SPICE 포함 변형은 공식 spice-server 0.16.0과 spice-protocol 0.14.5 소스에서 빌드합니다.
서버 라이브러리는 RPM 내부에 포함하고 실행 파일의 `$ORIGIN/../lib` RUNPATH로
찾습니다. COLO Only는 `--disable-spice --disable-spice-protocol`로 빌드하며
SPICE 소스·라이브러리·오디오·채널·QXL을 포함하지 않습니다. 두 변형의 기본
KVM·COLO·RBD·VNC 등 나머지 빌드 옵션은 유지합니다.

GitHub Actions의 **ABLESTACK QEMU High-End Release Build**를 수동 실행합니다.
`qemu_version=10.1.0`, `rpm_release=2`, `rocky_target=all`이 기본이며 대상은 9.8/9.9/10.2/10.3입니다.
`build_flavor=colo`는 COLO Only, `spice`는 SPICE 포함, `both`는 두 변형을 빌드합니다.
`rocky_target=9.8,9.9`로 9.x만 선택할 수도 있습니다. 모든 대상의 빌드와 RPM
설치·기능 검증이 통과한 뒤 릴리즈를 게시하며, RPM별 SHA256과 검증 JSON을
함께 제공합니다. 두 변형 빌드에서는 네 OS의 깨끗한 컨테이너에서 실제 설치,
양방향 변형 교체, 기본 QEMU 재설치, 삭제 후 원본 복구까지 검사합니다.
`/usr/libexec/qemu-kvm`과 명령·호환 래퍼로 실행한 실제 프로세스의 `/proc` 정보도
검사해 실행 파일과 프로세스 이름이 `qemu-kvm`인지 확인합니다.

같은 v10.1.0 릴리즈에 변형·리비전별 파일을 추가하며 기존 파일과 태그를 유지합니다.
체크섬은 `SHA256SUMS-spice-r2`, `SHA256SUMS-colo-r2`로 구분합니다.
기존 태그는 초기 SPICE 빌드 커밋을 유지하고, 각 변형의 실제 패키징 커밋은
릴리즈 설명과 검증 JSON의 `build_commit`에 기록합니다. 재빌드 시 해당 커밋을 사용합니다.
