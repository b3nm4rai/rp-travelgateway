#!/bin/bash
# Exercise the exact hosts file syntax and HUP on an isolated DHCP link.
set -euo pipefail
test ! -e /run/netns/tgdhcp
test ! -e /run/netns/tgstation
work=$(mktemp -d)
chmod 755 "$work"
ip netns add tgdhcp
cleanup(){
 if [ -f "$work/dns.pid" ]; then kill "$(cat "$work/dns.pid")" 2>/dev/null || true; fi
 ip netns del tgdhcp
 ip netns del tgstation
 rm -f "$work/dns.pid" "$work/hosts" "$work/leases"
 rmdir "$work"
}
trap cleanup EXIT
ip netns add tgstation
ip -n tgdhcp link add lan0 type veth peer name client0 netns tgstation
ip -n tgdhcp addr add 192.168.253.1/24 dev lan0
ip -n tgdhcp link set lo up
ip -n tgdhcp link set lan0 up
ip -n tgstation link set client0 address 02:00:00:00:12:34
ip -n tgstation link set client0 up
touch "$work/hosts"
ip netns exec tgdhcp dnsmasq -C /dev/null --port=0 --interface=lan0 --bind-interfaces --dhcp-hostsfile="$work/hosts" --dhcp-range=192.168.253.100,192.168.253.200,255.255.255.0,1h --dhcp-leasefile="$work/leases" --pid-file="$work/dns.pid"
echo '02:00:00:00:12:34,192.168.253.15' >"$work/hosts"
kill -HUP "$(cat "$work/dns.pid")"
sleep 1
ip netns exec tgstation busybox udhcpc -f -q -n -t 3 -i client0 -s /bin/true 2>&1 | grep 'lease of 192.168.253.15 '
echo 'PASS isolated DHCP reservation after SIGHUP'
