"""Optional authenticator. Root retains the seed and consumes recovery codes once."""
import base64
import hashlib
import json
import secrets
import subprocess
import threading
import time
from pathlib import Path
import pyotp
from werkzeug.security import check_password_hash
from radio import Problem
import routes

PATH=Path('/etc/travel-gateway/auth/factor')
LOCK=threading.Lock()
pending=None
attempts=[]

def digest(value):
    return hashlib.sha256(value.encode('ascii')).hexdigest()

def verify(config,code):
    if type(code)!=str or len(code)>32 or not code.isascii(): return False
    value=code.strip().lower()
    if len(value)==20:
        hashed=digest(value)
        if hashed in config['recovery']:
            config['recovery'].remove(hashed)
            return True
    if len(value)!=6 or not value.isdigit(): return False
    otp=pyotp.TOTP(config['secret'])
    now=int(time.time())//30
    for step in (now,now-1,now+1):
        if step>config['last'] and otp.verify(value,for_time=step*30):
            config['last']=step
            return True
    return False

def handle(d):
    global pending,attempts
    with LOCK:
        op=d['op']
        now=time.monotonic()
        attempts=[v for v in attempts if now-v<120]
        if len(attempts)>=8: raise Problem('Wait two minutes before trying again.')
        attempts.append(now)
        if op=='factor_login':
            config=routes.readfile(PATH,None)
            if not config or not verify(config,d.get('code')): return False
            routes.store(PATH,config)
            attempts.clear()
            return config['id']
        if d.get('confirm') is not True: raise Problem('Confirmation required.')
        if op=='factor_finish':
            if not pending or pending['until']<now or PATH.exists() or d.get('nonce')!=pending['nonce']:
                raise Problem('Setup expired. Start again.')
            if not verify(pending['config'],d.get('code')):
                raise Problem('Check the code and the Pi clock.')
            routes.store(PATH,pending['config'])
            pending=None
            attempts.clear()
            return True
        password=PATH.parent/'password'
        if not password.exists(): password=PATH.parent.parent/'password'
        pw=d.get('password')
        if type(pw)!=str or len(pw)>256 or not check_password_hash(password.read_text().strip(),pw):
            raise Problem('Check your current password.')
        if op=='factor_remove' and PATH.exists():
            if not verify(routes.readfile(PATH,{}),d.get('code')):
                raise Problem('Check the code or use an unused recovery code.')
            PATH.unlink()
            pending=None
            attempts.clear()
            return True
        if op!='factor_start' or PATH.exists(): raise Problem('Check the current authenticator status.')
        seed=pyotp.random_base32()
        uri=pyotp.TOTP(seed).provisioning_uri(name='admin',issuer_name='Travel Gateway')
        image=subprocess.run(['/usr/bin/qrencode','-o','-','-s','7','-l','M'],input=uri.encode(),capture_output=True,check=True,timeout=4).stdout
        codes=[secrets.token_hex(10) for _ in range(6)]
        pending=dict(until=now+300,nonce=secrets.token_urlsafe(24),config=dict(
            secret=seed,last=0,recovery=[digest(x) for x in codes],id=secrets.token_hex(16)))
        return dict(seed=seed,image=base64.b64encode(image).decode(),nonce=pending['nonce'],codes=codes)
