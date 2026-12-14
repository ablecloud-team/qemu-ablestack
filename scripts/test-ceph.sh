#!/bin/bash
# Disposable CI container only. The two test containers share only loopback.
set -euo pipefail
[[ -f /.dockerenv && ! -e /etc/ceph/ceph.conf && ! -e /var/lib/ceph/mon/ceph-a ]]
[[ $(ls /sys/class/net) == lo ]]
mkdir -p /etc/ceph /var/{log,run}/ceph /var/lib/ceph/{mon/ceph-a,osd/ceph-0,mgr/ceph-a}
fsid=$(uuidgen)
cat >/etc/ceph/ceph.conf <<EOF
[global]
fsid = $fsid
mon initial members = a
mon host = 127.0.0.1:6789
public addr = 127.0.0.1
cluster addr = 127.0.0.1
auth cluster required = none
auth service required = none
auth client required = none
osd pool default size = 1
osd pool default min size = 1
osd pool default pg autoscale mode = off
osd crush chooseleaf type = 0
osd objectstore = bluestore
bluestore block size = 2147483648
osd memory target = 1073741824
mon allow pool size one = true
[mon.a]
mon addr = 127.0.0.1:6789
EOF
monmaptool --create --fsid "$fsid" --add a 127.0.0.1:6789 /tmp/monmap
ceph-mon -i a --mkfs --monmap /tmp/monmap
ceph-mon -i a -f &
timeout 45 ceph -s
ceph-mgr -i a -f &
osd_id=$(uuidgen)
ceph osd create "$osd_id" 0
ceph-osd -i 0 --mkfs --osd-uuid "$osd_id"
ceph-osd -i 0 -f &
until ceph osd stat | grep -q '1 up'; do sleep 1; done
ceph osd pool create testpool 8
ceph osd pool application enable testpool rbd
timeout 60 rbd pool init testpool
ceph -s
touch /tmp/ready
wait -n
