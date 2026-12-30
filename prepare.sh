#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export LC_ALL=C
test "$(id -u)" = 0
test -d /sys/class/net/eth0
backup=/var/backups/travel-gateway/$(date +%Y%m%d-%H%M%S)
install -d -m700 "$backup"
tar -C / -czf "$backup/network.tar.gz" etc/NetworkManager var/lib/NetworkManager etc/nftables.conf etc/sysctl.d etc/ssh/sshd_config.d
nmcli con show >"$backup/profiles"
nmcli radio wifi >"$backup/radio"
ip addr >"$backup/address"
ip route >"$backup/routes"
nft list ruleset | tee "$backup/firewall"
sshd -T | grep -E '^(passwordauthentication|pubkeyauthentication)'
echo "Backup $backup"
if [ ! -e /etc/travel-gateway/trusted-ethernet ]; then
 install -d -m750 /etc/travel-gateway
 python3 - <<'PY'
import ipaddress,subprocess,pathlib
raw=subprocess.check_output(['ip','-o','-4','addr','show','dev','eth0','scope','global'],text=True)
if raw:
    net=ipaddress.ip_interface(raw.split()[3]).network
    if net.is_private and net.prefixlen>=16:
        pathlib.Path('/etc/travel-gateway/trusted-ethernet').write_text(str(net)+'\n')
PY
fi
nft -c -f deploy/network/travel.nft
install -d /opt/travel-gateway /etc/systemd/system/NetworkManager.service.d
install -m644 deploy/network/travel.nft /opt/travel-gateway/
touch /run/travel-reservations
install -m644 deploy/systemd/travel-guard.service /etc/systemd/system/
printf '[Unit]\nRequires=travel-guard.service\nAfter=travel-guard.service\n' >/etc/systemd/system/NetworkManager.service.d/travel-guard.conf
systemctl daemon-reload
systemctl enable travel-guard
systemctl start travel-guard
python3 -B gateway/lan.py firewall
nft list table inet travel_guard
nmcli radio wifi on
sleep 5
nmcli dev status
nmcli -f IN-USE,SSID,FREQ,SIGNAL,SECURITY dev wifi list --rescan yes
export DEBIAN_FRONTEND=noninteractive
apt-get -o Acquire::Retries=1 update
apt-get install -y --no-install-recommends python3-flask gunicorn python3-dbus iw nftables dnsmasq-base curl openssl busybox wireguard-tools qrencode python3-pyotp gnupg
echo PREPARED
