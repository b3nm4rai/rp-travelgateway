#!/bin/bash
# Test the production decision code with a disposable virtual cable, not eth0.
set -euo pipefail
export LC_ALL=C
test ! -e /sys/class/net/tgcheck0
test ! -e /run/netns/tgpeer
test ! -e /run/travel-sim
install -d -m700 /run/travel-sim
hook=$(mktemp /tmp/travel-hook.XXXXXXXX)
source_dir=$(realpath "$(dirname "$0")/../gateway")
cd /run/travel-sim
cp "$source_dir"/{ethernet,access,radio,routes}.py .
ip netns add tgpeer
peer(){ ip netns exec tgpeer "$@"; }
cleanup(){
 set +e
 rm -f "$hook"
 if [ -f /run/travel-sim/dns.pid ]; then kill "$(cat /run/travel-sim/dns.pid)" 2>/dev/null; fi
 nmcli con del 'Test cable DHCP' 'Test cable LAN' 2>/dev/null
 ip link del tgcheck0 2>/dev/null
 ip netns del tgpeer
 nft delete table bridge travel_sim
 cd /
 rm -rf /run/travel-sim
}
trap cleanup EXIT
sed -i "s/travel_ports/travel_sim/g; s@/run/travel-ethernet.json@/run/travel-sim/status.json@g" ethernet.py
sed -n '/^table bridge travel_ports/,$p' /opt/travel-gateway/travel.nft | sed -e 's/eth0/tgcheck0/g' -e 's/travel_ports/travel_sim/g' | nft -f -
ip link add tgcheck0 type veth peer name client0 netns tgpeer
peer ip link set lo up
peer ip link set client0 up
peer ip address add 192.0.2.1/24 dev client0
ip link set tgcheck0 up
nmcli device set tgcheck0 managed yes
peer dnsmasq -C /dev/null --port=0 --interface=client0 --bind-interfaces --dhcp-range=192.0.2.30,192.0.2.50,255.255.255.0,5m --dhcp-option=3 --dhcp-option=6 --dhcp-leasefile=/run/travel-sim/leases --pid-file=/run/travel-sim/dns.pid
cat >decide.py <<'PY'
import ethernet as e
e.DEVICE='tgcheck0'
e.DHCP='Test cable DHCP'
e.PORT='Test cable LAN'
print('event',e.link())
e.decide(e.link(),{'mode':'auto','timeout':8})
print(e.address(),e.bridged(),e.link())
PY
python3 -u decide.py
ip -4 addr show tgcheck0 | grep '192.0.2.'
test ! -e /sys/class/net/tgcheck0/master
echo DHCP_CLIENT_PASS
kill "$(cat /run/travel-sim/dns.pid)"
sleep 1
peer ip link set client0 down
peer ip addr flush dev client0
sleep 0.6
peer ip link set client0 up
sleep 0.4
python3 -u decide.py
bridge link show dev tgcheck0 | grep 'master br-travel'
nft list table bridge travel_sim
cat >"$hook" <<'EOF'
#!/bin/sh
[ "$1" = bound ] || exit 0
echo "lease=$ip router=$router dns=$dns"
ip addr add "$ip/24" dev "$interface"
ip route add default via "$router"
EOF
chmod 700 "$hook"
peer busybox udhcpc -f -n -q -t 4 -i client0 -s "$hook"
peer ip -4 addr show dev client0 | grep '192.168.253.'
peer curl -4 -fsS --cacert /etc/travel-gateway/tls.crt -o /dev/null --max-time 6 -w 'Console %{http_code}\n' https://192.168.253.1:8443/
peer busybox nslookup connectivitycheck.gstatic.com 192.168.253.1
peer curl -4 -sS --max-time 8 -o /dev/null -w 'HTTP check %{http_code}\n' http://connectivitycheck.gstatic.com/generate_204
nft list chain inet travel_guard forward
echo TRAVEL_BRIDGE_PASS
peer ip link set client0 down
sleep 1
python3 -u decide.py
test ! -e /sys/class/net/tgcheck0/master
echo PORT_DETACH_PASS
