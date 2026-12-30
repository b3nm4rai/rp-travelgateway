"""Travel routing preferences. Only allow known physical WAN roles."""
from pathlib import Path
import ipaddress
import json
import re
import os
import time
import subprocess
from radio import Problem,run,Radio
import threading

DIR=Path('/etc/travel-gateway/network')
FILE=DIR/'routing.json'
INVENTORY=DIR/'radios.json'
SCAN_LOCK=threading.Lock()
WIFI=re.compile(r'wifi:(?:[0-9A-F]{2}:){5}[0-9A-F]{2}')
TRIAL=Path('/run/travel-pending')
LIVE=Path('/run/travel-route.json')
HEALTH=Path('/run/travel-health.json')
EVENTS=DIR/'events.json'
EXPIRY=DIR/'autojoin.json'

def expire(uid,days=0):
    deadlines=readfile(EXPIRY,{})
    if days:
        deadlines[uid]=int(time.time())+days*86400
    elif uid in deadlines:
        del deadlines[uid]
    else: return
    store(EXPIRY,deadlines)
DEFAULT=dict(order=['wifi'],dns=[],watch=True,failover=True,autoVpn=False)
LABEL={'wifi':'Wi-Fi','wired':'Ethernet WAN','phone':'USB tether'}
PHONE={'rndis_host','ipheth','cdc_ncm','cdc_ether','cdc_mbim','huawei_cdc_ncm'}

def readfile(path,default):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return default

def store(path,value):
    t=path.with_name(path.name+'.'+str(os.getpid())+'.tmp')
    t.write_text(json.dumps(value))
    t.chmod(0o600)
    t.replace(path)

def discover(radio):
    # Remember labels even when a configured USB radio is absent at boot.
    with SCAN_LOCK:
        known=readfile(INVENTORY,{})
        merged=dict(known)
        for mac,v in radio.devices.items():
            if not WIFI.fullmatch('wifi:'+mac): continue
            merged[mac]={k:v[k] for k in ('driver','bus')}
        if merged!=known: store(INVENTORY,merged)
        return merged

def initialize():
    import access
    r=Radio()
    discover(r)
    if FILE.exists() or TRIAL.exists(): return
    ap=access.describe(r)
    eligible=[m for m,v in r.devices.items() if not v['ap'] and not (ap['enabled'] and ap['mac']==m)]
    preferred=next((x['mac'] for x in r.saved().values() if x['auto']),None)
    mac=preferred or (eligible[0] if len(eligible)==1 else None)
    if mac and WIFI.fullmatch('wifi:'+mac):
        store(FILE,dict(DEFAULT,order=['wifi:'+mac]))

def validate_hardware(policy):
    import access
    radio=Radio()
    known=discover(radio)
    ap=access.describe(radio)
    for k in policy['order']:
        if not WIFI.fullmatch(k): continue
        mac=k[5:]
        if mac not in known and k not in settings()['order']:
            raise Problem('Choose an adapter detected on this Pi.')
        if radio.devices.get(mac,{}).get('ap') or (ap['enabled'] and ap['mac']==mac):
            raise Problem('That radio is serving private Wi-Fi. Free it on the Wi-Fi page first.')

def validate(d):
    if (type(d)!=dict or set(d)!=set(DEFAULT) or type(d['order'])!=list or
        len(d['order'])>4 or not all(type(k)==str and (k in LABEL or WIFI.fullmatch(k)) for k in d['order']) or
        ('wifi' in d['order'] and any(WIFI.fullmatch(k) for k in d['order'])) or
        len(set(d['order']))!=len(d['order']) or type(d['dns'])!=list or len(d['dns'])>3 or
        any(type(d[k])!=bool for k in ('watch','failover','autoVpn'))):
        raise Problem('Choose each uplink once and up to three DNS servers.')
    for s in d['dns']:
        try:
            if type(s)!=str: raise ValueError()
            ip=ipaddress.IPv4Address(s)
            if ip.is_loopback or ip.is_unspecified or ip.is_multicast or ip.is_link_local or ip.is_reserved:
                raise ValueError()
        except ValueError:
            raise Problem('Use IPv4 DNS server addresses.')
    return d

def settings():
    t=readfile(TRIAL,{})
    return validate(t['candidate'] if t.get('kind')=='route' else readfile(FILE,DEFAULT))

def wired():
    return 'wired' in settings()['order']

def kind(name):
    if not re.fullmatch('[a-zA-Z0-9_.-]{1,15}',name):
        return ''
    if name=='eth0': return 'wired'
    dev=Path('/sys/class/net')/name
    if (dev/'phy80211').exists() or (dev/'wireless').exists(): return 'wifi'
    if (dev/'device/driver').resolve().name in PHONE: return 'phone'
    return ''

def available(conf=None,radio=None):
    conf=conf or settings()
    pinned=any(WIFI.fullmatch(k) for k in conf['order'])
    found={}
    by_name=None
    routes=json.loads(run('ip','-4','-j','route','show','default'))
    for r in sorted(routes,key=lambda item:item.get('metric',0)):
        dev=r.get('dev','')
        role=key=kind(dev)
        if role=='wifi' and pinned:
            if by_name is None:
                by_name={v['name']:m for m,v in (radio or Radio()).devices.items() if not v['ap']}
            if dev not in by_name: continue
            key='wifi:'+by_name[dev]
        if key and key not in found and r.get('gateway') and 'linkdown' not in r.get('flags',[]):
            found[key]=dict(role=role,key=key,name=dev,gateway=str(ipaddress.IPv4Address(r['gateway'])),ip=r.get('prefsrc',''))
    return found

def choose(conf,found,health,now):
    choices=[found[k] for k in conf['order'] if k in found]
    if not choices: return {}
    if conf['failover']:
        for row in choices:
            item=health.get(row.get('key',row['role']),{})
            if (item.get('route')!=row or now-item.get('at',0)>150 or not item.get('down')):
                return row
    return choices[0]

def selected():
    return readfile(LIVE,{})

def view(radio):
    conf=settings()
    return dict(policy=conf,current=selected(),available=available(conf,radio),known=discover(radio),
                health=readfile(HEALTH,{}),events=readfile(EVENTS,[]))

def protect(name):
    rules='flush set inet travel_guard exits\n'
    if name:
        if not re.fullmatch('[a-zA-Z0-9_.-]{1,15}',name):
            raise Problem('Invalid interface.')
        rules+='add element inet travel_guard exits { "'+name+'" }\n'
    subprocess.run(['nft','-f','-'],input=rules,text=True,check=True,timeout=4)
