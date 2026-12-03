%define debug_package %{nil}
%define _optprefix /opt/ablestack/qemu
%define spice_version 0.16.0
%define spice_protocol_version 0.14.5

Name:           qemu-ablestack
Version:        %{?_version}%{!?_version:10.1.0}
Release:        %{?_release}%{!?_release:1}
Summary:        ABLESTACK Custom QEMU (FT/High-Perf)

License:        GPLv2 and LGPLv2+ and BSD
URL:            https://www.qemu.org
Source0:        https://download.qemu.org/qemu-%{version}.tar.xz
Source1:        https://www.spice-space.org/download/releases/spice-%{spice_version}.tar.bz2
Source2:        https://www.spice-space.org/download/releases/spice-protocol-%{spice_protocol_version}.tar.xz
Source3:        verify-qemu.py

BuildRequires:  gcc, make, ninja-build, python3-pip, python3-tomli
BuildRequires:  glib2-devel, pixman-devel, zlib-devel, libfdt-devel
BuildRequires:  libaio-devel, liburing-devel, libcap-ng-devel, libattr-devel, libseccomp-devel
BuildRequires:  libusb1-devel, nettle-devel, gnutls-devel, cyrus-sasl-devel
BuildRequires:  swtpm-devel, libcacard-devel, mesa-libGL-devel, usbredir-devel, libepoxy-devel
BuildRequires:  libzstd-devel, lzo-devel, snappy-devel, librbd-devel, libblkio-devel
BuildRequires:  device-mapper-multipath-devel, numactl-devel, rdma-core-devel, libpmem-devel
BuildRequires:  gcc-c++, meson, pkgconf-pkg-config, openssl-devel, libjpeg-turbo-devel
BuildRequires:  opus-devel, lz4-devel, gstreamer1-devel, gstreamer1-plugins-base-devel, orc-devel
BuildRequires:  python3-six, python3-pyparsing
BuildRequires:  libcurl-devel, libxml2-devel, systemd-devel, libcap-devel, swtpm-tools
Provides:       bundled(spice-server) = %{spice_version}
Provides:       bundled(spice-protocol) = %{spice_protocol_version}

%description
ABLESTACK Custom QEMU. Support for COLO FT (x-colo), SPICE display/audio,
io_uring, and vhost-vdpa. Includes a private SPICE server runtime.

%prep
%autosetup -n qemu-%{version}
printf '%s  %s\n' \
    0a6ec9528f05371261bbb2d46ff35e7b5c45ff89bb975a99af95a5f20ff4717d %{SOURCE1} \
    baf58449f6e89d19f475899ad5fb9196fdc46c03cc53233f4e39cf2978f9cff7 %{SOURCE2} | sha256sum -c -
tar -xf %{SOURCE1}
tar -xf %{SOURCE2}
cp spice-%{spice_version}/COPYING COPYING.spice
cp spice-protocol-%{spice_protocol_version}/COPYING COPYING.spice-protocol

%build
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
    --enable-spice \
    --enable-spice-protocol \
    --disable-virglrenderer \
    --disable-werror \
    --audio-drv-list=spice \
    --disable-debug-info \
    --disable-debug-tcg \
    --extra-cflags="-O2 -fno-strict-aliasing" \
    --extra-ldflags="-Wl,-rpath,%{_optprefix}/lib"

make %{?_smp_mflags}

%install
%make_install
mkdir -p %{buildroot}%{_optprefix}/lib
cp -a spice-runtime/lib/libspice-server.so* %{buildroot}%{_optprefix}/lib/
mkdir -p %{buildroot}/usr/local/bin
ln -sf %{_optprefix}/bin/qemu-system-x86_64 %{buildroot}/usr/local/bin/ablestack-qemu

%check
LD_LIBRARY_PATH=%{buildroot}%{_optprefix}/lib \
    python3 %{SOURCE3} --qemu %{buildroot}%{_optprefix}/bin/qemu-system-x86_64

%files
%license COPYING COPYING.spice COPYING.spice-protocol
%{_optprefix}/*
/usr/local/bin/ablestack-qemu

%changelog
* Thu Dec 03 2026 AbleCloud Admin <admin@ablecloud.io>
- Enable SPICE server/protocol/audio with a bundled private SPICE runtime
- Verify x-colo activation and SPICE/QXL features on the built binary
- Default to QEMU 10.1.0, the qemu-kvm base version in Rocky Linux 9.8/9.9
- Declare the libattr dependency required by --enable-attr

* Sat Feb 21 2026 AbleCloud Admin <admin@ablecloud.io>
- Matrix Build for Rocky 9.6/10.1 and QEMU 9.1/10.2
