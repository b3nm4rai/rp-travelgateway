"""Exercise route identity with simulated Wi-Fi hardware and a private registry."""
from pathlib import Path
from types import ModuleType, SimpleNamespace
import json,sys,tempfile,time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'gateway'))
# The simulation supplies its own radio and never calls the system bus.
try:
    import dbus
except ModuleNotFoundError as exc:
    if exc.name!='dbus': raise
    sys.modules['dbus']=ModuleType('dbus')
import routes
from radio import Problem

def main():
    usb='02:00:00:00:00:01'
    onboard='02:00:00:00:00:02'
    a,b='wifi:'+usb,'wifi:'+onboard
    with tempfile.TemporaryDirectory() as root:
        routes.INVENTORY=Path(root)/'hardware.json'
        routes.kind=lambda name:'wifi'
        radio=SimpleNamespace(devices={usb:dict(bus='USB',driver='ath9k_htc',name='wlan0',ap=False),
             onboard:dict(bus='Built-in',driver='brcmfmac',name='wlan1',ap=False)})
        routes.discover(radio)
        conf=routes.validate(dict(routes.DEFAULT,order=[a,b,'wired','phone']))
        routes.run=lambda *args:json.dumps([{'dev':'wlan1','gateway':'192.0.2.1','metric':1},
                                             {'dev':'wlan0','gateway':'198.51.100.1','metric':50}])
        def choice(health={}):
            return routes.choose(conf,routes.available(conf,radio),health,time.time())
        assert choice()['name']=='wlan0'
        assert choice({a:dict(at=time.time(),down=True,route=choice())})['key']==b
        radio.devices[usb]['name']='wlan1'
        radio.devices[onboard]['name']='wlan0'
        assert choice()['name']=='wlan1'
        radio.devices.pop(usb)
        assert routes.discover(radio)[usb]['bus']=='USB'
        assert choice()['key']==b
        conf['order']=[a]
        assert choice()=={}
        radio.devices[usb]=dict(bus='USB',driver='ath9k_htc',name='wlan1',ap=False)
        assert choice()['key']==a
        radio.devices[usb]['ap']=True
        assert choice()=={}
        for invalid in [[a,a],['wifi',a],['wifi:bad'],['wlan1']]:
            try: routes.validate(dict(conf,order=invalid))
            except Problem: continue
            raise AssertionError('unsafe priority')
    print('PASS two Wi-Fi priorities, renaming, removal, registry, failover, reappearance and AP exclusion')

if __name__=='__main__': main()
