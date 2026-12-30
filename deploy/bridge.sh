#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
install -d -m700 /etc/travel-gateway/network
exists(){ nmcli -g connection.uuid connection show "$1" >/dev/null 2>&1; }
if ! exists 'Travel Bridge'; then
 addr=192.168.253.1/24
 span=192.168.253.100,192.168.253.200
 if exists 'Travel LAN'; then
   addr=$(nmcli -g ipv4.addresses con show 'Travel LAN')
   span=$(nmcli -e no -g ipv4.shared-dhcp-range con show 'Travel LAN')
 fi
 nmcli con add type bridge ifname br-travel con-name 'Travel Bridge' bridge.stp no connection.autoconnect-ports 0 connection.autoconnect yes connection.autoconnect-retries 0 ipv4.method shared ipv4.addresses "$addr" ipv4.shared-dhcp-range "$span" ipv4.never-default yes ipv4.routing-rules 'priority 10453 iif br-travel table 4253' ipv6.method disabled
fi
if [ "$(nmcli -g GENERAL.CONNECTION dev show br-travel 2>/dev/null || true)" != "Travel Bridge" ]; then
 nmcli -w 0 con up 'Travel Bridge'
fi
python3 -B gateway/access.py setup
