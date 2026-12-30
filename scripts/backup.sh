#!/bin/bash
set -euo pipefail
test "$(id -u)" = 0
umask 077
dir=/var/backups/travel-gateway
install -d -m700 "$dir"
archive=$dir/full-$(date +%Y%m%d-%H%M%S).tar.gz
tar -C / -czf "$archive" etc/travel-gateway opt/travel-gateway etc/NetworkManager/system-connections \
 etc/NetworkManager/dispatcher.d/90-travel-gateway etc/systemd/system/travel-{gateway,control,guard,ethernet,vpn,watch}.service \
 etc/NetworkManager/dnsmasq-shared.d/90-travel.conf \
 etc/systemd/system/NetworkManager.service.d/travel-guard.conf
tar -tzf "$archive" >/dev/null
echo "$archive"
