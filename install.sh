#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
target=/opt/travel-gateway
cfg=/etc/travel-gateway
if [ ! -f /etc/systemd/system/travel-guard.service ] || ! command -v gunicorn >/dev/null; then
 bash prepare.sh
fi
id travel-web >/dev/null 2>&1 || useradd --system --user-group --home-dir /nonexistent --shell /usr/sbin/nologin travel-web
install -d -m750 -o root -g travel-web "$cfg"
install -d -m700 "$cfg/network"
install -d -m750 -o root -g travel-web "$cfg/auth"
if ! command -v qrencode >/dev/null || ! command -v gpg >/dev/null || ! python3 -c 'import pyotp'; then
 apt-get install -y --no-install-recommends qrencode python3-pyotp gnupg
fi
install -d -m755 "$target" "$target/web" "$target/docs"
command -v wg >/dev/null || apt-get install -y --no-install-recommends wireguard-tools
install -m644 gateway/{app,control,password,factor,features,insights}.py \
 gateway/{access,radio,lan,ethernet,uplink,routes,watch,clients,tunnel,webpolicy}.py \
 deploy/network/travel.nft "$target/"
install -m644 gateway/web/{index.html,ui.css,ui.js,extras.js} "$target/web/"
install -m755 scripts/{backup,private-backup,uninstall}.sh "$target/"
install -m644 LICENSE README.md SECURITY.md CONTRIBUTING.md TESTS.md "$target/"
install -m644 docs/guide.md "$target/docs/"
install -m644 deploy/systemd/travel-{control,gateway,guard,ethernet,vpn,watch}.service /etc/systemd/system/
install -d /etc/NetworkManager/dnsmasq-shared.d
install -m644 deploy/network/travel-dns.conf /etc/NetworkManager/dnsmasq-shared.d/90-travel.conf
touch /run/travel-dns.servers /run/travel-reservations
install -m755 deploy/network/90-travel-gateway /etc/NetworkManager/dispatcher.d/
if [ ! -f "$cfg/tls.key" ]; then
 umask 077
 openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 1825 -subj '/CN=Travel Gateway' -addext 'subjectAltName=IP:192.168.253.1,IP:127.0.0.1' -keyout "$cfg/tls.key" -out "$cfg/tls.crt"
 chown root:travel-web "$cfg"/tls.*
 chmod 640 "$cfg"/tls.*
fi
openssl x509 -in "$cfg/tls.crt" -noout -fingerprint -sha256
if [ ! -s "$cfg/password" ] && [ ! -s "$cfg/auth/password" ]; then
 python3 "$target/password.py"
fi
systemctl daemon-reload
systemctl enable travel-control travel-gateway travel-ethernet travel-vpn travel-watch
nft -c -f "$target/travel.nft"
python3 -B "$target/lan.py" firewall
python3 -B "$target/uplink.py"
bash deploy/bridge.sh
systemctl restart travel-control travel-gateway
systemctl start travel-ethernet
systemctl start travel-vpn
systemctl restart travel-watch
sleep 3
systemctl is-active travel-guard travel-control travel-gateway travel-ethernet
curl --cacert "$cfg/tls.crt" -fsS https://127.0.0.1:8443/ -o /dev/null
echo 'Console ready.'
