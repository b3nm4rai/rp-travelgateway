"""Policy tests use temporary settings. Run from staging as root on the Pi."""
import tempfile, json, os, secrets, subprocess as sp, sys, time
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'gateway'))
import routes, watch, control, features, webpolicy, clients, access
from radio import Problem
from app import app,qr
import tunnel

def reject(fn,*args):
    try: fn(*args)
    except Problem: return
    raise AssertionError('Expected validation failure')

def test():
    conf=dict(routes.DEFAULT,order=['wifi','wired','phone'])
    links={i:dict(role=i,name='test'+str(n)) for n,i in enumerate(conf['order'])}
    health={}
    def winner(): return routes.choose(conf,links,health,time.time()).get('role','')
    def check(answer): health['wifi']=watch.sample(health.get('wifi',{}),links['wifi'],dict(state=answer))
    assert winner()=='wifi'
    for i in range(2):
        check('Connected, internet unavailable')
        assert winner()=='wifi'
    check('Connected, internet unavailable')
    assert winner()=='wired'
    check('Internet available')
    assert winner()=='wired'
    check('Internet available')
    assert winner()=='wifi'
    for _ in range(4): check('Connected, captive portal suspected')
    assert winner()=='wifi'
    del links['wifi']
    assert winner()=='wired'
    del links['wired']
    assert winner()=='phone'
    conf['order']=[]
    assert not winner()
    reject(routes.validate,dict(conf,order=['wifi','wifi']))
    reject(routes.validate,dict(conf,dns=['127.0.0.1']))
    reject(routes.validate,dict(conf,order=['eth0']))
    print('PASS failover thresholds, failback, portal retention, offline and validation')
    with app.app_context():
        code=qr(dict(ssid='Temporary;Sample',password=secrets.token_urlsafe(16))).get_json()['data']
        assert code.startswith('iVBOR')
    print('PASS QR generation from input only')
    with tempfile.TemporaryDirectory() as root:
        t=Path(root)
        tunnel.DIR=t
        tunnel.PROFILE=t/'wireguard.json'
        tunnel.ON=t/'vpn-enabled'
        tunnel.SELECT=t/'vpn-slot'
        def key(): return sp.check_output(['wg','genkey'],text=True).strip()
        cfg=f'[Interface]\nAddress = 10.77.0.11/32\nPrivateKey = {key()}\nDNS = 10.77.0.1\n[Peer]\nPublicKey = {key()}\nEndpoint = 192.0.2.1:51820\nAllowedIPs = 0.0.0.0/0'
        for i in [1,2]: tunnel.import_profile(dict(config=cfg,label='Lab '+str(i)))
        assert tunnel.slot()==2
        tunnel.select(1)
        assert tunnel.info()['label']=='Lab 1'
        assert tunnel.read()['private'] not in json.dumps(tunnel.info())
        assert (tunnel.profile().stat().st_mode & 0o777)==0o600
        print('PASS two isolated WireGuard profiles, selection, key permissions and public metadata')
        clients.FILE=t/'clients'
        clients.LEASES=t/'leases'
        clients.sync=lambda force:None
        cfg=dict(mac='02:00:00:00:00:56',ip='192.168.253.2',mode='normal',rate=2000,label='test')
        lan=dict(cidr='192.168.253.1/24')
        clients.change(cfg,lan)
        reject(clients.change,dict(cfg,ip='192.168.253.1'),lan)
        reject(clients.change,dict(cfg,mac='02:00:00:00:00:58'),lan)
        reject(clients.change,dict(cfg,rate=-2),lan)
        reject(clients.change,dict(cfg,mac='bad'),lan)
        print('PASS DHCP reservation uniqueness, address bounds and policy validation')

if __name__=='__main__': test()
