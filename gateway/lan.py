"""Staged LAN changes. NetworkManager disk settings stay unchanged until confirmation."""
from ipaddress import IPv4Interface, IPv4Address, IPv4Network
from pathlib import Path
import json
import subprocess
import os
import sys
import time
import shutil
import fcntl
from radio import run, Problem

from access import BR, PROFILE
import access
import webpolicy
import routes, uplink
AP_FILE=Path('/etc/NetworkManager/system-connections/Travel AP.nmconnection')
AP_BACKUP=Path('/run/travel-ap-before')
PENDING = Path('/run/travel-pending')
GATE = Path('/run/travel-control/gateway')
TRUSTED = Path('/etc/travel-gateway/trusted-ethernet')
TIMER = 'travel-revert'

def network():
    s = run('nmcli','-e','no','-g','ipv4.addresses,ipv4.shared-dhcp-range','con','show',PROFILE)
    cidr, span = s.splitlines()
    start,end = span.split(',')
    return dict(cidr=cidr,start=start,end=end)

def current():
    return run('nmcli','-g','GENERAL.CONNECTION','dev','show',BR,soft=True)==PROFILE

def conflicts(cidr):
    net = IPv4Interface(cidr).network
    return [r['dst'] for r in json.loads(run('ip','-j','-4','route'))
            if r.get('dev') != BR and r.get('dst','default')!='default'
            and IPv4Network(r['dst'],strict=False).overlaps(net)]

