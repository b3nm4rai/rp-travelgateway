"""Disposable namespaces exercise HTTPS policy and a local WireGuard peer."""
import subprocess as sp
import sys
import os
import ipaddress
import time
import tempfile
import signal
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'gateway'))
import webpolicy,tunnel

N=['tguide','tgremote','tguser']

def cmd(*words,ns=None,data=None,soft=False):
    a=(['ip','netns','exec',ns] if ns else [])+list(words)
    p=sp.run(a,input=data,text=True,capture_output=True,timeout=10)
    if p.returncode and not soft:
        raise RuntimeError(' '.join(a[:6])+' failed: '+p.stderr[:220]+p.stdout[:280])
    return p.stdout.strip() if not soft else p.returncode

def outer():
    assert not any((Path('/run/netns')/n).exists() for n in N)
    made=[]
    try:
        for n in N:
            cmd('ip','netns','add',n)
            made.append(n)
            cmd('ip','-n',n,'link','set','lo','up')
        for ns,port in [('tgremote','wltest'),('tguser','eth0')]:
            cmd('ip','-n','tguide','link','add',port,'type','veth','peer','name','peer0','netns',ns)
        sp.run(['ip','netns','exec','tguide','python3','-Bu',__file__,'inside'],check=True,timeout=85)
    finally:
        for n in reversed(made):
            cmd('ip','netns','del',n,soft=True)

