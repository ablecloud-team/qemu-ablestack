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

- 빌드 대상: Rocky Linux 9.6, 9.8, 9.9, 10.1 / x86_64
- 각 OS 마이너 버전의 공식 저장소를 사용하며, 지원이 종료된 버전은 Vault를 사용합니다.
- RPM Release에 OS 마이너 버전을 포함해 파일명 중복을 방지합니다.
  예: `qemu-ablestack-10.1.0-1.el9_8.x86_64.rpm`,
  `qemu-ablestack-10.1.0-1.el9_9.x86_64.rpm`
- 설치 위치: `/opt/ablestack/qemu`
- 실행 링크: `/usr/local/bin/ablestack-qemu`

빌드 설정 반영만으로 Rocky 9.8/9.9에서의 빌드 성공이나 VM 실행 검증을
보장하지 않습니다. 배포 전 해당 OS에서 별도 검증이 필요합니다.
