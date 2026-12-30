"""Fixed diagnostic actions. Endpoints and commands are never taken from requests."""
import time
import subprocess
import ipaddress
import threading
import re
from pathlib import Path
import routes
from radio import Problem,run,text
from werkzeug.security import generate_password_hash,check_password_hash
import password
import lan

next_password=0
last_speed=0
speed_lock=threading.Lock()

def set_password(d):
    global next_password
    now=time.monotonic()
    if now<next_password: raise Problem('Wait five seconds before trying another password.')
    next_password=now+5
    old=text(d.get('old'),512)
    new=text(d.get('password'),512)
    if not 12<=len(new)<=128 or new.isspace() or new==old:
        raise Problem('Choose a different password with 12–128 characters.')
    path=Path('/etc/travel-gateway/auth/password')
    if not path.exists(): path=path.parent.parent/'password'
    if not check_password_hash(path.read_text().strip(),old):
        raise Problem('The current administrator password is incorrect.')
    password.write('password',generate_password_hash(new,method='scrypt:32768:8:1'))

def suggest():
    current=ipaddress.IPv4Interface(lan.network()['cidr']).network
    for i in [253,252,239,197,173,149,123,111,85,58,43,21]:
        for stem in ('192.168.', '172.29.', '10.183.'):
            prefix=stem+str(i)+'.'
            option=dict(cidr=prefix+'1/24',start=prefix+'100',end=prefix+'200')
            if current.overlaps(ipaddress.IPv4Interface(option['cidr']).network): continue
            try: lan.validate(option)
            except Problem: continue
            return option
    raise Problem('No free subnet found. Inspect routes in Diagnostics.')

def performance():
    global last_speed
    if not speed_lock.acquire(False): raise Problem('A test is running.')
    try:
        if last_speed and time.monotonic()-last_speed<60: raise Problem('Allow one minute between speed tests.')
        route=routes.selected()
        if not route: raise Problem('Choose an active uplink first.')
        last_speed=time.monotonic()
        dev=route['name']
        result={'Interface':dev}
        ping=run('ping','-4','-n','-c','5','-i','0.3','-w','3','-I',dev,'1.1.1.1',soft=True)
        lost=re.search(r'([\d.]+%) packet loss',ping)
        rtt=re.search(r' = [\d.]+/([\d.]+)/',ping)
        result['ICMP loss']=lost.group(1) if lost else 'Unavailable'
        result['Average latency']=rtt.group(1)+' ms' if rtt else 'No reply'
        for key,direction,url,size in [('Download','download','__down?bytes=2000000',2000000),('Upload','upload','__up',500000)]:
            args=['curl','-q','--interface','if!'+dev,'-4','--noproxy','*','--max-time','9',
                  '--max-filesize','2100000','-s','-o','/dev/null','-w','%{http_code} %{size_'+direction+'} %{speed_'+direction+'}']
            if direction=='upload': args+=['--data-binary','@-']
            args.append('https://speed.cloudflare.com/'+url)
            proc=subprocess.run(args,input=bytes(size) if direction=='upload' else b'',capture_output=True,timeout=12)
            data=proc.stdout.split()
            result[key]='Unavailable'
            if proc.returncode==0 and len(data)==3 and data[0]==b'200' and int(data[1])==size:
                result[key]=f'{float(data[2])*8/1000000:.2f} Mbps'
        return result
    finally:
        speed_lock.release()
