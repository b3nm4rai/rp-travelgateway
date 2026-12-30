"""Keep travel client traffic on the selected wireless route, including DNS."""
from pathlib import Path
from ipaddress import IPv4Address
import fcntl
import json
import os
import re
import signal
from radio import run
from access import BR
import routes,time

DNS=Path('/run/travel-dns.servers')

def update():
    with open('/run/travel-uplink.lock','w') as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        conf=routes.settings()
        route=routes.choose(conf,routes.available(conf),routes.readfile(routes.HEALTH,{}),time.time())
        lines=[]
        if route!=routes.selected():
            routes.protect('')
        if route:
            iface=route['name']
            run('ip','route','replace','default','via',str(IPv4Address(route['gateway'])),'dev',iface,'table','4253')
            for dns in conf['dns'] or run('nmcli','-g','IP4.DNS','dev','show',iface,soft=True).splitlines():
                if dns and dns!='--':
                    lines.append('server='+str(IPv4Address(dns))+'@'+iface+'\n')
        else:
            run('ip','route','del','default','table','4253',soft=True)
        routes.protect(route.get('name',''))
        if not routes.LIVE.exists() or route!=routes.selected():
            routes.store(routes.LIVE,route)
        import tunnel
        if tunnel.enabled():
            lines=[]
            if tunnel.LINK.exists():
                lines=['server='+str(IPv4Address(ip))+'@'+tunnel.DEV+'\n' for ip in tunnel.read()['dns']]
        content=''.join(lines)
        if not DNS.exists() or DNS.read_text()!=content:
            tmp=DNS.with_suffix('.tmp')
            tmp.write_text(content)
            tmp.chmod(0o644)
            tmp.replace(DNS)
            pidfile=Path('/run/nm-dnsmasq-'+BR+'.pid')
            try:
                pid=int(pidfile.read_text())
                if pid>1 and Path('/proc/'+str(pid)+'/comm').read_text().strip()=='dnsmasq':
                    os.kill(pid,signal.SIGHUP)
            except (OSError,ValueError):
                pass

if __name__=='__main__':
    update()
