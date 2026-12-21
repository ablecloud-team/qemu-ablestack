%define debug_package %{nil}
%define _optprefix /opt/ablestack/qemu
%define spice_version 0.16.0
%define spice_protocol_version 0.14.5
%bcond_without spice

%if %{with spice}
Name:           qemu-ablestack
Conflicts:      qemu-ablestack-colo
%else
Name:           qemu-ablestack-colo
Conflicts:      qemu-ablestack
%endif
Version:        %{?_version}%{!?_version:11.1.4}
%if "%{version}" == "10.1.5" || "%{version}" == "11.1.4"
Release:        %{?_release}%{!?_release:5}
%else
Release:        %{?_release}%{!?_release:4}
%endif
Summary:        ABLESTACK Custom QEMU (FT/High-Perf)

%if %{with spice}
License:        GPLv2 and LGPLv2+ and BSD
%else
License:        GPLv2
%endif
URL:            https://www.qemu.org
Source0:        https://download.qemu.org/qemu-%{version}.tar.xz
%if %{with spice}
Source1:        https://www.spice-space.org/download/releases/spice-%{spice_version}.tar.bz2
Source2:        https://www.spice-space.org/download/releases/spice-protocol-%{spice_protocol_version}.tar.xz
%endif
Source3:        verify-qemu.py
Source4:        qemu-entrypoint.py
%if "%{version}" == "10.1.5"
Patch0:         qemu-10.1.5-colo-checkpoint-bql.patch
%endif
%if "%{version}" == "10.1.5" || "%{version}" == "11.1.4"
Patch1:         qemu-colo-mirror-errno.patch
%endif
%if "%{version}" == "11.1.4"
Patch2:         qemu-11.1.4-colo-vmdesc.patch
%endif

BuildRequires:  gcc, make, ninja-build, python3-pip, python3-tomli, python3-setuptools, python3-wheel
BuildRequires:  glib2-devel, pixman-devel, zlib-devel, libfdt-devel
BuildRequires:  libaio-devel, liburing-devel, libcap-ng-devel, libattr-devel, libseccomp-devel
BuildRequires:  libusb1-devel, nettle-devel, gnutls-devel, cyrus-sasl-devel
BuildRequires:  swtpm-devel, libcacard-devel, mesa-libGL-devel, usbredir-devel, libepoxy-devel
BuildRequires:  libzstd-devel, lzo-devel, snappy-devel, librbd-devel, libblkio-devel
BuildRequires:  device-mapper-multipath-devel, numactl-devel, rdma-core-devel, libpmem-devel
BuildRequires:  gcc-c++, meson, pkgconf-pkg-config, openssl-devel, libjpeg-turbo-devel
%if %{with spice}
BuildRequires:  opus-devel, lz4-devel, gstreamer1-devel, gstreamer1-plugins-base-devel, orc-devel
BuildRequires:  python3-six, python3-pyparsing, patchelf
Provides:       bundled(spice-server) = %{spice_version}
Provides:       bundled(spice-protocol) = %{spice_protocol_version}
%endif
BuildRequires:  libcurl-devel, libxml2-devel, systemd-devel, libcap-devel, swtpm-tools
Requires:       python3, coreutils, policycoreutils, libselinux-utils, qemu-kvm-core

%description
%if %{with spice}
ABLESTACK Custom QEMU. Support for COLO FT (x-colo), SPICE display/audio, QXL, Ceph RBD,
io_uring, and vhost-vdpa. Includes a private SPICE server runtime.
%else
ABLESTACK Custom QEMU with COLO FT (x-colo), io_uring, and vhost-vdpa.
SPICE server, protocol, audio, channels, and QXL support are disabled.
%endif

