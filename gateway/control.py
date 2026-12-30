"""Root side of the local, allowlisted gateway protocol."""
import json
import os
import grp
import socketserver
import time
import threading
import platform
import password
import re
from pathlib import Path
import lan
import access
import insights
import webpolicy
import tunnel
import routes,clients,features,uplink,factor
from radio import Radio, run, Problem

LOCK=threading.Lock()
result=''
finished=0
probe={}
probing=False

def check(name, key):
    global probing, probe
    try:
        probe=dict(insights.connectivity(name),key=key,when=time.monotonic())
    except Exception:
        probe=dict(state='Connected, internet unavailable',key=key,when=time.monotonic())
    finally:
        probing=False

def leases(live):
    path=Path('/var/lib/NetworkManager/dnsmasq-br-travel.leases')
    return [l.split()[:4] for l in path.read_text(errors='replace').splitlines()
            if len(l.split())>=4] if path.exists() and live else []

def connected(ap,radio,rows):
    seen=set()
    if ap['online']:
        iface=radio.devices[ap['mac']]['name']
        seen.update(re.findall(r'^station ([a-f0-9:]{17}) ',run('iw','dev',iface,'station','dump',soft=True).lower(),re.M))
    for row in run('ip','neigh','show','dev',access.BR,soft=True).splitlines():
        fields=row.lower().split()
        if 'lladdr' in fields and fields[-1] in ('reachable','delay','probe'):
            seen.add(fields[fields.index('lladdr')+1])
    by_mac={row[1].lower():row for row in rows}
    return [by_mac.get(mac,['0',mac,'Associated','*']) for mac in sorted(seen)]

def status():
    global probing
    radio=Radio()
    adapters=list(radio.devices.values())
    ap=access.describe(radio)
    devs=[v for v in adapters if not v['ap'] and not (ap['enabled'] and v['mac']==ap['mac'])]
    routing=routes.view(radio)
    current=routing['current']
    stations=[v for v in devs if 40<=v['state']<=100]
    connections={v['mac']:radio.connection(v['name']) for v in stations}
    active=next((v for v in stations if v['name']==current.get('name')),stations[0] if stations else None)
    info={}
    checks={}
    state='Wireless disconnected'
    if active:
        name=active['name']
        connection=connections[active['mac']]
        info['uid']=connection['uid']
        state='Connecting'
        link=run('wpa_cli','-s','/run/travel-control','-i',name,'status',soft=True)
        for line in link.splitlines():
            k,sep,v=line.partition('=')
            if sep and k in ('ssid','bssid','freq','key_mgmt','ip_address','wpa_state'):
                info[k]=v
        sig=re.search(r'signal:\s+(-?\d+)',run('iw','dev',name,'link',soft=True))
        info['signal']=sig.group(1)+' dBm' if sig else ''
        if info.get('wpa_state')=='COMPLETED':
            state='Connected, awaiting IP address'
            info['gateway']=connection['gateway']
    if current:
        name=current['name']
        key=(name,current['gateway'],current['ip'],info.get('bssid') if current['role']=='wifi' else '')
        same=key==probe.get('key')
        if not probing and (not same or time.monotonic()-probe.get('when',0)>30):
            probing=True
            threading.Thread(target=check,args=(name,key),daemon=True).start()
        if same:
            checks={k:probe.get(k) for k in ('plain','secure','dns','checked')}
        state=probe.get('state','Checking internet access') if same else 'Checking internet access'
    elif not routing['policy']['order']:
        state='Local network only'
    elif 'wifi' not in routing['policy']['order']:
        state='Waiting for uplink'
    cfg=None
    for _,profile in radio.profiles():
        if profile['connection']['id']==access.PROFILE:
            ip=profile['ipv4']
            if ip.get('address-data') and ip.get('shared-dhcp-range'):
                addr=ip['address-data'][0]
                first,last=ip['shared-dhcp-range'].split(',')
                cfg=dict(cidr=str(addr['address'])+'/'+str(addr['prefix']),start=first.strip(),end=last.strip())
            break
    cfg=cfg or lan.network()
    live=radio.connection(access.BR)['profile']==access.PROFILE
    home=lan.management_address()
    fw=webpolicy.info(home)
    if not lan.GATE.exists():
        lan.publish()
    change=json.loads(lan.PENDING.read_text()) if lan.PENDING.exists() else {}
    pending=change.get('until',0)
    eth=access.ethernet()
    path=Path('/run/travel-ethernet.json')
    wire=json.loads(path.read_text()) if path.exists() else {}
    eth.update(state=wire.get('state','Starting'),applied=wire.get('mode',''),
        address=radio.connection('eth0')['address'])
    rows=leases(live)
    deadlines=routes.readfile(routes.EXPIRY,{})
    saved=[dict(row,connected=connections.get(row['mac'],{}).get('uid')==uid,expires=deadlines.get(uid)) for uid,row in radio.saved().items()]
    message=result if LOCK.locked() or time.monotonic()-finished<90 else ''
    if not pending and not LOCK.locked() and message.startswith(('Access rules are temporary','Verify your')):
        message='Previous settings restored.'
    return dict(routing=routing,managed=clients.info(),firewall=fw,tunnel=tunnel.info(),health=insights.health(),usage=insights.meter(),
                checks=checks,checking=probing,devices=devs,adapters=adapters,ap=ap,ethernet=eth,pendingKind=change.get('kind','lan'),
                active=active,link=info,state=state,saved=saved,
                lan=cfg,live=live,leases=rows,clients=connected(ap,radio,rows),conflict=lan.conflicts(cfg['cidr']),
                pending=max(0,int(pending-time.time())),busy=LOCK.locked(),message=message,
                uptime=int(float(Path('/proc/uptime').read_text().split()[0])),
                os=platform.freedesktop_os_release()['PRETTY_NAME'],kernel=platform.release(),minutes=password.timeout(password.ROOT),version='4.3.0')

