"""Slow recovery loop. No radio resets, reboots or portal authentication."""
import time
import json
from pathlib import Path
import access, routes, uplink, clients, insights, tunnel, lan
from radio import Radio,run

last={}
memo={}
events=[]
def event(msg):
    global events
    if not events: events=routes.readfile(routes.EVENTS,[])
    events=([dict(at=int(time.time()),text=msg)]+events)[:40]
    routes.store(routes.EVENTS,events)
    print(msg,flush=True)

def changed(key,value):
    before=last.get(key)
    last[key]=value
    return before!=value

def retry(name,condition,action):
    now=time.monotonic()
    if not condition:
        memo.pop(name,None)
        return
    deadline=memo.setdefault(name,now+45)
    if now>=deadline:
        memo[name]=now+300
        event('Retrying '+name)
        action()

def recover():
    r=Radio()
    ap=access.describe(r)
    dev=r.devices.get(ap['mac'])
    retry('private AP',ap['enabled'] and dev and not ap['online'] and dev['state'] in (30,120),
          lambda:run('nmcli','-w','0','con','up',access.AP,'ifname',dev['name']))
    order=routes.settings()['order']
    for saved in r.saved().values():
        mac=saved['mac']
        if not saved['auto'] or not ('wifi' in order or 'wifi:'+mac in order): continue
        station=r.devices.get(mac)
        idle=station and not station['ap'] and station['state'] in (30,120)
        if 'wifi' in order and any(40<=v['state']<=100 and not v['ap'] for v in r.devices.values()):
            idle=False
        retry('saved Wi-Fi '+mac[-5:],idle,
              lambda:run('nmcli','-w','0','con','up','uuid',saved['uid'],'ifname',station['name']))
    retry('travel bridge',r.connection(access.BR)['profile']!=access.PROFILE,
          lambda:run('nmcli','-w','0','con','up',access.PROFILE))

def sample(old,row,answer):
    prev=old if old.get('route')==row else {}
    bad=answer['state']=='Connected, internet unavailable'
    failures=prev.get('failures',0)+1 if bad else 0
    good=0 if bad else prev.get('good',0)+1
    down=failures>=3 or (prev.get('down',False) and good<2)
    return dict(route=row,state=answer['state'],at=int(time.time()),failures=failures,good=good,down=down)

def cycle():
    clients.sync()
    if routes.TRIAL.exists(): return
    conf=routes.settings()
    for uid,expiry in routes.readfile(routes.EXPIRY,{}).items():
        if time.time()>=expiry:
            if uid in Radio().saved():
                run('nmcli','con','mod','uuid',uid,'connection.autoconnect','no')
            routes.expire(uid)
            event('A Wi-Fi auto-join period ended')
    if conf['watch']:
        try: recover()
        except Exception as exc:
            print('Device state changed during recovery check',type(exc).__name__,flush=True)
    available=routes.available(conf)
    health=routes.readfile(routes.HEALTH,{})
    checked={}
    for role in conf['order']:
        if role not in available: continue
        row=available[role]
        answer=insights.connectivity(row['name'])
        checked[role]=sample(health.get(role,{}),row,answer)
        if changed(role,answer['state']): event(routes.LABEL[row['role']]+' '+row['name']+' · '+answer['state'])
        if not conf['failover'] or not checked[role]['down']: break
    if routes.TRIAL.exists() or conf!=routes.settings(): return
    routes.store(routes.HEALTH,checked)
    current=routes.choose(conf,available,checked,time.time())
    if current!=routes.selected() or (current and not run('ip','route','show','table','4253',soft=True)):
        uplink.update()
    active=routes.selected()
    role=active.get('key',active.get('role',''))
    if changed('route',role): event('Selected '+routes.LABEL.get(active.get('role'),'local network only')+' '+active.get('name',''))
    state=checked.get(role,{})
    if (conf['autoVpn'] and not tunnel.enabled() and tunnel.profile().exists() and
        state.get('state')=='Internet available' and state.get('route')==routes.selected() and
        not routes.TRIAL.exists() and routes.settings()['autoVpn']):
        tunnel.set_enabled(True)
        event('WireGuard enabled after internet check')
    if changed('vpn',tunnel.enabled()): event('WireGuard '+('enabled' if tunnel.enabled() else 'off'))

if __name__=='__main__':
    while True:
        try: cycle()
        except Exception as exc: print('Health check failed',type(exc).__name__,flush=True)
        time.sleep(40)