def inside():
    assert os.stat('/proc/self/ns/net').st_ino==os.stat('/run/netns/tguide').st_ino
    assert not Path('/sys/class/net/br-travel').exists()
    def remote(*a,**kw):
        return cmd(*a,ns='tgremote',**kw)
    def client(*a,**kw):
        return cmd(*a,ns='tguser',**kw)
    cmd('ip','link','add','br-travel','type','bridge')
    cmd('ip','link','set','eth0','master','br-travel')
    for dev in ('eth0','wltest','br-travel'):
        cmd('ip','link','set',dev,'up')
    for dev,addr in [('br-travel','192.168.253.1/24'),('wltest','192.0.2.2/24')]:
        cmd('ip','addr','add',addr,'dev',dev)
    for fn,addr in [(client,'192.168.253.104/24'),(remote,'192.0.2.1/24')]:
        fn('ip','link','set','peer0','up')
        fn('ip','addr','add',addr,'dev','peer0')
    client('ip','route','add','default','via','192.168.253.1')
    cmd('ip','route','add','default','via','192.0.2.1','dev','wltest','table','4253')
    cmd('ip','route','add','default','via','192.0.2.1','dev','wltest')
    cmd('ip','rule','add','prio','10453','iif','br-travel','table','4253')
    cmd('sysctl','-q','-w','net.ipv4.ip_forward=1')
    cmd('nft','-f','-',data=(ROOT/'deploy/network/travel.nft').read_text()+"""
add element bridge travel_ports wired { "eth0" }
add element inet travel_guard exits { "wltest" }
add element inet travel_guard client4 { 192.168.253.0/24 }
add element inet travel_guard gateway4 { 192.168.253.1 }
table ip test_nat {
 chain outnat {
 type nat hook postrouting priority srcnat; policy accept;
 ip saddr 192.168.253.0/24 masquerade
 }
}
""")
    tunnel.policy(False)
    web=sp.Popen(['python3','-m','http.server','8443','--bind','0.0.0.0'],stdout=sp.DEVNULL,stderr=sp.DEVNULL)
    try:
        for _ in range(40):
            if web.poll() is not None:
                raise RuntimeError('Test HTTP listener stopped')
            if ':8443' in cmd('ss','-ltn'):
                break
            time.sleep(.1)
        def test(fn,ip):
            return fn('curl','-q','--noproxy','*','--max-time','1','-s','-o','/dev/null','http://'+ip+':8443/',soft=True)==0
        def policy(**kwargs):
            entries=[('br-travel',ipaddress.ip_interface('192.168.253.1/24'))]
            rules,_=webpolicy.compile_rules(dict(webpolicy.DEFAULT,**kwargs),entries,'')
            cmd('nft','-f','-',data=rules)
        policy()
        assert test(client,'192.168.253.1')
        assert not test(remote,'192.0.2.2')
        policy(cable=False)
        assert not test(client,'192.168.253.1')
        policy(wifi=False)
        assert test(client,'192.168.253.1')
        policy(sources=['192.168.253.105'])
        assert not test(client,'192.168.253.1')
        policy(sources=['192.168.253.104'])
        assert test(client,'192.168.253.1')
        cmd('ip','link','set','eth0','down')
        cmd('ip','link','set','eth0','name','wlclient')
        cmd('ip','link','set','wlclient','up')
        policy(wifi=False)
        assert not test(client,'192.168.253.1')
        policy(cable=False)
        assert test(client,'192.168.253.1')
        print('PASS public-side denial, split travel port access, source restrictions')
    finally:
        web.terminate()
        web.wait()
    import clients,routes
    real_mac=client('cat','/sys/class/net/peer0/address')
    clients.leased=lambda:{real_mac:'192.168.253.104'}
    def check_rules(mode):
        clients.entries=lambda:{real_mac:dict(ip='',label='Temporary',mode=mode,rate=500)}
        cmd('nft','-f','-',data=clients.rules())
    def echo():
        return client('ping','-c','1','-W','1','192.0.2.1',soft=True)==0
    check_rules('normal')
    assert echo()
    assert clients.info()['totals'][real_mac]['up']>0
    assert clients.info()['totals'][real_mac]['down']>0
    import insights
    with tempfile.TemporaryDirectory() as temp:
        olddir=routes.DIR
        routes.DIR=Path(temp)
        insights.METER=routes.DIR/'usage.json'
        clients.STAMP=routes.DIR/'stamp'
        clients.HOSTS=routes.DIR/'reservations'
        clients.PID=routes.DIR/'unused'
        clients.HOSTS.write_text('')
        def simulated_counters(*args,**kwargs):
            return '{"nftables":[{"counter":{"name":"travel_tx","bytes":700000}},{"counter":{"name":"travel_rx","bytes":600000}}]}'
        insights.run=simulated_counters
        assert insights.meter(budget=1,stop=True)['limited']
        assert not echo()
        assert not insights.meter(budget=2,stop=True)['limited']
        assert echo()
        routes.DIR=olddir
        print('PASS optional trip pause and resumption')
    check_rules('pause')
    assert not echo()
    check_rules('vpn')
    assert not echo()
    check_rules('normal')
    routes.protect('')
    assert not echo()
    routes.protect('wltest')
    assert echo()
    check_rules('vpn')
    print('PASS device accounting, pause, VPN-only policy, offline block and selected route')
    secret=cmd('wg','genkey')
    peer=cmd('wg','genkey')
    pub=cmd('wg','pubkey',data=secret+'\n')
    pub2=cmd('wg','pubkey',data=peer+'\n')
    remote('ip','link','add','remote0','type','wireguard')
    remote('wg','set','remote0','private-key','/dev/stdin','listen-port','51820',
           'peer',pub,'allowed-ips','10.77.0.2/32',data=peer+'\n')
    remote('ip','addr','add','10.77.0.1/24','dev','remote0')
    remote('ip','link','set','remote0','up')
    raw=f"[Interface]\nPrivateKey = {secret}\nAddress = 10.77.0.2/32\nDNS = 10.77.0.1\n[Peer]\nPublicKey = {pub2}\nEndpoint = 192.0.2.1:51820\nAllowedIPs = 0.0.0.0/0, ::/0\n"
    conf=tunnel.parse(raw,'test')
    for bad in [raw+'PostUp = false',raw+'\n[Peer]\n',raw.replace('0.0.0.0/0','10.0.0.0/8')]:
        try:
            tunnel.parse(bad,'bad')
        except tunnel.Problem:
            continue
        raise AssertionError('unsafe profile')
    print('PASS profile parsing and no execution hooks')
    tunnel.policy(True)
    tunnel.configure(conf)
    print(cmd('ip','route','get','10.77.0.1','from','192.168.253.104','iif','br-travel'))
    print(client('ping','-c','2','-W','2','10.77.0.1'))
    assert int(cmd('wg','show',tunnel.DEV,'latest-handshakes').split()[1])>0
    print('PASS encrypted forwarding and handshake')
    remote('nft','-f','-',data="""table inet peer_lab {
chain input {
 type filter hook input priority filter; policy accept;
 iifname "peer0" ip daddr 10.77.0.1 drop
 iifname "remote0" ip daddr 192.0.2.1 drop
}
}
""")
    check_rules('direct')
    assert echo()
    assert client('ping','-c','1','-W','1','10.77.0.1',soft=True)!=0
    check_rules('vpn')
    assert client('ping','-c','1','-W','1','10.77.0.1',soft=True)==0
    print('PASS explicit direct exception and restoration of VPN-only routing')
    workers=[]
    with tempfile.TemporaryDirectory() as td:
        try:
            def daemon(ns,addr,*args):
                workers.append(sp.Popen(['ip','netns','exec',ns,'dnsmasq','--keep-in-foreground',
                    '--conf-file=/dev/null','--bind-interfaces','--except-interface=lo',
                    '--listen-address='+addr,'--no-hosts','--no-resolv','--user=nobody',
                    '--pid-file=',*args]))
            servers=Path(td)/'servers'
            os.chmod(td,0o755)
            servers.write_text('server=10.77.0.1@tg-vpn\n')
            servers.chmod(0o644)
            daemon('tgremote','10.77.0.1','--listen-address=192.0.2.1','--address=/gateway.test/198.51.100.20')
            daemon('tguide','192.168.253.1','--servers-file='+str(servers),'--clear-on-reload')
            for _ in range(40):
                if ':53 ' in cmd('ss','-lun') and ':53 ' in remote('ss','-lun'):
                    break
                time.sleep(.1)
            assert all(p.poll() is None for p in workers)
            print(cmd('ip','route','get','10.77.0.1','oif','tg-vpn'))
            print(cmd('sysctl','net.ipv4.conf.all.rp_filter','net.ipv4.conf.tg-vpn.rp_filter'))
            def lookup(name):
                return client('busybox','nslookup','-type=A',name+'.gateway.test','192.168.253.1',soft=True)
            assert '198.51.100.20' in client('busybox','nslookup','-type=A','secure.gateway.test','192.168.253.1')
            servers.write_text('server=192.0.2.1@wltest\n')
            workers[-1].send_signal(signal.SIGHUP)
            time.sleep(.2)
            assert lookup('leak')!=0
            tunnel.policy(False)
            assert lookup('blocked')!=0
            check_rules('normal')
            assert lookup('direct')==0
            tunnel.policy(True)
            print('PASS client DNS through WireGuard, direct fallback blocked until explicitly off')
        finally:
            for p in workers:
                p.terminate()
                p.wait(timeout=3)
    check_rules('normal')
    tunnel.remove()
    def ping():
        return client('ping','-c','1','-W','1','192.0.2.1',soft=True)==0
    assert not ping()
    tunnel.policy(False)
    assert ping()
    print('PASS tunnel loss blocked, explicit off restored plain uplink')
    import uplink
    with tempfile.TemporaryDirectory() as temp:
        t=Path(temp)
        routes.FILE=t/'settings'
        routes.TRIAL=t/'trial'
        routes.HEALTH=t/'health'
        routes.LIVE=t/'live'
        uplink.DNS=t/'dns'
        uplink.BR='isolation-lab'
        tunnel.ON=t/'never'
        routes.kind=lambda name:{'wltest':'wifi','eth1':'wired','usb0':'phone'}.get(name,'')
        remote('ip','addr','add','203.0.113.8/32','dev','lo')
        for n,port in enumerate(['eth1','usb0'],1):
            peer='remote'+str(n)
            base='198.51.'+str(n)+'.'
            cmd('ip','link','add',port,'type','veth','peer','name',peer,'netns','tgremote')
            cmd('ip','link','set',port,'up')
            cmd('ip','addr','add',base+'2/24','dev',port)
            remote('ip','link','set',peer,'up')
            remote('ip','addr','add',base+'1/24','dev',peer)
            cmd('ip','route','add','default','via',base+'1','dev',port,'metric',str(100*n))
        routes.store(routes.FILE,dict(routes.DEFAULT,order=['wired','wifi','phone'],dns=['9.9.9.9']))
        def path(port):
            uplink.update()
            assert routes.selected()['name']==port
            assert 'dev '+port+' ' in cmd('ip','route','get','203.0.113.8','from','192.168.253.104','iif','br-travel')
            assert uplink.DNS.read_text().strip()=='server=9.9.9.9@'+port
            assert client('ping','-c','1','-W','1','203.0.113.8',soft=True)==0
        path('eth1')
        cmd('ip','link','set','eth1','down')
        path('wltest')
        cmd('ip','link','set','wltest','down')
        path('usb0')
        routes.store(routes.FILE,dict(routes.DEFAULT,order=[]))
        uplink.update()
        assert client('ping','-c','1','-W','1','203.0.113.8',soft=True)!=0
        print('PASS real policy routing and DNS binding on three virtual links, failover and local-only mode')

if __name__=='__main__':
    if len(sys.argv)==1: outer()
    else: inside()
