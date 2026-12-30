#!/bin/bash
set -euo pipefail
export LC_ALL=C
iface=$(for d in /sys/class/net/*; do if [ "$(basename "$(readlink -f "$d/device/driver")")" = ath9k_htc ]; then basename "$d"; fi; done)
test -n "$iface"
mac=$(cat "/sys/class/net/$iface/address")
echo "$iface $mac"
nmcli -f SSID,BSSID,FREQ,SECURITY dev wifi list ifname "$iface" --rescan yes | grep -E '^Test +'
wpa_cli -i "$iface" scan_results | awk -F '\t' '$5=="Test"'
mode=$(wpa_cli -i "$iface" scan_results | awk -F '\t' '$5=="Test" {if ($4 ~ /OWE/ && $4 !~ /TRANS/) owe=1; else if ($4=="[ESS]") open=1} END{if(owe)print "owe";else if(open)print "open"}')
test -n "$mode" || { echo "No pure OWE or open Test beacon"; exit 1; }
args=()
if [ "$mode" = owe ]; then args=(wifi-sec.key-mgmt owe wifi-sec.pmf required); fi
id=$(cat /proc/sys/kernel/random/uuid)
nmcli con add type wifi ifname '*' con-name "Trial-$mode" connection.uuid "$id" ssid Test wifi.mac-address "$mac" connection.autoconnect no ipv4.route-metric 750 ipv4.may-fail no ipv6.method disabled "${args[@]}"
trap 'nmcli con delete uuid "$id"' EXIT
nmcli -w 55 con up uuid "$id" ifname "$iface" || { journalctl -u NetworkManager -n 25 --no-pager; exit 1; }
wpa_cli -i "$iface" status | grep -E '^(ssid|bssid|freq|key_mgmt|wpa_state|ip_address|pmf|pairwise_cipher)='
iw dev "$iface" link
ip route
gw=$(nmcli -g IP4.GATEWAY dev show "$iface")
ping -c 2 -W 2 -I "$iface" "$gw" || true
curl --interface "$iface" -4 -so /dev/null --max-time 8 -w "HTTP %{http_code}\n" http://connectivitycheck.gstatic.com/generate_204 || true
curl --interface "$iface" -4 -so /dev/null --max-time 8 -w "HTTPS %{http_code}\n" https://connectivitycheck.gstatic.com/generate_204 || true
echo "Trial complete"
