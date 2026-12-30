"""One decision per physical carrier. Never run a DHCP client on the bridge."""
import json
import routes
import subprocess
import time
import sys
from pathlib import Path
from radio import run,Problem
from access import PORT,DHCP,BR,ethernet

DEVICE='eth0'
STATUS=Path('/run/travel-ethernet.json')
SET='wired'

def status(state,mode):
    tmp=STATUS.with_suffix('.tmp')
    tmp.write_text(json.dumps(dict(state=state,mode=mode)))
    tmp.replace(STATUS)
    print(DEVICE,state,flush=True)

def link():
    d=Path('/sys/class/net')/DEVICE
    try:
        return int((d/'carrier_changes').read_text()),(d/'carrier').read_text().strip()=='1'
    except (OSError,ValueError):
        return (-1,False)

def bridged():
    return (Path('/sys/class/net')/DEVICE/'master').resolve().name==BR

def gate(allow):
    rules='flush set bridge travel_ports '+SET+'\n'
    if allow:
        rules+='add element bridge travel_ports '+SET+' { "'+DEVICE+'" }\n'
    subprocess.run(['nft','-f','-'],input=rules,text=True,check=True,timeout=4)

def address():
    return run('ip','-4','-o','addr','show','dev',DEVICE,'scope','global',soft=True)

def profile(name,*args):
    if not run('nmcli','-g','connection.uuid','con','show',name,soft=True):
        run('nmcli','con','add','type','ethernet','ifname',DEVICE,'con-name',name,
            'connection.autoconnect','no',*args)

def dhcp():
    profile(DHCP,'ipv4.method','auto','ipv4.may-fail','no','ipv4.dhcp-timeout','100',
            'ipv6.method','disabled')
    run('nmcli','-w','0','con','up',DHCP,'ifname',DEVICE)

def probe():
    # A final independent check prevents switching because of a local NM error.
    # No lease script, routes or DNS changes are permitted here.
    p=subprocess.run(['busybox','udhcpc','-f','-n','-q','-t','3','-T','2','-i',DEVICE,
                      '-s','/bin/true'],timeout=15,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    if p.returncode==0:
        return True
    if p.returncode==1 and b'no lease' in p.stdout.lower():
        return False
    raise Problem('DHCP probe inconclusive')

def decision():
    cfg=ethernet()
    if routes.wired(): cfg['mode']='dhcp'
    return cfg

def decide(event,cfg,initial=False):
    mode=cfg['mode']
    gate(False)
    if bridged():
        run('nmcli','-w','10','con','down',PORT,limit=14,soft=True)
    if not event[1]:
        status('Cable unplugged',mode)
        return
    if link()!=event:
        return
    existing=address()
    if existing:
        if initial or ' dynamic ' not in existing:
            status('DHCP client' if ' dynamic ' in existing else 'Static address retained',mode)
            return
        # A quick replug can precede NetworkManager's carrier-loss timeout.
        # Clear the previous dynamic lease before testing this new cable.
        run('nmcli','-w','8','device','disconnect',DEVICE,limit=12)
        if link()!=event:
            return
    if mode!='lan':
        status('Waiting for DHCP',mode)
        dhcp()
        deadline=time.monotonic()+cfg['timeout']
        while link()==event and time.monotonic()<deadline:
            if address():
                status('DHCP client',mode)
                return
            time.sleep(0.7)
        if mode=='dhcp':
            status('DHCP only · retrying',mode)
            return
    if link()!=event or address():
        return
    status('Checking for a DHCP server',mode)
    if routes.wired() or probe() or address():
        if link()==event and not address():
            dhcp()
        status('DHCP server found',mode)
        return
    if link()!=event:
        return
    profile(PORT,'connection.controller',BR,'connection.port-type','bridge')
    if routes.wired() or address() or link()!=event:
        return
    run('nmcli','-w','15','con','up',PORT,'ifname',DEVICE,limit=20)
    if link()==event and bridged():
        gate(True)
        status('Bridged to travel LAN',mode)

def watch():
    last=None
    check=0
    initial=True
    while True:
        try:
            event=link()
            if event!=last:
                decide(event,decision(),initial=initial)
                initial=False
                last=event
                check=time.monotonic()+12
            elif event[1] and time.monotonic()>check:
                check=time.monotonic()+12
                if bridged():
                    if DEVICE not in run('nft','list','set','bridge','travel_ports',SET):
                        gate(True)
                elif not address():
                    if decision()['mode']=='dhcp':
                        if run('nmcli','-g','GENERAL.CONNECTION','dev','show',DEVICE,soft=True) in ('','--'):
                            dhcp()
                    else:
                        last=None
            time.sleep(0.4)
        except Exception as exc:
            print('Ethernet check failed',type(exc).__name__,flush=True)
            gate(False)
            status('Check failed · isolated, retrying','')
            last=None
            time.sleep(5)

if __name__=='__main__':
    if sys.argv[1:]==['close']:
        gate(False)
    else:
        watch()