%prep
%if "%{version}" == "10.1.5"
echo "1f1209b4db82e6c4417eaf6e7e0b073563572a042d9fb7492b084ba65a9c0693  %{SOURCE0}" | sha256sum -c -
%endif
%if "%{version}" == "11.1.4"
echo "2ec793f6eb71425797906837e05f7539df2ba580810d5bcfcbb06f2dc9b07458  %{SOURCE0}" | sha256sum -c -
%endif
%autosetup -p1 -n qemu-%{version}
%if %{with spice}
printf '%s  %s\n' \
    0a6ec9528f05371261bbb2d46ff35e7b5c45ff89bb975a99af95a5f20ff4717d %{SOURCE1} \
    baf58449f6e89d19f475899ad5fb9196fdc46c03cc53233f4e39cf2978f9cff7 %{SOURCE2} | sha256sum -c -
tar -xf %{SOURCE1}
tar -xf %{SOURCE2}
cp spice-%{spice_version}/COPYING COPYING.spice
cp spice-protocol-%{spice_protocol_version}/COPYING COPYING.spice-protocol
%endif

%build
%if %{with spice}
# Build the official SPICE sources privately; Rocky 9 does not ship spice-server.
SPICE_PREFIX="$PWD/spice-runtime"
export PKG_CONFIG_PATH="$SPICE_PREFIX/lib/pkgconfig:$SPICE_PREFIX/share/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"
meson setup spice-protocol-build spice-protocol-%{spice_protocol_version} \
    --prefix="$SPICE_PREFIX" --libdir=lib --wrap-mode=nodownload
ninja -C spice-protocol-build install
meson setup spice-build spice-%{spice_version} \
    --prefix="$SPICE_PREFIX" --libdir=lib --wrap-mode=nodownload \
    -Dmanual=false -Dtests=false -Dgstreamer=1.0 \
    -Dopus=enabled -Dsmartcard=enabled -Dsasl=true -Dlz4=true
ninja -C spice-build install
%endif

%if %{with spice}
SPICE_OPTIONS="--enable-spice --enable-spice-protocol"
%else
SPICE_OPTIONS="--disable-spice --disable-spice-protocol"
%endif

./configure --target-list=x86_64-softmmu \
    --prefix=%{_optprefix} \
    --interp-prefix=%{_optprefix}/gnemul/ \
    --enable-kvm \
    --enable-replication \
    --enable-colo-proxy \
    --enable-linux-io-uring \
    --enable-system \
    --disable-modules \
    --enable-cap-ng \
    --enable-attr \
    --enable-seccomp \
    --enable-libusb \
    --enable-usb-redir \
    --enable-tpm \
    --enable-vhost-net \
    --enable-vhost-user \
    --enable-vhost-vdpa \
    --enable-vnc \
    --enable-gnutls \
    --enable-vnc-sasl \
    --enable-smartcard \
    --enable-guest-agent \
    --enable-opengl \
    --enable-zstd \
    --enable-lzo \
    --enable-snappy \
    --enable-rbd \
    --enable-blkio \
    --enable-mpath \
    --enable-numa \
    --enable-rdma \
    --enable-libpmem \
    --disable-libiscsi \
    --disable-libnfs \
    $SPICE_OPTIONS \
    --disable-virglrenderer \
    --disable-werror \
    --audio-drv-list= \
    --disable-debug-info \
    --disable-debug-tcg \
    --extra-cflags="-O2 -fno-strict-aliasing"

make %{?_smp_mflags}

%install
%make_install
mv %{buildroot}%{_optprefix}/bin/qemu-system-x86_64 %{buildroot}%{_optprefix}/bin/qemu-kvm
cat > %{buildroot}%{_optprefix}/bin/qemu-system-x86_64 <<'EOF'
#!/bin/sh
exec %{_optprefix}/bin/qemu-kvm "$@"
EOF
chmod 0755 %{buildroot}%{_optprefix}/bin/qemu-system-x86_64
%if %{with spice}
mkdir -p %{buildroot}%{_optprefix}/lib
cp -a spice-runtime/lib/libspice-server.so* %{buildroot}%{_optprefix}/lib/
patchelf --set-rpath '$ORIGIN/../lib' %{buildroot}%{_optprefix}/bin/qemu-kvm
%endif
mkdir -p %{buildroot}/usr/local/bin
cp %{buildroot}%{_optprefix}/bin/qemu-system-x86_64 %{buildroot}/usr/local/bin/ablestack-qemu
mkdir -p %{buildroot}%{_bindir} %{buildroot}%{_libexecdir}
ln -s /usr/libexec/qemu-kvm %{buildroot}%{_bindir}/qemu-kvm
install -m 0755 %{SOURCE4} %{buildroot}%{_libexecdir}/qemu-ablestack-entrypoint.py
install -d -m 0700 %{buildroot}%{_localstatedir}/lib/qemu-ablestack

