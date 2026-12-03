# qemu-ablestack
Customized QEMU for ABLESTACK.  Enables Fault Tolerance (COLO), io_uring, vhost-vdpa, and Hardware Acceleration.

## 기본 소스 버전

기본 빌드 소스는 **QEMU 10.1.0**입니다. Rocky Linux 9.8과 9.9의 공식
`qemu-kvm` 패키지가 사용하는 기반 버전에 맞췄습니다.

| Rocky Linux | 공식 qemu-kvm 패키지 버전 (2026-12-03 기준) |
| --- | --- |
| 9.8 | `10.1.0-17.el9_8.9` |
| 9.9 | `10.1.0-24.el9_9.1` |

공식 패키지 목록: [Rocky 9.8](https://dl.rockylinux.org/vault/rocky/9.8/AppStream/x86_64/os/Packages/q/),
[Rocky 9.9](https://dl.rockylinux.org/pub/rocky/9.9/AppStream/x86_64/os/Packages/q/).

이 저장소는 `https://download.qemu.org/qemu-10.1.0.tar.xz`를 사용하고
ABLESTACK 빌드 옵션을 적용합니다. Rocky의 소스 RPM과 배포판 패치 세트를
가져오는 방식은 아니므로, Rocky 공식 RPM과 동일한 패키지는 아닙니다.

## 빌드 및 릴리즈

GitHub Actions의 **ABLESTACK QEMU High-End Release Build**를 수동 실행합니다.
`qemu_version` 기본값은 `10.1.0`이며 다른 소스 버전도 입력할 수 있습니다.
실행하면 RPM 빌드 후 GitHub Release에 게시합니다.

기본 대상(`rocky_target=all`)은 Rocky 9.8/9.9/10.1/10.2입니다.
`rocky_target=9.8,9.9`로 9.x만 선택할 수도 있습니다.
모든 대상의 RPM 설치 및 기능 검증이 성공한 뒤 릴리즈를 게시합니다.

- 빌드 대상: Rocky Linux 9.8, 9.9, 10.1, 10.2 / x86_64
- 각 OS 마이너 버전의 공식 저장소를 사용하며, 지원이 종료된 버전은 Vault를 사용합니다.
- RPM Release에 OS 마이너 버전을 포함해 파일명 중복을 방지합니다.
  예: `qemu-ablestack-10.1.0-1.el9_8.x86_64.rpm`,
  `qemu-ablestack-10.1.0-1.el9_9.x86_64.rpm`
- 설치 위치: `/opt/ablestack/qemu`
- 실행 링크: `/usr/local/bin/ablestack-qemu`

## COLO 및 SPICE 기능

`--enable-replication`과 `--enable-colo-proxy`를 유지해 `x-colo` QMP 기능을
제공합니다. `x-colo`는 VM별로 QMP에서 활성화하는 마이그레이션 기능입니다.

SPICE 서버·프로토콜·오디오를 명시적으로 활성화하며, QXL, `spicevmc`,
`spiceport`, 기존 USB 리디렉션·스마트카드·OpenGL 지원을 함께 제공합니다.
Rocky 9에 없는 SPICE 런타임은 공식 spice-server 0.16.0과 spice-protocol
0.14.5 소스에서 빌드합니다. 서버 라이브러리는 `/opt/ablestack/qemu/lib`에
포함하므로 별도 SPICE 저장소를 추가할 필요가 없습니다.
SPICE 오디오 드라이버는 SPICE 라이브러리가 발견되면 자동으로 포함되므로
`audio-drv-list`에 별도 값을 넣지 않습니다.

`scripts/verify-qemu.py`는 빌드 시와 RPM 설치 후에 QMP로 `x-colo` 활성화,
COLO 프록시 객체, SPICE Unix 소켓 서버·오디오·문자 장치·QXL을 검사합니다.
검증 결과 JSON과 RPM의 `SHA256SUMS`를 릴리즈에 함께 게시합니다. 이 검사는
여러 VM 사이의 COLO 장애 전환이나 실제 클라이언트 화면·오디오 시험을 대신하지 않습니다.