def diagnostics():
    chunks=[]
    for title,cmd in [
        ('Interface addresses',['ip','-br','address']),('Bridge ports',['bridge','link']),
        ('Travel uplink',['ip','route','show','table','4253']),('IPv4 routes',['ip','route']),
        ('Travel DNS',['busybox','nslookup','example.org',lan.network()['cidr'].split('/')[0]]),
        ('VPN routes',['ip','route','show','table','4255']),
        ('Policy routing',['ip','rule']),('Power status',['vcgencmd','get_throttled']),
        ('NetworkManager',['nmcli','general','status']),('Devices',['nmcli','device']),
        ('Inbound firewall and NAT',['nft','list','ruleset'])]:
        chunks.append(title+'\n'+(run(*cmd,soft=True) or 'No result'))
    logs=run('journalctl','-u','NetworkManager','--no-pager','-o','short-iso','-n','240',soft=True)
    # Return only state transitions, never arbitrary journal messages.
    lines=[]
    for line in logs.splitlines():
        m=re.search(r'device \(wl[\w.-]+\): state change: [a-z-]+ -> [a-z-]+ \(reason .[a-z-]+.',line)
        if m:
            lines.append(line[:25]+' '+m.group(0))
    chunks.append('Wireless transitions\n'+'\n'.join(lines[-20:]))
    s=status()
    chunks.append('VPN state  '+s['tunnel']['state'])
    if s['routing']['current']:
        checks=insights.connectivity(s['routing']['current']['name'])
        chunks.append('Selected uplink probe\n'+str(checks))
    return '\n\n'.join(chunks)

def change(op,d):
    global result,probe,finished
    try:
        if op=='connect':
            days=d.get('days',0)
            if type(days)!=int or days not in (0,1,3,7,14,30):
                raise Problem('Choose a valid auto-join duration.')
            uid=Radio().connect(d)
            if d.get('uid') is None or days:
                routes.expire(uid,days if d.get('auto',True) else 0)
            probe={}
            result='Wi-Fi connected. Checking internet access.'
        elif op in ('preference','disconnect'):
            Radio().preference(d)
            routes.expire(d['uid'])
            result='Automatic reconnection updated.' if op=='preference' else 'Uplink disconnected. The saved profile is available in Uplink.'
        elif op=='firewall':
            lan.locked(lan.begin_web,d.get('policy'))
            result='Access rules are temporary. Confirm after testing access.'
        elif op=='route':
            lan.locked(lan.begin_route,d.get('policy'))
            probe={}
            result='Verify your uplink and confirm the change.'
        elif op=='client':
            clients.change(d,lan.network())
            result='Client settings saved.'
        elif op=='admin_password':
            features.set_password(d)
            result='Administrator password changed. Sign in again.'
        elif op=='vpn_select':
            tunnel.select(d.get('slot'))
            result='WireGuard profile selected.'
        elif op=='repair':
            uplink.update()
            lan.publish()
            clients.sync(True)
            result='Refreshed route, access controls and client policies.'
        elif op=='vpn_import':
            tunnel.import_profile(d)
            result='WireGuard profile saved. Connect when ready.'
        elif op=='vpn_switch':
            if d.get('enabled') is False and routes.settings()['autoVpn']:
                routes.store(routes.FILE,dict(routes.settings(),autoVpn=False))
            tunnel.set_enabled(d.get('enabled'))
            result='VPN protection enabled. Waiting for the peer.' if d['enabled'] else 'VPN off. Unrestricted clients use the selected uplink directly.'
        elif op=='vpn_forget':
            if tunnel.enabled():
                raise Problem('Turn the VPN off before removing this profile.')
            if routes.settings()['autoVpn']: routes.store(routes.FILE,dict(routes.settings(),autoVpn=False))
            tunnel.profile().unlink(missing_ok=True)
            remaining=tunnel.info()['profiles']
            if remaining: tunnel.select(remaining[0]['slot'])
            result='VPN profile removed from the Pi. Previous backups are unchanged.'
        elif op=='meter':
            if type(d.get('budget'))!=int or type(d.get('reset'))!=bool:
                raise Problem('Choose a data limit in MB.')
            insights.meter(reset=d['reset'],budget=d['budget'],stop=d.get('stop'))
            clients.sync()
            result='Trip counter reset.' if d['reset'] else 'Data settings saved.'
        elif op=='forget':
            uid=d.get('uid')
            if uid not in Radio().saved():
                raise Problem('Profile not found.')
            run('nmcli','con','delete','uuid',uid)
            routes.expire(uid)
            result='Saved profile removed.'
        elif op=='ethernet':
            access.set_ethernet(d)
            result='Ethernet settings saved for the next cable connection or boot.'
        elif op=='ap':
            time.sleep(2)
            lan.locked(lan.begin_ap,d)
            result='Verify your access point and confirm the change.'
        elif op=='apply':
            time.sleep(2)
            lan.locked(lan.begin,d)
            result='Verify your new address, then confirm the change.'
        elif op=='confirm':
            lan.locked(lan.confirm)
            result='Network settings saved.'
        elif op=='revert':
            run('systemctl','start','travel-revert.service',limit=60)
            result='Previous settings restored.'
        else:
            time.sleep(2)
            if op=='restart':
                run('systemctl','restart','NetworkManager.service',limit=45)
                lan.publish()
            elif op in ('reboot','poweroff'):
                run('systemctl',op)
            result='System action requested.'
    except Problem as e:
        result=str(e)
    except Exception as e:
        result='Operation failed. Check adapter and NetworkManager status.'
        print('Operation failed',op,type(e).__name__,flush=True)
    finally:
        finished=time.monotonic()
        LOCK.release()