%check
python3 %{SOURCE3} --qemu %{buildroot}%{_optprefix}/bin/qemu-kvm \
    --flavor %{?with_spice:spice}%{!?with_spice:colo}

%post
/usr/bin/python3 %{_libexecdir}/qemu-ablestack-entrypoint.py install

%posttrans
/usr/bin/python3 %{_libexecdir}/qemu-ablestack-entrypoint.py install

%transfiletriggerin -- /usr/libexec/ %{_optprefix}/bin/
RELINK=0
while IFS= read -r file; do
    case "$file" in
        /usr/libexec/qemu-kvm|%{_optprefix}/bin/qemu-kvm) RELINK=1 ;;
    esac
done
if [ "$RELINK" -eq 1 ]; then
    /usr/bin/python3 %{_libexecdir}/qemu-ablestack-entrypoint.py install
fi

%preun
if [ "$1" -eq 0 ]; then
%if %{with spice}
    OTHER=qemu-ablestack-colo
%else
    OTHER=qemu-ablestack
%endif
    if ! rpm -q "$OTHER" >/dev/null 2>&1; then
        /usr/bin/python3 %{_libexecdir}/qemu-ablestack-entrypoint.py restore
    fi
fi

%files
%license COPYING
%if %{with spice}
%license COPYING.spice COPYING.spice-protocol
%endif
%{_optprefix}/*
/usr/local/bin/ablestack-qemu
%{_bindir}/qemu-kvm
%{_libexecdir}/qemu-ablestack-entrypoint.py
%dir %attr(0700,root,root) %{_localstatedir}/lib/qemu-ablestack

%changelog
* Mon Dec 21 2026 AbleCloud Admin <admin@ablecloud.io> - 11.1.4-5
- Release the initial VM description on successful COLO entry

* Tue Dec 15 2026 AbleCloud Admin <admin@ablecloud.io>
- Preserve chardev write errors across the COLO send coroutine

* Tue Dec 15 2026 AbleCloud Admin <admin@ablecloud.io> - 10.1.5-2
- Backport the COLO RAM-save BQL fix for repeated TCG checkpoints

* Tue Dec 15 2026 AbleCloud Admin <admin@ablecloud.io> - 10.1.5-1
- Pin QEMU 10.1.5 and verify VNC TLS and version-specific COLO capabilities

* Tue Dec 15 2026 AbleCloud Admin <admin@ablecloud.io> - 11.1.4-1
- Build QEMU 11.1.4 for Rocky 9.8 and 9.9 with SPICE, QXL, RBD and COLO
- Enable the migration return path required by x-colo

* Thu Dec 03 2026 AbleCloud Admin <admin@ablecloud.io>
- Add a mutually exclusive qemu-ablestack-colo variant built without SPICE
- Install the real runtime as qemu-kvm and manage Rocky's canonical entry point
- Enable SPICE server/protocol/audio with a bundled private SPICE runtime
- Verify x-colo activation and SPICE/QXL features on the built binary
- Default to QEMU 10.1.0, the qemu-kvm base version in Rocky Linux 9.8/9.9
- Declare the libattr dependency required by --enable-attr

* Sat Feb 21 2026 AbleCloud Admin <admin@ablecloud.io>
- Matrix Build for Rocky 9.6/10.1 and QEMU 9.1/10.2
