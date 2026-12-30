"""One outbound WireGuard profile. No wg-quick, imported routes, hooks or shell."""
import base64
import configparser
import io
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time
from radio import Problem,run,text

DIR=Path('/etc/travel-gateway/network')
PROFILE=DIR/'wireguard.json'
ON=DIR/'vpn-enabled'
DEV='tg-vpn'
LINK=Path('/sys/class/net')/DEV
STATUS=Path('/run/travel-vpn-status')
SERVICE='travel-vpn.service'

def enabled():
    return ON.exists()

def v4(item):
    ip=ipaddress.ip_address(item)
    if ip.version!=4 or ip.is_unspecified or ip.is_loopback or ip.is_multicast or ip.is_link_local:
        raise ValueError()
    return str(ip)

def key(value):
    raw=base64.b64decode(value,validate=True)
    if len(raw)!=32 or not any(raw):
        raise ValueError()
    return base64.b64encode(raw).decode('ascii')

def parse(raw,label,override=''):
    name=text(label,48).strip() or 'My VPN'
    if type(raw)!=str or len(raw)>10000 or type(override)!=str:
        raise Problem('Choose one WireGuard configuration file up to 10 KB.')
    c=configparser.ConfigParser(interpolation=None,delimiters=('=',),strict=True,
                                inline_comment_prefixes=('#',';'))
    try:
        c.read_string(raw.strip().lstrip('\ufeff'))
        if c.defaults() or set(c.sections())!={'Interface','Peer'}:
            raise ValueError()
        a,b=c['Interface'],c['Peer']
        if (set(a)-{'privatekey','address','dns','mtu','listenport'} or
            set(b)-{'publickey','presharedkey','allowedips','endpoint','persistentkeepalive'}):
            raise Problem('Remove scripts, extra peers, table settings and unsupported options from the file.')
        if '0.0.0.0/0' not in [x.strip() for x in b['allowedips'].split(',')]:
            raise Problem('Choose a full IPv4 tunnel with AllowedIPs = 0.0.0.0/0.')
        addresses=[ipaddress.ip_interface(x.strip()) for x in a['address'].split(',')]
        address=next(v4(x.ip) for x in addresses if x.version==4)
        resolver=override.strip() or a.get('dns','')
        dns=[v4(x.strip()) for x in resolver.split(',') if x.strip() and ':' not in x]
        if not dns or len(dns)>3:
            raise Problem('Provide one to three IPv4 DNS servers for the tunnel.')
        host,port=b['endpoint'].strip().rsplit(':',1)
        if re.fullmatch(r'[0-9.]+',host):
            host=v4(host)
        elif len(host)>253 or '.' not in host or not all(re.fullmatch(r'[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?',x) for x in host.split('.')):
            raise ValueError()
        port=int(port)
        mtu=int(a.get('mtu','1380'))
        keep=int(b.get('persistentkeepalive','25'))
        if not 1<=port<=65535 or not 1280<=mtu<=1440 or not 0<=keep<=65535:
            raise ValueError()
        return dict(label=name,host=host,port=port,address=address,dns=dns,mtu=mtu,
                    keep=keep,private=key(a['privatekey']),public=key(b['publickey']),
                    shared=key(b['presharedkey']) if 'presharedkey' in b else '')
    except (KeyError,ValueError,TypeError,StopIteration,configparser.Error):
        raise Problem('Check the WireGuard keys, IPv4 address, DNS, endpoint and MTU (1280–1440).') from None

SELECT=DIR/'vpn-slot'
def slot():
    return int(SELECT.read_text()) if SELECT.exists() else 1

def profile(i=None):
    if i is None: i=slot()
    if type(i)!=int or not 1<=i<=8: raise Problem('Choose a VPN profile.')
    return PROFILE if i==1 else DIR/('wireguard-'+str(i)+'.json')

def select(i):
    if enabled() or type(i)!=int or not profile(i).exists():
        raise Problem('Turn VPN off and choose a saved profile.')
    tmp=SELECT.with_suffix('.tmp')
    tmp.write_text(str(i))
    tmp.replace(SELECT)

def read():
    return json.loads(profile().read_text())

def import_profile(d):
    if enabled():
        raise Problem('Turn the VPN off before replacing its profile.')
    conf=parse(d.get('config'),d.get('label',''),d.get('dns',''))
    local={item['local'] for dev in json.loads(run('ip','-j','-4','addr'))
           for item in dev.get('addr_info',[]) if item['family']=='inet'}
    import lan
    if conf['address'] in local or ipaddress.ip_address(conf['address']) in ipaddress.ip_interface(lan.network()['cidr']).network:
        raise Problem('The tunnel address conflicts with a local address or the travel subnet.')
    i=next((x for x in range(1,9) if not profile(x).exists()),None)
    if i is None: raise Problem('Remove a VPN profile first. Eight profiles are stored.')
    tmp=profile(i).with_suffix('.tmp')
    tmp.write_text(json.dumps(conf))
    tmp.chmod(0o600)
    tmp.replace(profile(i))
    select(i)

