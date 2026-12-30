"""Local monitoring. Byte totals are forwarded IPv4 payloads including IP headers."""
import hashlib
import ipaddress
import json
import re
import shutil
import ssl
import threading
import time
from pathlib import Path
from radio import run,Problem

ROOT=Path('/etc/travel-gateway')
METER=ROOT/'network'/'usage.json'
BOOT=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
LOCK=threading.Lock()
WAKE=threading.Event()
usage={}
last_save=last_sample=0
last_health=0
health_cache={}

def fingerprint():
    raw=ssl.PEM_cert_to_DER_cert((ROOT/'tls.crt').read_text())
    return hashlib.sha256(raw).digest().hex(':').upper()

def health():
    global last_health, health_cache
    if health_cache and time.monotonic()-last_health<15:
        return health_cache
    flags=run('vcgencmd','get_throttled',limit=2,soft=True).partition('=')[2]
    bits=int(flags,16) if re.fullmatch(r'0x[0-9a-fA-F]+',flags) else None
    temp=Path('/sys/class/thermal/thermal_zone0/temp')
    health_cache=dict(voltage=('Unknown' if bits is None else 'Low voltage now' if bits&1 else
                       'Recovered' if bits&65536 else 'Normal'),throttled=bool(bits and bits&4),
                       temperature=round(int(temp.read_text())/1000,1) if temp.exists() else None,
                       space=shutil.disk_usage('/').free,clock=time.strftime('%Y-%m-%d %H:%M %Z'),
                       cert=fingerprint())
    last_health=time.monotonic()
    return health_cache

def meter(reset=False,budget=None,stop=None):
    global usage,last_save,last_sample
    if budget is not None and (type(budget)!=int or not 0<=budget<=10000000):
        raise Problem('Choose a limit from 0 to 10,000,000 MB. Zero turns off warnings.')
    if stop is not None and type(stop)!=bool: raise Problem('Choose a valid limit mode.')
    with LOCK:
        now=time.monotonic()
        if not usage:
            try: usage=json.loads(METER.read_text())
            except (OSError,ValueError): usage={}
        if now-last_sample>3 or not usage or reset or budget is not None:
            raw=run('nft','-j','list','counters','table','inet','travel_guard',soft=True)
            if not raw:
                return dict(available=False)
            counters={c['name']:c['bytes'] for row in json.loads(raw)['nftables'] if (c:=row.get('counter'))}
            if not {'travel_tx','travel_rx'}<=counters.keys():
                return dict(available=False)
            first=not usage
            for key in ('tx','rx'):
                total=counters['travel_'+key]
                prev=usage.get('last_'+key,0)
                step=total-prev if total>=prev and BOOT==usage.get('boot') else total
                usage[key]=0 if reset else usage.get(key,0)+step
                usage['last_'+key]=total
            if first or reset: usage['since']=int(time.time())
            usage['stop']=stop if stop is not None else usage.get('stop',False)
            usage.update(boot=BOOT,available=True,budget=budget if budget is not None else usage.get('budget',0))
            limited=bool(usage['stop'] and usage['budget'] and usage['rx']+usage['tx']>=usage['budget']*1000000)
            changed=usage.get('limited',False)!=limited
            usage['limited']=limited
            last_sample=now
            if first or reset or changed or budget is not None or now-last_save>=300:
                tmp=METER.with_suffix('.tmp')
                tmp.write_text(json.dumps(usage))
                tmp.chmod(0o600)
                tmp.replace(METER)
                last_save=now
            if budget is not None: WAKE.set()
            if changed:
                import clients
                clients.sync()
        return {k:usage.get(k,False) for k in ('available','budget','tx','rx','since','stop','limited')}

def collect():
    while True:
        try: meter()
        except Exception as e: print('Meter update failed',type(e).__name__,flush=True)
        WAKE.wait(5 if usage.get('stop') and usage.get('budget') else 60)
        WAKE.clear()

def connectivity(name):
    # Resolve through the uplink's DHCP DNS even if the Pi itself has wired internet.
    host='connectivitycheck.gstatic.com'
    dns=run('nmcli','-g','IP4.DNS','dev','show',name,soft=True).splitlines()
    address=''
    for resolver in dns[:2]:
        try:
            server=str(ipaddress.IPv4Address(resolver))
        except ValueError:
            continue
        reply=run('busybox','nslookup',host,server,limit=4,soft=True)
        for line in reply.split('Name:',1)[-1].splitlines() if 'Name:' in reply else []:
            if line.startswith('Address:'):
                try:
                    address=str(ipaddress.IPv4Address(line.partition(':')[2].strip()))
                    break
                except ValueError:
                    pass
        if address:
            break
    def request(proto):
        if not address: return '000'
        port='443' if proto=='https' else '80'
        return run('curl','-q','-4','--interface','if!'+name,'--max-time','5','--noproxy','*',
                   '--resolve',host+':'+port+':'+address,'--silent','-o','/dev/null','-w','%{http_code}',
                   proto+'://'+host+'/generate_204',soft=True) or '000'
    plain=request('http')
    https=request('https')
    portal=plain.startswith('3') or plain in ('200','511')
    state='Internet available' if https=='204' else ('Connected, captive portal suspected' if portal else
             'Connected, internet unavailable')
    return dict(state=state,plain=plain,secure=https,dns=bool(address),checked=int(time.time()))
