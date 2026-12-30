"""Generate only HTTPS rules. Input strings never become nft syntax."""
import json
import routes
import re
from ipaddress import IPv4Interface, IPv4Network, collapse_addresses
from pathlib import Path
from radio import Problem,run

CONFIG=Path('/etc/travel-gateway/network/web.json')
TRIAL=Path('/run/travel-pending')
DEFAULT={'wifi':True,'cable':True,'ethernet':'local','sources':[],'sshLan':True,'sshHome':True}

def validate(obj):
    if type(obj)==dict:
        obj=dict({'sshLan':True,'sshHome':True},**obj)
    if (type(obj)!=dict or any(type(obj[k])!=bool for k in ('sshLan','sshHome')) or set(obj)!=set(DEFAULT) or type(obj['wifi'])!=bool or
        type(obj['cable'])!=bool or obj['ethernet'] not in ('local','trusted','off') or
        type(obj['sources'])!=list or len(obj['sources'])>8):
        raise Problem('Choose valid network access settings and up to eight client addresses.')
    if not (obj['wifi'] or obj['cable'] or obj['ethernet']!='off'):
        raise Problem('Keep at least one network enabled. The local tunnel is always available.')
    nets=[]
    for val in obj['sources']:
        try:
            if type(val)!=str or len(val)>32:
                raise ValueError
            net=IPv4Network(val.strip(),strict=True)
            if not net.prefixlen or net.is_multicast or net.is_loopback:
                raise ValueError
            nets.append(net)
        except ValueError:
            raise Problem('Use IPv4 addresses or network prefixes, for example 192.168.253.100 or 10.20.30.0/24.')
    return dict(obj,sources=[str(x) for x in collapse_addresses(nets)])

def read():
    try:
        pending=json.loads(TRIAL.read_text())
        if pending.get('kind')=='firewall':
            return validate(pending['candidate'])
    except FileNotFoundError:
        pass
    return validate(json.loads(CONFIG.read_text())) if CONFIG.exists() else DEFAULT.copy()

def save(cfg):
    tmp=CONFIG.with_suffix('.tmp')
    tmp.write_text(json.dumps(validate(cfg)))
    tmp.chmod(0o600)
    tmp.replace(CONFIG)

def networks():
    entries=[]
    for dev in json.loads(run('ip','-j','-4','addr','show','scope','global')):
        name=dev['ifname']
        if (name!='br-travel' and 'LOWER_UP' not in dev['flags']) or dev.get('master'):
            continue
        if routes.kind(name)=='phone' or (name=='eth0' and routes.wired()):
            continue
        if name!='br-travel':
            if not re.fullmatch(r'(?:eth|en|usb)[A-Za-z0-9_.-]{1,12}',name):
                continue
            root=Path('/sys/class/net')/name
            if (root/'phy80211').exists() or (root/'wireless').exists() or not (root/'device').exists():
                continue
        for ip in dev['addr_info']:
            if ip['family']=='inet' and ip['prefixlen']>0:
                entries.append((name,IPv4Interface((ip['local'],ip['prefixlen']))))
    return entries

def compile_rules(policy,entries,home):
    cfg=validate(policy)
    rules=['flush chain inet travel_guard web_access','flush chain bridge travel_ports web_ports']
    rules.append('flush chain inet travel_guard ssh_access')
    if not cfg['sshLan']:
        rules.append('add rule inet travel_guard ssh_access iifname "br-travel" counter drop')
    if not cfg['sshHome']:
        rules.append('add rule inet travel_guard ssh_access iifname "eth0" counter drop')
    if not cfg['wifi']:
        rules.append('add rule bridge travel_ports web_ports iifname != "eth0" meta mark set meta mark | 0x40000000')
    if not cfg['cable']:
        rules.append('add rule bridge travel_ports web_ports iifname "eth0" meta mark set meta mark | 0x40000000')
    rules.append('add rule inet travel_guard web_access iifname "br-travel" meta mark & 0x40000000 != 0 counter drop')
    allowed=[]
    for name,addr in entries:
        if name=='br-travel':
            if not (cfg['wifi'] or cfg['cable']):
                continue
        elif cfg['ethernet']=='off' or (cfg['ethernet']=='trusted' and str(addr)!=home):
            continue
        if not re.fullmatch(r'(?:br-travel|(?:en|eth|usb)[A-Za-z0-9_.-]{1,12})',name):
            continue
        ranges=[addr.network]
        if cfg['sources']:
            ranges=[min(net,addr.network,key=lambda n:n.num_addresses) for net in
                    map(IPv4Network,cfg['sources']) if net.overlaps(addr.network)]
        for net in ranges:
            rules.append(f'add rule inet travel_guard web_access iifname "{name}" ip saddr {net} ip daddr {addr.ip} counter accept')
            allowed.append(str(addr.ip)+'@'+str(net))
    return '\n'.join(rules)+'\n',allowed

def info(home):
    cfg=read()
    entries=networks()
    return dict(policy=cfg,addresses=[dict(iface=n,cidr=str(a)) for n,a in entries],trusted=home)
