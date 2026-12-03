#!/bin/sh
# Run only in the disposable CI container.
set -eu
ROCKY_VERSION=$1
RPM_RELEASE=$2
dnf install -y qemu-kvm-core python3
WORK_DIR=$(mktemp -d)
trap 'rm -rf "$WORK_DIR"' EXIT
sha256sum /usr/libexec/qemu-kvm > "$WORK_DIR/original.sha256"

dnf install -y ./packages/spice/*.rpm
python3 scripts/verify-qemu.py --qemu /usr/libexec/qemu-kvm --flavor spice \
  --rpm-package qemu-ablestack --entrypoints

dnf swap -y qemu-ablestack ./packages/colo/*.rpm
python3 scripts/verify-qemu.py --qemu /usr/libexec/qemu-kvm --flavor colo \
  --rpm-package qemu-ablestack-colo --entrypoints
dnf reinstall -y qemu-kvm-core
python3 scripts/verify-qemu.py --qemu /usr/libexec/qemu-kvm --flavor colo \
  --rpm-package qemu-ablestack-colo --entrypoints
dnf reinstall -y ./packages/colo/*.rpm
python3 scripts/verify-qemu.py --qemu /usr/libexec/qemu-kvm --flavor colo \
  --rpm-package qemu-ablestack-colo --entrypoints
dnf remove -y qemu-ablestack-colo
sha256sum -c "$WORK_DIR/original.sha256"
test ! -L /usr/libexec/qemu-kvm

dnf install -y ./packages/colo/*.rpm
python3 scripts/verify-qemu.py --qemu /usr/libexec/qemu-kvm --flavor colo \
  --rpm-package qemu-ablestack-colo --entrypoints
dnf swap -y qemu-ablestack-colo ./packages/spice/*.rpm
python3 scripts/verify-qemu.py --qemu /usr/libexec/qemu-kvm --flavor spice \
  --rpm-package qemu-ablestack --entrypoints
dnf remove -y qemu-ablestack
sha256sum -c "$WORK_DIR/original.sha256"
test ! -L /usr/libexec/qemu-kvm
echo "Rocky $ROCKY_VERSION RPM revision $RPM_RELEASE: install, both swaps, reinstall, native update and restoration PASS"