def handle(d):
    global result,probe
    if type(d)!=dict:
        raise Problem('Expected a request object.')
    op=d.get('op')
    if op=='status':
        return status()
    if op=='scan':
        return Radio().scan(d.get('mac'))
    if op=='diagnostics':
        return diagnostics()
    if op=='check':
        if not probing:
            probe={}
        return 'Checking uplink…'
    if op in ('factor_login','factor_start','factor_finish','factor_remove'):
        return factor.handle(d)
    if op=='timeout':
        minutes=d.get('minutes')
        if d.get('confirm') is not True or type(minutes)!=int or minutes not in password.TIMEOUTS:
            raise Problem('Choose a valid sign-out interval.')
        if not LOCK.acquire(False): raise Problem('Another action is running.')
        try: password.write('timeout',str(minutes))
        finally: LOCK.release()
        return 'Sign-out time saved.'
    if op=='suggest': return features.suggest()
    if op=='speed' and d.get('confirm') is True: return features.performance()
    if op not in ('vpn_select','client','route','repair','admin_password','meter','preference','disconnect','firewall','vpn_import','vpn_switch','vpn_forget','ap','ethernet','connect','forget','apply','confirm','revert','restart','reboot','poweroff'):
        raise Problem('Unknown action.')
    if d.get('confirm') is not True:
        raise Problem('Confirmation required.')
    if op in ('restart','reboot','poweroff','apply') and not lan.current():
        raise Problem('System and LAN controls require active Travel LAN.')
    if lan.PENDING.exists() and op not in ('confirm','revert'):
        raise Problem('Confirm or revert the LAN first.')
    if op=='route':
        policy=routes.validate(d.get('policy'))
        routes.validate_hardware(policy)
        if 'wired' in policy['order'] and not routes.wired() and d.get('_local')!=lan.network()['cidr'].split('/')[0]:
            raise Problem('Connect to your travel Wi-Fi first. Enabling Ethernet WAN closes wired administration.')
    if op=='apply':
        lan.validate(d)
        import ipaddress
        if any(c['ip'] and (ipaddress.ip_address(c['ip']) not in ipaddress.ip_interface(d['cidr']).network or
             c['ip']==d['cidr'].split('/')[0]) for c in clients.entries().values()):
            raise Problem('Remove conflicting client reservations before changing the subnet.')
    if op=='firewall':
        webpolicy.validate(d.get('policy'))
    if not LOCK.acquire(False):
        raise Problem('Another action is running.')
    result='Connecting…' if op=='connect' else 'Applying change…'
    threading.Thread(target=change,args=(op,d),daemon=True).start()
    return result

class Request(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(4)
        try:
            response={'data':handle(json.loads(self.rfile.readline(16385)))}
        except Problem as e:
            response={'error':str(e)}
        except Exception as e:
            print('Request failed',type(e).__name__,flush=True)
            response={'error':'Unable to read network state. Retry in a moment.'}
        self.wfile.write(json.dumps(response).encode()+b'\n')

if __name__=='__main__':
    path='/run/travel-control/control.sock'
    Path(path).unlink(missing_ok=True)
    routes.initialize()
    lan.publish()
    clients.sync(True)
    threading.Thread(target=insights.collect,daemon=True).start()
    with socketserver.ThreadingUnixStreamServer(path,Request) as server:
        os.chown(path,0,grp.getgrnam('travel-web').gr_gid)
        os.chmod(path,0o660)
        server.serve_forever()