def validate(d):
    try:
        if any(type(d.get(k))!=str for k in ('cidr','start','end')):
            raise ValueError
        addr = IPv4Interface(d['cidr'])
        a,b = IPv4Address(d['start']), IPv4Address(d['end'])
    except ValueError:
        raise Problem('Enter an IPv4 gateway/prefix and two IPv4 addresses.')
    net = addr.network
    if not any(net.subnet_of(IPv4Network(x)) for x in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')) or not 16<=net.prefixlen<=29:
        raise Problem('Choose a private subnet with prefix /16 through /29.')
    if not (net.network_address < addr.ip < net.broadcast_address and
            net.network_address < a <= b < net.broadcast_address and not a<=addr.ip<=b):
        raise Problem('Use host addresses in the subnet. Exclude the gateway from DHCP.')
    if conflicts(str(addr)):
        raise Problem('This network overlaps an upstream route.')
    return str(addr),str(a)+','+str(b)

def management_address():
    """Only allow a home DHCP address on the explicitly trusted wired subnet."""
    if routes.wired(): return ''
    try:
        trusted = IPv4Network(TRUSTED.read_text().strip())
        links = json.loads(run('ip','-j','-4','addr','show','dev','eth0','scope','global',soft=True))
        for link in links:
            if 'LOWER_UP' not in link.get('flags', []):
                continue
            for entry in link.get('addr_info', []):
                address = IPv4Interface((entry['local'], entry['prefixlen']))
                if address.network == trusted:
                    return str(address)
    except (OSError,ValueError,KeyError):
        pass
    return ''

def publish(reload=False):
    with open('/run/travel-publish.lock','w') as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        home=management_address()
        bridge=network()['cidr'] if current() else ''
        rules=Path('/opt/travel-gateway/travel.nft').read_text()+'\n' if reload else ''
        for name,value in [('admin4',home),('gateway4',bridge)]:
            sources='admin_sources4' if name=='admin4' else 'client4'
            for key in (name,sources):
                rules+='flush set inet travel_guard '+key+'\n'
            if value:
                address=IPv4Interface(value)
                for key,ip in [(name,address.ip),(sources,address.network)]:
                    rules+=f'add element inet travel_guard {key} {{ {ip} }}\n'
        web,allowed=webpolicy.compile_rules(webpolicy.read(),webpolicy.networks(),home)
        rules+=web
        if reload:
            import tunnel
            rules+=tunnel.firewall(tunnel.enabled())
            import clients
            rules+=clients.rules()
        subprocess.run(['nft','-f','-'],input=rules,text=True,check=True)
        if GATE.parent.exists():
            temp=GATE.with_suffix('.tmp')
            temp.write_text(' '.join(allowed))
            temp.chmod(0o644)
            temp.replace(GATE)

def timer(seconds=300):
    run('systemd-run','--collect','--unit='+TIMER,'--timer-property=AccuracySec=1s',f'--on-active={seconds}s','/usr/bin/python3',
        '/opt/travel-gateway/lan.py','revert')

def begin_web(config,seconds=120):
    if PENDING.exists():
        raise Problem('Finish the pending change first.')
    config=webpolicy.validate(config)
    timer(seconds)
    PENDING.write_text(json.dumps(dict(kind='firewall',candidate=config,until=time.time()+seconds)))
    try:
        publish()
    except Exception:
        revert()
        raise

def begin_route(config):
    if PENDING.exists():
        raise Problem('Finish the pending change first.')
    config=routes.validate(config)
    if 'wired' in config['order'] and not routes.wired():
        if (Path('/sys/class/net/eth0/master').exists() or
            run('ss','-Htn','state','established','sport = :22')):
            raise Problem('Detach bridged Ethernet and close SSH sessions before enabling Ethernet WAN.')
    if config['autoVpn']:
        import tunnel
        if not tunnel.profile().exists():
            raise Problem('Import a WireGuard profile first.')
    timer(120)
    routes.store(PENDING,dict(kind='route',candidate=config,until=time.time()+120))
    try:
        publish()
        uplink.update()
    except Exception:
        revert()
        raise

def begin_ap(d):
    if PENDING.exists():
        raise Problem('Confirm or revert the pending change first.')
    if not AP_FILE.exists():
        raise Problem('The managed AP profile is missing.')
    prepared=access.prepare(d)
    shutil.copy2(AP_FILE,AP_BACKUP)
    AP_BACKUP.chmod(0o600)
    timer()
    PENDING.write_text(json.dumps(dict(kind='ap',enabled=d.get('enabled'),until=time.time()+300)))
    try:
        access.apply(d,prepared)
    except Exception:
        run('systemctl','--no-block','start',TIMER+'.service',soft=True)
        raise

def begin(d):
    if PENDING.exists():
        raise Problem('Confirm or revert the pending change first.')
    addr, span = validate(d)
    if not current():
        raise Problem('The travel bridge is offline.')
    root=Path('/var/backups/travel-gateway')/time.strftime('%Y%m%d-%H%M%S-lan')
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    shutil.copytree('/etc/NetworkManager/system-connections',root/'profiles',dirs_exist_ok=True)
    if Path('/run/NetworkManager/system-connections').exists():
        shutil.copytree('/run/NetworkManager/system-connections',root/'runtime',dirs_exist_ok=True)
    before=network()
    PENDING.write_text(json.dumps(dict(before=before,addr=addr,span=span,until=time.time()+300)))
    try:
        timer()
        run('nmcli','con','mod','--temporary',PROFILE,'ipv4.addresses',addr,'ipv4.shared-dhcp-range',span)
        run('nmcli','-w','25','con','up',PROFILE,limit=30)
        publish()
    except Exception:
        revert()
        raise

def revert():
    if not PENDING.exists():
        return
    d=json.loads(PENDING.read_text())
    if d.get('kind')=='route':
        PENDING.unlink()
        uplink.update()
        publish()
        run('systemctl','stop',TIMER+'.timer',soft=True)
        return
    if d.get('kind')=='firewall':
        PENDING.unlink()
        publish()
        run('systemctl','stop',TIMER+'.timer',soft=True)
        return
    if d.get('kind')=='ap':
        shutil.copy2(AP_BACKUP,AP_FILE)
        run('nmcli','con','load',str(AP_FILE))
        if run('nmcli','-g','connection.autoconnect','con','show',access.AP)=='yes':
            run('nmcli','-w','0','con','up',access.AP,soft=True)
        else:
            run('nmcli','con','down',access.AP,soft=True)
        AP_BACKUP.unlink()
        PENDING.unlink()
        run('systemctl','stop',TIMER+'.timer',soft=True)
        return
    prev=d['before']
    run('nmcli','con','mod','--temporary',PROFILE,'ipv4.addresses',prev['cidr'],
        'ipv4.shared-dhcp-range',prev['start']+','+prev['end'])
    run('nmcli','-w','0','con','up',PROFILE,soft=True)
    PENDING.unlink()
    run('systemctl','stop',TIMER+'.timer',soft=True)
    time.sleep(3)
    publish()

def confirm():
    if not PENDING.exists():
        raise Problem('No active change.')
    d=json.loads(PENDING.read_text())
    if d.get('kind')=='route':
        if d['until']<=time.time():
            raise Problem('The trial has expired.')
        routes.store(routes.FILE,d['candidate'])
        PENDING.unlink()
        run('systemctl','stop',TIMER+'.timer',soft=True)
        return
    if d.get('kind')=='firewall':
        if d['until']<=time.time():
            raise Problem('The trial has expired.')
        webpolicy.save(d['candidate'])
        PENDING.unlink()
        run('systemctl','stop',TIMER+'.timer',soft=True)
        return
    if d.get('kind')=='ap':
        if access.describe(access.Radio())['online']!=d['enabled']:
            raise Problem('The AP state does not match your change yet.')
        obj,_=access.profile(access.Radio())
        obj.Save()
        PENDING.unlink()
        AP_BACKUP.unlink(missing_ok=True)
        run('systemctl','stop',TIMER+'.timer',soft=True)
        return
    if not (d['addr'] in run('ip','-4','addr','show',BR) and
            'masquerade' in run('nft','list','table','ip','nm-shared-br-travel') and
            Path('/run/nm-dnsmasq-br-travel.pid').exists() and not conflicts(d['addr'])):
        raise Problem('Check addressing, DHCP, NAT and subnet conflicts before confirming.')
    run('nmcli','con','mod',PROFILE,'connection.autoconnect','yes',
        'ipv4.addresses',d['addr'],'ipv4.shared-dhcp-range',d['span'])
    PENDING.unlink()
    run('systemctl','stop',TIMER+'.timer',soft=True)
    publish()

def locked(fn,*args):
    with open('/run/travel-lan.lock','w') as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        return fn(*args)

if __name__=='__main__':
    if sys.argv[1:]==['revert']:
        locked(revert)
    elif sys.argv[1:]==['confirm']:
        locked(confirm)
    elif sys.argv[1:]==['publish']:
        publish()
    elif sys.argv[1:]==['firewall']:
        publish(True)
    else:
        sys.exit('Use publish, firewall, revert or confirm.')
