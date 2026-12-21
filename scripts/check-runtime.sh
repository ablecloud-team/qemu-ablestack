#!/bin/bash
# Run on a disposable GitHub-hosted Linux runner with Docker.
set -euo pipefail
rocky=$1
flavor=$2
revision=$3
package=qemu-ablestack
if [[ $flavor == colo ]]; then package=qemu-ablestack-colo; fi
report="verification-$flavor-r$revision-rocky-$rocky.json"
ceph_image=quay.io/ceph/ceph@sha256:7c69e59beaeea61ca714e71cb84ff6d5e533db7f1fd84143dd9ba6649a5fd2ec
accel=tcg
device=()
if [[ -c /dev/kvm ]]; then
    accel=kvm
    device=(--device /dev/kvm)
fi
vm=$(docker run -d "${device[@]}" -v "$PWD:/work:ro" -w /work \
    "rockylinux/rockylinux:$rocky" sleep infinity)
cleanup() {
    if [[ -n ${cluster:-} ]]; then
        docker logs "$cluster" || true
        docker rm -f "$cluster"
    fi
    docker rm -f "$vm"
}
trap cleanup EXIT
docker exec "$vm" sh scripts/pin-rocky-repositories.sh "$rocky"
docker exec "$vm" dnf install -y epel-release python3 qemu-kvm-core
rpms=(dist/"$flavor"/*.rpm)
[[ ${#rpms[@]} == 1 && -f ${rpms[0]} ]]
extra=()
if [[ ${rpms[0]} == dist/spice/qemu-ablestack-10.1.5-* ]]; then
    [[ $accel == kvm ]]
    case $rocky in
        9.8) old_hash=88fccd909d026def70162b2104e6ae66afe24a03e3833fc7a68669ee71763fe0
             current_hash=911757e61442a2f09c791e1fef19bcfa15a2a314ac347f2a57afa22fdea43aaa ;;
        9.9) old_hash=2f2b4cc481cd924d32ed839f0902ca12f90b760bc3c4c48853065f4dd4e3efb0
             current_hash=3ea5e1d2844f38bfbae1154b2ae161d49ce4fed9fcbdc6dfa6f57419d23ec8ec ;;
        *) exit 1 ;;
    esac
    mkdir -p baseline
    old="qemu-ablestack-10.1.0-2.el${rocky/./_}.x86_64"
    current="qemu-ablestack-11.1.4-1.el${rocky/./_}.x86_64"
    releases=https://github.com/ablecloud-team/qemu-ablestack/releases/download
    curl -fsSL --retry 4 "$releases/v10.1.0/$old.rpm" -o "baseline/$old.rpm"
    curl -fsSL --retry 4 "$releases/v11.1.4/$current.rpm" -o "baseline/$current.rpm"
    printf '%s  baseline/%s.rpm\n' "$old_hash" "$old" "$current_hash" "$current" | sha256sum -c -
    docker exec "$vm" dnf install -y "./baseline/$old.rpm"
    before=$(docker exec "$vm" rpm -q qemu-ablestack)
    [[ $before == "$old" ]]
    docker exec "$vm" dnf upgrade -y "./${rpms[0]}"
    extra=(--also-tcg --upgraded-from "$before")
elif [[ ${rpms[0]} == dist/spice/qemu-ablestack-11.1.4-* && $rocky == 9.[89] ]]; then
    [[ $accel == kvm ]]
    case $rocky in
        9.8) hash=078620355854767d01ef3b17f00260a371b64ea63feea0a4636fa616a407e1c0 ;;
        9.9) hash=60a9c477993b65898ef2d99aa0cbe9c82007cd5c50ef70cad13791a592ad2ef6 ;;
    esac
    mkdir -p baseline
    control="qemu-ablestack-11.1.4-4.el${rocky/./_}.x86_64"
    curl -fsSL --retry 4 "https://github.com/ablecloud-team/qemu-ablestack/releases/download/v11.1.4/$control.rpm" \
        -o "baseline/$control.rpm"
    echo "$hash  baseline/$control.rpm" | sha256sum -c -
    docker exec "$vm" dnf install -y "./baseline/$control.rpm"
    docker exec "$vm" python3 scripts/verify-qemu.py --qemu /usr/libexec/qemu-kvm \
        --flavor spice --rpm-package "$package" --rpm-file "baseline/$control.rpm" \
        --memory-trial control --output /tmp/control.json
    docker cp "$vm:/tmp/control.json" baseline/control.json
    docker exec "$vm" dnf upgrade -y "./${rpms[0]}"
    extra=(--memory-trial candidate --upgraded-from "$control")
else
    docker exec "$vm" dnf install -y "./${rpms[0]}"
fi
docker network disconnect bridge "$vm"
cluster=$(docker run -d --network "container:$vm" --entrypoint /bin/bash \
    -v "$PWD/scripts/test-ceph.sh:/test-ceph.sh:ro" "$ceph_image" /test-ceph.sh)
for ((i=0; i<90; i++)); do
    if docker exec "$cluster" test -f /tmp/ready; then break; fi
    [[ $(docker inspect -f '{{.State.Running}}' "$cluster") == true ]]
    sleep 2
done
docker exec "$cluster" test -f /tmp/ready
docker exec "$vm" python3 scripts/verify-qemu.py --qemu /usr/libexec/qemu-kvm \
    --flavor "$flavor" --rpm-package "$package" --rpm-file "${rpms[0]}" \
    --entrypoints --runtime --test-rbd \
    --accel "$accel" --rocky-version "$rocky" --build-commit "$GITHUB_SHA" \
    "${extra[@]}" --output "/tmp/$report"
docker cp "$vm:/tmp/$report" "dist/$flavor/$report"
if [[ -n ${control:-} ]]; then
    python3 - "dist/$flavor/$report" <<'PY'
import json, pathlib, runpy, sys
report = pathlib.Path(sys.argv[1])
data = json.loads(report.read_text())
control = json.loads(pathlib.Path('baseline/control.json').read_text())
before, after = runpy.run_path('scripts/verify-qemu.py')['validate_memory'](
    control['memory'], data['memory'])
print(f'Anon KiB per 1000 checkpoints: r4={before:.1f}, candidate={after:.1f}')
data['memory_control'] = control['memory']
data['memory_control_sha256'] = control['rpm_sha256']
report.write_text(json.dumps(data, indent=2) + '\n')
PY
fi
if [[ -n ${current:-} ]]; then
    # Exercise the published 11.1.4 binary with the updated verifier and the same Ceph fixture.
    docker exec "$vm" dnf --disablerepo='*' upgrade -y "./baseline/$current.rpm"
    docker exec "$vm" python3 scripts/verify-qemu.py --qemu /usr/libexec/qemu-kvm \
        --flavor spice --rpm-package qemu-ablestack --rpm-file "baseline/$current.rpm" \
        --entrypoints --runtime --test-rbd --accel kvm --also-tcg --rocky-version "$rocky" \
        --output /tmp/regression.json
    docker cp "$vm:/tmp/regression.json" baseline/regression.json
    python3 - "dist/$flavor/$report" <<'PY'
import json, pathlib, sys
report = pathlib.Path(sys.argv[1])
data = json.loads(report.read_text())
data['regression'] = json.loads(pathlib.Path('baseline/regression.json').read_text())
report.write_text(json.dumps(data, indent=2) + '\n')
PY
fi
