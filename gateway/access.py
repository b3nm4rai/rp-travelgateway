"""Access point profile is stored only by NetworkManager."""
from radio import Radio, WIFI, SEC, Problem, run, text
import dbus
import getpass
import uuid
import sys
import json
import time
from pathlib import Path

AP='Travel AP'
BR='br-travel'
PROFILE='Travel Bridge'
PORT='Travel Ethernet'
DHCP='Travel DHCP'
CONFIG=Path('/etc/travel-gateway/network/ethernet.json')
DEFAULT={'mode':'auto','timeout':15}

def ethernet():
    return json.loads(CONFIG.read_text()) if CONFIG.exists() else DEFAULT.copy()

def set_ethernet(d):
    mode=d.get('mode')
    seconds=d.get('timeout')
    if mode not in ('auto','dhcp','lan') or type(seconds)!=int or not 8<=seconds<=90:
        raise Problem('Choose an Ethernet mode and a timeout of 8 to 90 seconds.')
    tmp=CONFIG.with_suffix('.tmp')
    tmp.write_text(json.dumps(dict(mode=mode,timeout=seconds)))
    tmp.chmod(0o600)
    tmp.replace(CONFIG)

def profile(r):
    for obj,c in r.profiles():
        if c['connection']['id']==AP and c.get(WIFI,{}).get('mode')=='ap':
            return obj,c
    return None,None

def describe(r):
    obj,c=profile(r)
    if not c:
        return dict(enabled=False,mac='',ssid='',channel=1,online=False)
    m=bytes(c[WIFI]['mac-address']).hex(':').upper()
    return dict(enabled=bool(c['connection'].get('autoconnect',True)),mac=m,
                ssid=bytes(c[WIFI]['ssid']).decode(),channel=int(c[WIFI]['channel']),isolate=c[WIFI].get('ap-isolation',-1)==1,
                online=bool(r.devices.get(m,{}).get('ap') and r.devices[m]['state']==100))

def config(d,r,uid,secret):
    ssid=text(d.get('ssid'),32)
    mac=d.get('mac')
    channel=d.get('channel')
    enabled=d.get('enabled')
    if type(d.get('isolate',False))!=bool or type(enabled)!=bool or type(channel)!=int or channel not in (1,6,11) or not ssid.strip():
        raise Problem('Enter an SSID and choose channel 1, 6 or 11.')
    if type(mac)!=str or mac not in r.devices:
        raise Problem('Choose an attached adapter.')
    if enabled and not r.devices[mac]['ap_capable']:
        raise Problem('This adapter cannot host a network.')
    if enabled and (any(s['auto'] and s['mac']==mac for s in r.saved().values()) or
                    (not r.devices[mac]['ap'] and 40<=r.devices[mac]['state']<=100)):
        raise Problem('Switch the uplink away from that adapter first.')
    if not 8<=len(text(secret,63).encode())<=63:
        raise Problem('Enter a WPA2 passphrase of 8 to 63 bytes.')
    return dbus.Dictionary({
        'connection':{'id':AP,'uuid':uid,'type':WIFI,'autoconnect':dbus.Boolean(enabled),
                      'autoconnect-priority':dbus.Int32(900),'autoconnect-retries':dbus.Int32(0),
                      'controller':BR,'port-type':'bridge'},
        'bridge-port':dbus.Dictionary({},signature='sv'),
        WIFI:{'mode':'ap','ap-isolation':dbus.Int32(1 if d.get('isolate') else 0),'ssid':dbus.ByteArray(ssid.encode()),'band':'bg','channel':dbus.UInt32(channel),
              'mac-address':dbus.ByteArray(bytes.fromhex(mac.replace(':',''))),'powersave':dbus.UInt32(2)},
        SEC:{'key-mgmt':'wpa-psk','proto':dbus.Array(['rsn'],signature='s'),
             'pairwise':dbus.Array(['ccmp'],signature='s'),'group':dbus.Array(['ccmp'],signature='s'),
             'psk':secret}
        },signature='sa{sv}')

def activate(enabled,dev):
    if enabled:
        run('nmcli','-w','30','con','up',AP,'ifname',dev,limit=35)
    else:
        run('nmcli','con','down',AP,soft=True,limit=12)

def prepare(d):
    r=Radio()
    obj,old=profile(r)
    secret=d.get('password','')
    if old and secret=='':
        secret=str(obj.GetSecrets(SEC)[SEC]['psk'])
    uid=str(old['connection']['uuid']) if old else str(uuid.uuid4())
    cfg=config(d,r,uid,secret)
    return r,obj,cfg

def apply(d,prepared=None):
    r,obj,cfg=prepared or prepare(d)
    old=bool(obj)
    if old:
        obj.UpdateUnsaved(cfg)
    else:
        r.store.AddConnection(cfg)
    activate(d['enabled'],r.devices[d['mac']]['name'])

def setup():
    r=Radio()
    if not profile(r)[0]:
        mac=next(m for m,v in r.devices.items() if v['driver']=='brcmfmac')
        secret=getpass.getpass('Initial tg1 passphrase: ')
        apply(dict(enabled=True,mac=mac,ssid='tg1',channel=1,password=secret))
    print(describe(Radio()))

if __name__=='__main__' and sys.argv[1:]==['setup']:
    setup()
