# QEMU 11.1.4 COLO 메모리 검증과 기존 프로세스 전환

[상위 이슈 #16](https://github.com/ablecloud-team/qemu-ablestack/issues/16) · [Epic PR #24](https://github.com/ablecloud-team/qemu-ablestack/pull/24) · [작업 범위](epic-16-colo-vmdesc-leak.md)

## 변경과 적용 대상

11.1.4 r1과 r4는 최초 precopy가 장치 설명을 보낸 후에도 COLO 체크포인트마다 같은 JSON 작성기를 사용한다. r5는 원본이 성공적으로 COLO에 진입할 때 작성기를 해제한다. 프로토콜과 일반 마이그레이션 형식은 유지한다. 기존 대기만 갱신하면 구형 원본에서 증가가 계속된다. 전역 `suppress-vmdesc` 변경은 필요 없다. 10.1.5에서는 이 패치를 사용하지 않는다.

## 후보 빌드와 재현

1. 조직 저장소의 `main`에서 `build-rpm.yml`을 실행한다. 버전은 `11.1.4`, 리비전은 `5`, 대상은 `9.8,9.9`, 변형은 `spice`로 지정한다. 후보 실행 번호 및 Mold 결과 입력란은 비운다. 두 OS의 설치와 런타임 작업이 모두 통과해야 한다.
2. 각 Rocky 환경에서 해시를 고정한 r4를 설치하고 500회까지 계측한 뒤 후보로 업그레이드한다. 별도 KVM 쌍에서 2 vCPU, 64 MiB, SPICE·QXL, 로컬 QCOW2, 10 ms로 후보를 1,200회까지 측정한다. Ceph RBD와 quorum·복제 기능은 격리한 루프백 환경에서 별도로 검사한다.
3. `verification-spice-r5-rocky-*.json`의 `memory_control`과 `memory`를 대조한다. 두 로그의 로드 완료 송신과 수신을 짝지어 계산한다. 스왑이 발생하거나 프로세스가 교체된 시험은 무효다. 50회 예열 뒤 1,000회 이상이 추가 완료돼야 한다. 대조군이 1,000회당 32 MiB 이상 증가해야 하고 후보 증가율은 5 MiB 이하이면서 대조군의 5% 이하여야 한다.
4. 동일한 펌웨어와 라이브러리를 사용할 수 있는 KVM 시험 환경에서 다음 명령으로 초기 장치 설명과 취소·실패 후 재시도를 확인한다. 인자는 각 RPM에서 추출한 실제 실행 파일의 경로다.

```bash
python3 -m unittest discover -s tests
python3 tests/colo_migration_probe.py "$R5" "$R1" "$R4"
```

[격리 측정기](../scripts/verify-qemu.py)의 `verify_pair`에 원본과 대기 경로를 따로 전달하면 같은 QEMU 버전에서 리비전별 혼합을 검사할 수 있다. 100·200·2,000 ms를 각각 시험한다. 구형 원본은 누수를 확인한 시점에 시험을 종료해 호스트 사용량을 제한한다.

## Europa에서 기존 쌍을 전환하는 순서

운영 전환 전 전용 쌍에서 절차를 확인한다. 한 쌍씩 진행한다. 작업 중 보호 공백이 발생할 수 있으므로 서비스의 허용 중단 시간, 대상 호스트 가용 메모리와 스왑, 최신 백업, 실제 사용할 복구 절차를 확인한다.

1. **현재 상태를 기록한다.** Mold의 활성 측·보호 세대·펜싱 상태와 양쪽의 QMP 역할, 체크포인트 진행, 복제 상태를 대조한다. 대상 디스크와 호스트를 식별한다. 호스트가 서로 다른 경우 같은 도메인 UUID만으로 쓰기 주체를 판정할 수 없다.
2. **대기에 먼저 설치한다.** 두 호스트에 맞는 RPM과 해시를 확인한다. ABLESTACK에서는 제공된 `aspkg` 또는 `aspm` 경로를 사용한다. 기존 프로세스는 설치 후에도 이전 바이너리를 계속 실행한다. 지원되는 대기 재구성·재보호 절차로 새 대기를 기동하고 동기화가 끝날 때까지 기다린다. 대기 재구성 중 원본 안정성을 확인한다.
3. **계획 전환을 수행한다.** 원본 호스트에도 후보를 설치한다. Mold의 해당 버전에서 지원하는 전환 절차를 사용한다. 원본 쓰기가 차단됐다는 증거와 동일 세대의 승격 기록을 확인한다. 수정 대기가 활성화되면 애플리케이션 응답과 기록을 대조한다. 장애 시험용 프로세스 종료를 운영 전환에 사용하지 않는다.
4. **구 원본을 수정본으로 복귀시킨다.** 구 원본의 독립 기동을 막고 정상 역복사와 페일백 절차를 거친다. 필요한 경우에만 원래 배치로 복귀한다. 재보호 뒤 두 실행 파일 해시와 다음 표의 판정 기준을 다시 확인한다.
5. **불일치 시 후속 전환을 멈춘다.** 세대·펜싱 불일치, 데이터 불일치, 복제 정지, 역할 중복, 메모리 증가 재발 시 마지막으로 확인한 단일 쓰기 주체를 보존한다. 이전 RPM으로 복귀해야 하면 최신 데이터와 동기화된 대기부터 복구하고 재검증한다. r1·r4로 돌아가면 누수 위험도 돌아온다.

| 확인 항목 | 판정 방법 |
| --- | --- |
| 실행 파일 | 호스트의 설치 파일과 실제 프로세스 해시가 배포한 RPM의 실행 파일과 일치한다. RPM 파일 자체의 체크섬은 별도로 확인한다. |
| 역할 | `query-migrate`가 `colo`, `query-colo-status`가 각각 `primary`와 `secondary`다. 11.1.4에서 양쪽 `x-colo`와 `return-path`가 켜져 있다. |
| 진행 | 양쪽 `query-xen-replication-status`에 오류가 없고 대기의 `colo_send_message`, 원본의 `colo_receive_message`에서 `vmstate-loaded`가 계속 증가한다. 시험 후 trace를 이전 상태로 복원한다. |
| 메모리 | PID·시작 시각이 같은 구간마다 양쪽 `Pss_Anon`과 `SwapPss`, 호스트 `MemAvailable` 및 스왑 입출력 변화를 기록한다. 실행 시간과 완료 횟수를 함께 남긴다. |
| 업무 데이터 | 외부에서 확인한 커밋 번호와 복구된 원장의 순번·해시를 대조한다. 오류나 이중 쓰기 징후가 있으면 다음 쌍으로 넘어가지 않는다. |

각 호스트에서 도메인 이름을 확인한 뒤 읽기 전용으로 점검한다.

```bash
set -eu
pid=$(cat "/run/libvirt/qemu/$domain.pid")
readlink "/proc/$pid/exe"
sha256sum "/proc/$pid/exe" /usr/libexec/qemu-kvm
ps -p "$pid" -o pid,lstart,comm
grep -E '^(Pss_Anon|SwapPss):' "/proc/$pid/smaps_rollup"
grep -E '^(MemAvailable|SwapFree):' /proc/meminfo
grep -E '^(pswpin|pswpout|oom_kill) ' /proc/vmstat
for op in query-colo-status query-migrate query-migrate-capabilities query-xen-replication-status
do
  virsh qemu-monitor-command "$domain" --pretty "{\"execute\":\"$op\"}"
done
```

## 게시 조건

이번 실환경 검증은 승인된 변경에 따라 안정화 후 연속 10분 이상 측정한다. 이 구간과 장애 시험을 분리한다. 24시간 지속성이나 물리 호스트 전원 차단에 대한 보증은 포함하지 않는다.

동일한 조직 main SHA에서 같은 입력과 성공한 후보 실행 번호를 `candidate_run_id`로 지정한다. `mold_evidence`는 운영자가 검증한 사실을 담은 JSON이다. 실행 번호와 배포 파일 해시를 다시 검사하며, 누락한 항목은 공개를 차단한다. 다음 필드에 실제 값만 기록한다.

- `candidate_run_id`는 정수, `rpm_sha256`은 OS별 RPM 해시 객체, `host_os`는 시험 OS 문자열, `executables`는 primary와 secondary의 실행 파일 해시 객체, `roles`는 두 역할을 순서대로 담은 배열이다.
- `seconds`, `sent`, `received`, `transactions`, `reprotect_sent`, `reprotect_received`는 관측한 시간과 건수다. `replication_errors`, `missing`, `duplicates`, `corrupt`는 모두 0이어야 한다.
- `rbd`, `guest_ok`, `mixed_revisions`, `migration`, `primary_failover`, `secondary_failure`, `reverse_direction`, `single_writer`, `failback`, `reprotected`, `integrity`, `clean_release`, `memory_stable`은 검증한 경우에만 true로 설정한다.

기존 태그와 자산을 보존하고 검증한 후보만 추가한다. 공개 후 내려받은 파일의 SHA-256, RPM 리비전, 검증 보고서와 후보 실행 번호를 다시 대조한다.