def firewall(active):
    target='"'+DEV+'"' if active else '@exits'
    rules='flush chain inet travel_guard tunnel_policy\nflush chain inet travel_guard dns_policy\n'
    rules+='flush chain inet travel_guard vpn_dns\n'
    if not active: rules+='add rule inet travel_guard vpn_dns drop\n'
    rules+=f'add rule inet travel_guard tunnel_policy oifname {target} ip saddr @client4 counter name travel_tx accept\n'
    if active:
        rules+='add rule inet travel_guard dns_policy meta skuid nobody oifname != "tg-vpn" meta l4proto { tcp, udp } th dport 53 counter drop\n'
    return rules

def policy(active):
    subprocess.run(['nft','-f','-'],input=firewall(active),text=True,check=True,timeout=5)

def set_enabled(active):
    if type(active)!=bool or (active and not profile().exists()):
        raise Problem('Import a WireGuard profile first.')
    if active:
        policy(True)
        ON.touch(mode=0o600)
    else:
        ON.unlink(missing_ok=True)
    run('systemctl','restart',SERVICE,limit=20)

def info():
    profiles=[dict(slot=i,label=json.loads(profile(i).read_text())['label']) for i in range(1,9) if profile(i).exists()]
    out=dict(installed=profile().exists(),enabled=enabled(),state='Off',handshake=None,profiles=profiles,slot=slot())
    if profile().exists():
        p=read()
        out.update(label=p['label'],endpoint=p['host']+':'+str(p['port']),address=p['address'],dns=p['dns'])
    if out['enabled']:
        out['state']='Waiting for uplink'
        if STATUS.exists():
            out['state']=STATUS.read_text().strip()
        if LINK.exists():
            hs=run('wg','show',DEV,'latest-handshakes',soft=True).split()
            if len(hs)==2 and hs[1].isdigit() and int(hs[1]):
                age=max(0,int(time.time())-int(hs[1]))
                out.update(handshake=age,state='Connected' if age<180 else 'Handshake stale')
            counters=run('wg','show',DEV,'transfer',soft=True).split()
            if len(counters)==3:
                out.update(rx=int(counters[1]),tx=int(counters[2]))
    return out

def configure(p):
    host=v4(socket.getaddrinfo(p['host'],p['port'],socket.AF_INET,socket.SOCK_DGRAM)[0][4][0])
    private,public=p['private'],p['public']
    lines=['[Interface]','PrivateKey = '+private,'FwMark = 4254','[Peer]','PublicKey = '+public,
           'Endpoint = '+host+':'+str(p['port']),'AllowedIPs = 0.0.0.0/0',
           'PersistentKeepalive = '+str(p['keep'])]
    if p['shared']:
        lines.append('PresharedKey = '+p['shared'])
    run('ip','link','add',DEV,'type','wireguard')
    try:
        subprocess.run(['wg','setconf',DEV,'/dev/stdin'],input='\n'.join(lines)+'\n',
                       text=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=5,check=True)
        run('ip','addr','add',p['address']+'/32','dev',DEV)
        run('ip','link','set',DEV,'mtu',str(p['mtu']),'up')
        run('ip','route','replace','default','dev',DEV,'table','4255')
        run('ip','rule','add','priority','10449','iif','br-travel','fwmark','4256','lookup','4253')
        run('ip','rule','add','priority','10450','fwmark','4254','lookup','4253')
        run('ip','rule','add','priority','10451','iif','br-travel','lookup','4255')
        run('ip','rule','add','priority','10452','oif',DEV,'lookup','4255')
    except Exception:
        remove()
        raise

def remove():
    for args in [('10449','iif','br-travel','fwmark','4256','lookup','4253'),('10450','fwmark','4254','lookup','4253'),('10451','iif','br-travel','lookup','4255'),
                 ('10452','oif',DEV,'lookup','4255')]:
        run('ip','rule','del','priority',*args,soft=True)
    if LINK.exists():
        run('ip','link','del',DEV,soft=True)

def tick():
    import uplink
    if not enabled():
        return
    if not LINK.exists():
        STATUS.write_text('Waiting for uplink')
        if not run('ip','route','show','table','4253',soft=True):
            return
        remove()
        configure(read())
        uplink.update()
        STATUS.write_text('Awaiting handshake')

def main():
    import uplink
    if sys.argv[1:]==['stop']:
        remove()
        return
    policy(enabled())
    uplink.update()
    if not enabled():
        STATUS.unlink(missing_ok=True)
        return
    while enabled():
        try:
            tick()
        except Exception as exc:
            STATUS.write_text('Connection failed · retrying')
            print('WireGuard setup failed',type(exc).__name__,flush=True)
        time.sleep(15)

if __name__=='__main__':
    main()
