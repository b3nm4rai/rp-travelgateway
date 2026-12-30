"""Per-device limits cover forwarded IPv4 only. Never change local management."""
import ipaddress
import re
import subprocess
import os
import signal
import json
import fcntl
import time
from pathlib import Path
import routes
from radio import Problem,run,text

FILE=routes.DIR/'clients.json'
HOSTS=Path('/run/travel-reservations')
STAMP=Path('/run/travel-client-rules')
LEASES=Path('/var/lib/NetworkManager/dnsmasq-br-travel.leases')
PID=Path('/run/nm-dnsmasq-br-travel.pid')
MAC=re.compile('[0-9a-f]{2}(:[0-9a-f]{2}){5}')

def entries():
    return routes.readfile(FILE,{})

def leased():
    items={}
    if LEASES.exists():
        for line in LEASES.read_text(errors='replace').lower().splitlines():
            fields=line.split()
            if len(fields)<3 or not MAC.fullmatch(fields[1]) or not fields[0].isdigit(): continue
            if int(fields[0]) and int(fields[0])<time.time(): continue
            try: items[fields[1]]=str(ipaddress.IPv4Address(fields[2]))
            except ValueError: pass
    return items

def change(d,lan):
    mac=text(d.get('mac'),17).lower()
    if not MAC.fullmatch(mac) or int(mac[:2],16)&1 or mac=='00:00:00:00:00:00':
        raise Problem('Choose a valid client hardware address.')
    items=entries()
    if d.get('remove') is True:
        items.pop(mac,None)
    else:
        entry=dict(label=text(d.get('label',''),48).strip(),mode=d.get('mode'),rate=d.get('rate'),ip=d.get('ip',''))
        if entry['mode'] not in ('normal','pause','vpn','direct') or type(entry['rate'])!=int or not 0<=entry['rate']<=100000:
            raise Problem('Choose a valid client policy and a rate up to 100000 KB/s.')
        ip=entry['ip']
        if type(ip)!=str: raise Problem('Invalid address.')
        if ip:
            addr=ipaddress.IPv4Interface(lan['cidr'])
            try: host=ipaddress.IPv4Address(ip)
            except ValueError: raise Problem('Enter an IPv4 address.')
            if host not in addr.network or host in (addr.ip,addr.network.network_address,addr.network.broadcast_address):
                raise Problem('Reserve a usable address on this travel LAN.')
            if any(k!=mac and v['ip']==ip for k,v in items.items()) or any(k!=mac and v==ip for k,v in leased().items()):
                raise Problem('That address belongs to another device.')
        items[mac]=entry
        if len(items)>64: raise Problem('Keep up to 64 managed devices.')
    old=entries()
    routes.store(FILE,items)
    try: sync(True)
    except Exception:
        routes.store(FILE,old)
        sync(True)
        raise

def rules():
    conf=entries()
    ips=leased()
    lines=['flush chain inet travel_guard clients','flush chain inet travel_guard client_dns','flush chain inet travel_guard client_marks']
    if routes.readfile(routes.DIR/'usage.json',{}).get('limited'):
        lines+=['add rule inet travel_guard clients iifname "br-travel" drop',
                'add rule inet travel_guard clients oifname "br-travel" drop']
    for mac in (sorted(conf)+sorted(set(ips)-set(conf)))[:256]:
        row=conf.get(mac,{})
        ip=ips.get(mac) or row.get('ip')
        if not MAC.fullmatch(mac): continue
        dns='add rule inet travel_guard client_dns ether saddr '+mac
        if row.get('mode')=='direct':
            lines.append('add rule inet travel_guard client_marks iifname "br-travel" ether saddr '+mac+' meta mark set 4256')
        if row.get('mode')=='pause': lines.append(dns+' drop')
        if row.get('mode')=='vpn': lines.append(dns+' jump vpn_dns')
        for direction in ('up','down'):
            if direction=='up':
                match='iifname "br-travel" ether saddr '+mac
            elif ip:
                match='oifname "br-travel" ip daddr '+str(ipaddress.IPv4Address(ip))
            else: continue
            prefix='add rule inet travel_guard clients '+match+' '
            if row.get('mode')=='pause': lines.append(prefix+'drop')
            if row.get('mode')=='vpn':
                lines.append(prefix+('oifname' if direction=='up' else 'iifname')+' != "tg-vpn" drop')
            if row.get('rate'):
                lines.append(prefix+'limit rate over '+str(int(row['rate']))+' kbytes/second burst 128 kbytes drop')
            lines.append(prefix+'counter comment "'+direction+' '+mac+'"')
    return '\n'.join(lines)+'\n'

def sync(force=False):
    with open('/run/travel-clients.lock','w') as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        script=rules()
        if force or not STAMP.exists() or STAMP.read_text()!=script:
            subprocess.run(['nft','-f','-'],input=script,text=True,check=True,timeout=4)
            STAMP.write_text(script)
        data=''.join(mac+','+v['ip']+'\n' for mac,v in entries().items() if v['ip'])
        if not HOSTS.exists() or HOSTS.read_text()!=data:
            tmp=HOSTS.with_suffix('.tmp')
            tmp.write_text(data)
            tmp.chmod(0o644)
            tmp.replace(HOSTS)
            try:
                pid=int(PID.read_text())
                if pid>1 and Path('/proc/'+str(pid)+'/comm').read_text().strip()=='dnsmasq':
                    os.kill(pid,signal.SIGHUP)
            except (OSError,ValueError): pass

def info():
    totals={}
    raw=run('nft','-j','list','chain','inet','travel_guard','clients',soft=True)
    for row in json.loads(raw or '{}').get('nftables',[]):
        rule=row.get('rule',{})
        pair=rule.get('comment','').split()
        if len(pair)!=2: continue
        for expr in rule.get('expr',[]):
            if 'counter' in expr:
                totals.setdefault(pair[1],{})[pair[0]]=expr['counter']['bytes']
    return dict(items=entries(),totals=totals,ready=Path('/run/travel-dhcp-ready').exists())
