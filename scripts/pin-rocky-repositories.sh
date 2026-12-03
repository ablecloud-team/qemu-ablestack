#!/bin/sh
set -eu
ROCKY_VERSION=$1
case "$ROCKY_VERSION" in 9.8|9.9|10.2|10.3) ;; *) exit 1 ;; esac
case "$ROCKY_VERSION" in
  9.9|10.3) REPOSITORY_ROOT="https://dl.rockylinux.org/pub/rocky/$ROCKY_VERSION" ;;
  *) REPOSITORY_ROOT="https://dl.rockylinux.org/vault/rocky/$ROCKY_VERSION" ;;
esac
MAJOR_VER=${ROCKY_VERSION%%.*}
mkdir -p /etc/yum.repos.d/ablestack-backup
for repo_file in /etc/yum.repos.d/*.repo; do
  [ -f "$repo_file" ] || continue
  mv "$repo_file" /etc/yum.repos.d/ablestack-backup/
done
for repo in BaseOS AppStream CRB devel extras; do
  cat >> /etc/yum.repos.d/ablestack-build.repo <<EOF
[ablestack-${repo}]
name=Rocky Linux ${ROCKY_VERSION} - ${repo}
baseurl=${REPOSITORY_ROOT}/${repo}/\$basearch/os/
enabled=1
gpgcheck=1
gpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-Rocky-${MAJOR_VER}
EOF
done
dnf clean all
