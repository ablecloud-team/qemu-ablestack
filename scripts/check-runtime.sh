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
docker exec "$vm" dnf install -y "./${rpms[0]}"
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
    --output "/tmp/$report"
docker cp "$vm:/tmp/$report" "dist/$flavor/$report"
