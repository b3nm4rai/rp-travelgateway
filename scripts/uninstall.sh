#!/bin/bash
set -euo pipefail
cd /opt/travel-gateway
if [ -e /sys/class/net/eth0/master ] || [ -f /run/travel-pending ]; then
 echo "Return eth0 to a trusted management profile before uninstalling." >&2
 exit 1
fi
if [ "${1:-}" != --confirm ]; then echo "Use --confirm on a trusted wired network. Wi-Fi will turn off."; exit 1; fi
bash backup.sh
nmcli radio wifi off
systemctl disable --now travel-watch.service travel-ethernet.service travel-gateway.service travel-control.service travel-vpn.service
rm -f /etc/NetworkManager/dispatcher.d/90-travel-gateway /etc/NetworkManager/dnsmasq-shared.d/90-travel.conf
nmcli con delete 'Travel AP' 'Travel Ethernet' 'Travel Bridge' || true
if [ "$(nmcli -g GENERAL.CONNECTION dev show eth0)" != 'Travel DHCP' ]; then nmcli con delete 'Travel DHCP' || true; fi
nmcli con delete 'Travel LAN' || true
python3 - <<'PY'
from radio import Radio,run
for uid in Radio().saved():
    run('nmcli','con','del','uuid',uid)
PY
rm -f /etc/systemd/system/NetworkManager.service.d/travel-guard.conf /etc/NetworkManager/dispatcher.d/90-travel-gateway
systemctl daemon-reload
systemctl disable --now travel-guard.service
nft delete table inet travel_guard || true
nft delete table bridge travel_ports || true
ip route del default table 4253 || true
rm -f /etc/systemd/system/travel-{guard,control,gateway,ethernet,vpn,watch}.service
systemctl daemon-reload
cd /
rm -rf /opt/travel-gateway /etc/travel-gateway
userdel travel-web
echo 'Removed the gateway. Backups and SSH/sudo settings remain.'
