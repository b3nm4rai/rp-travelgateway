"""NetworkManager owns all credentials and lifecycle. No PSKs on argv."""
import dbus
import json
import re
import subprocess
import uuid
from pathlib import Path

NM = 'org.freedesktop.NetworkManager'
ROOT = '/org/freedesktop/NetworkManager'
WIFI = '802-11-wireless'
SEC = WIFI + '-security'
MODES = {'Open': None, 'OWE': 'owe', 'WPA2': 'wpa-psk', 'WPA3': 'sae',
         'WPA2/WPA3': 'wpa-psk', 'OWE transition': 'owe'}

class Problem(Exception):
    pass

def run(*a, limit=8, soft=False):
    try:
        p = subprocess.run(a, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           timeout=limit, text=True, errors='replace', stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        if soft:
            return ''
        raise Problem('Network operation timed out. Check signal and DHCP.')
    if p.returncode and not soft:
        raise Problem('Network operation failed. Check Diagnostics for device state.')
    return p.stdout.strip()

def security(ap):
    flags = int(ap['RsnFlags'])
    if flags & 0x1000:
        return 'OWE transition'
    if flags & 0x800:
        return 'OWE'
    if flags & 0x400:
        return 'WPA2/WPA3' if flags & 0x100 else 'WPA3'
    if flags & 0x100:
        return 'WPA2'
    if flags or ap['WpaFlags'] or ap['Flags'] & 1:
        return 'Unsupported'
    return 'Open'

def text(v, maximum):
    if type(v) is not str or len(v.encode()) > maximum or any(ord(c) < 32 or ord(c)==127 for c in v):
        raise Problem('Invalid text or length.')
    return v

def settings(d, mac):
    ssid = text(d.get('ssid'), 32)
    mode = d.get('mode')
    hidden = d.get('hidden', False)
    if not ssid or mode not in MODES or type(hidden) is not bool:
        raise Problem('Choose a security mode and enter an SSID (1–32 bytes).')
    psk = text(d.get('password',''), 64)
    ident = str(uuid.uuid4())
    cfg = {'connection': {'id': 'Travel-'+ident, 'uuid': ident, 'type': WIFI,
                          'autoconnect': dbus.Boolean(False), 'autoconnect-retries': dbus.Int32(0)},
           WIFI: {'ssid': dbus.ByteArray(ssid.encode()), 'mode':'infrastructure',
                  'mac-address': dbus.ByteArray(bytes.fromhex(mac.replace(':',''))),
                  'hidden': dbus.Boolean(hidden), 'powersave':dbus.UInt32(2)},
           'ipv4': {'method':'auto', 'may-fail':dbus.Boolean(False), 'route-metric':dbus.Int64(600)},
           'ipv6': {'method':'disabled'}}
    privacy=d.get('privacy','permanent')
    if privacy not in ('permanent','stable-ssid','random'):
        raise Problem('Choose a Wi-Fi address setting.')
    cfg[WIFI]['assigned-mac-address']=privacy
    key = MODES[mode]
    if key:
        cfg[SEC] = {'key-mgmt':key, 'pmf':dbus.Int32(3 if key in ('owe','sae') else 2),
                    'proto': dbus.Array(['rsn'],signature='s')}
    if key in ('sae','wpa-psk'):
        low = 1 if key=='sae' else 8
        if not (low <= len(psk.encode()) <= 63 or (key=='wpa-psk' and re.fullmatch('[a-fA-F0-9]{64}',psk))):
            raise Problem('Check password length for this security mode.')
        cfg[SEC]['psk'] = psk
    elif psk:
        raise Problem('This network does not take a password.')
    return cfg

class Radio:
    def __init__(self):
        self.bus = dbus.SystemBus(private=True)
        self.manager = self.iface(ROOT,'')
        self.store = self.iface(ROOT+'/Settings','.Settings')
        self.devices = {}
        self.links = {}
        self._profiles = None
        for path in self.manager.GetDevices():
            dev = self.props(path,'.Device')
            self.links[str(dev['Interface'])]=dev
            if dev['DeviceType'] != 2:
                continue
            wifi = self.props(path,'.Device.Wireless')
            name = str(dev['Interface'])
            mac = str(wifi['PermHwAddress']).upper()
            hwpath=(Path('/sys/class/net')/name/'device').resolve()
            bus='USB' if any(re.fullmatch('usb[0-9]+',part) for part in hwpath.parts) else 'Built-in'
            self.devices[mac] = dict(name=name, mac=mac, driver=str(dev['Driver']),bus=bus,
                                     ap=int(wifi['Mode'])==3,ap_capable=bool(int(wifi['WirelessCapabilities']) & 0x40),
                                     state=int(dev['State']), path=str(path),
                                     hardware=Path(str(dev['Udi'])).parent.parent.name)
    def iface(self, path, suffix):
        return dbus.Interface(self.bus.get_object(NM,path), NM+suffix)
    def props(self, path, suffix):
        return dbus.Interface(self.bus.get_object(NM,path), dbus.PROPERTIES_IFACE).GetAll(NM+suffix)
    def connection(self,name):
        dev=self.links.get(name,{})
        info={'uid':'','gateway':'','profile':'','address':''}
        try:
            if dev.get('ActiveConnection','/')!='/':
                active=self.props(dev['ActiveConnection'],'.Connection.Active')
                info.update(uid=str(active['Uuid']),profile=str(active['Id']))
            if dev.get('Ip4Config','/')!='/':
                ip=self.props(dev['Ip4Config'],'.IP4Config')
                info.update(gateway=str(ip.get('Gateway','')),
                    address=', '.join(str(a['address'])+'/'+str(a['prefix']) for a in ip.get('AddressData',[])))
        except dbus.DBusException:
            pass  # The device changed state between reads. Refresh on the next poll.
        return info
    def profiles(self):
        if self._profiles is None:
            rows=[]
            for p in self.store.ListConnections():
                obj=self.iface(p,'.Settings.Connection')
                rows.append((obj,obj.GetSettings()))
            self._profiles=rows
        return self._profiles
    def device(self, mac):
        if mac not in self.devices:
            raise Problem('Adapter unavailable. Check USB and refresh.')
        from access import describe
        ap=describe(self)
        if self.devices[mac]['ap'] or (ap['enabled'] and ap['mac']==mac):
            raise Problem('This adapter is reserved for the access point. Change it in LAN settings.')
        return self.devices[mac]
    def scan(self, mac):
        dev = self.device(mac)
        run('nmcli','-w','12','-t','-f','SSID','dev','wifi','list','ifname',dev['name'],'--rescan','yes',limit=16)
        rows = []
        for p in self.props(dev['path'],'.Device.Wireless')['AccessPoints']:
            try:
                ap = self.props(p,'.AccessPoint')
                ssid = bytes(ap['Ssid']).decode()
            except (UnicodeError,dbus.DBusException):
                continue
            if str(ap['HwAddress']).upper() in self.devices:
                continue
            rows.append(dict(ssid=ssid, bssid=str(ap['HwAddress']), mode=security(ap),
                             strength=int(ap['Strength']), freq=int(ap['Frequency'])))
        return sorted(rows, key=lambda a:-a['strength'])
    def saved(self):
        rows = {}
        for _,c in self.profiles():
            meta = c['connection']
            uid = str(meta['uuid'])
            if meta['id'] != 'Travel-'+uid or WIFI not in c:
                continue
            mac = bytes(c[WIFI]['mac-address']).hex(':').upper()
            rows[uid] = dict(uid=uid, mac=mac, ssid=bytes(c[WIFI]['ssid']).decode(errors='replace'),
                             auto=bool(meta.get('autoconnect',True)),
                             privacy=str(c[WIFI].get('assigned-mac-address','default')),
                             security=str(c.get(SEC,{}).get('key-mgmt','Open')))
        return rows
    def connect(self, d):
        saved = self.saved()
        uid = d.get('uid')
        new = uid is None
        if not new and uid not in saved:
            raise Problem('Select a saved profile.')
        mac = d.get('mac') if new else saved[uid]['mac']
        auto=d.get('auto',True)
        if type(auto)!=bool:
            raise Problem('Choose whether to reconnect automatically.')
        dev = self.device(mac)
        obj = None
        if new:
            cfg = settings(d,mac)
            uid = cfg['connection']['uuid']
            try:
                path = self.store.AddConnectionUnsaved(dbus.Dictionary(cfg,signature='sa{sv}'))
                obj = self.iface(path,'.Settings.Connection')
            except dbus.DBusException:
                raise Problem('NetworkManager rejected these Wi-Fi settings.')
        import routes
        order=routes.settings()['order']
        dual=sum(bool(routes.WIFI.fullmatch(k)) for k in order)>1
        previous = [u for u,v in saved.items() if v['auto'] and (not dual or v['mac']==mac)]
        try:
            for u in previous:
                if u != uid:
                    run('nmcli','con','mod','--temporary','uuid',u,'connection.autoconnect','no')
            for other in self.devices.values():
                if not dual and other['mac'] != mac and not other['ap'] and 40 <= other['state'] <= 100:
                    run('nmcli','device','disconnect',other['name'],limit=15)
            try:
                run('nmcli','-w','60','con','up','uuid',uid,'ifname',dev['name'],limit=65)
            except Problem:
                raise Problem('Association or DHCP failed. Check the password, security mode, signal and adapter support.')
            for u in previous:
                if u != uid:
                    run('nmcli','con','mod','uuid',u,'connection.autoconnect','no')
            run('nmcli','con','mod','uuid',uid,'connection.autoconnect','yes' if auto else 'no')
            if obj:
                obj.Save()
        except Exception:
            if obj:
                try:
                    obj.Delete()
                except dbus.DBusException:
                    pass
            for u in previous:
                run('nmcli','con','mod','uuid',u,'connection.autoconnect','yes',soft=True)
                run('nmcli','-w','0','con','up','uuid',u,soft=True)
            raise
        return uid

    def preference(self,d):
        uid=d.get('uid')
        saved=self.saved()
        if uid not in saved:
            raise Problem('Select a saved network.')
        dev=self.device(saved[uid]['mac'])
        active=run('nmcli','-g','GENERAL.CON-UUID','device','show',dev['name'])
        if d['op']=='disconnect':
            if active!=uid:
                raise Problem('Uplink changed. Refresh first.')
            run('nmcli','con','mod','uuid',uid,'connection.autoconnect','no')
            run('nmcli','con','down','uuid',uid,limit=15)
        else:
            if type(d.get('auto'))!=bool:
                raise Problem('Invalid reconnect preference.')
            if d['auto']:
                if uid!=active:
                    raise Problem('Connect to this profile before enabling auto-join.')
                import routes
                dual=sum(bool(routes.WIFI.fullmatch(k)) for k in routes.settings()['order'])>1
                for u,v in saved.items():
                    if u!=uid and v['auto'] and (not dual or v['mac']==dev['mac']):
                        run('nmcli','con','mod','uuid',u,'connection.autoconnect','no')
            run('nmcli','con','mod','uuid',uid,'connection.autoconnect','yes' if d['auto'] else 'no')
