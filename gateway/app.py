import ipaddress
import password
import subprocess,base64
import json
import secrets
import socket
import threading
import time
from pathlib import Path
from flask import Flask, request, session, jsonify, send_from_directory, abort
from werkzeug.security import check_password_hash

app=Flask(__name__,static_folder=None)
WEB=Path(app.root_path)/'web'
config=Path('/etc/travel-gateway')

def factor_enabled():
    return (config/'auth'/'factor').exists()

def rpc(d):
    payload=json.dumps(d).encode()+b'\n'
    if len(payload)>16384: abort(413)
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(35)
        s.connect('/run/travel-control/control.sock')
        s.sendall(payload)
        return json.loads(s.makefile('rb').readline(200000))
app.config.update(SECRET_KEY=(config/'session').read_bytes(),SESSION_COOKIE_SECURE=True,
    SESSION_COOKIE_SAMESITE='Strict',SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_NAME='__Host-travel',
    PERMANENT_SESSION_LIFETIME=3600,MAX_CONTENT_LENGTH=16384)
attempts={}
lock=threading.Lock()

@app.before_request
def guard():
    if session.get('ok') and (session.get('factor',False)!=factor_enabled() or session.get('generation')!=credential().stat().st_mtime_ns or time.time()>=session.get('issued',session.get('expires',0)-3600)+60*password.timeout(config)):
        session.clear()
    local=request.environ['gunicorn.socket'].getsockname()[0]
    source=ipaddress.ip_address(request.remote_addr)
    if local!='127.0.0.1':
        try:
            lans=[addr.split('@',1) for addr in Path('/run/travel-control/gateway').read_text().split()]
            permitted=any(ip==local and source in ipaddress.ip_network(net) for ip,net in lans)
        except (OSError,ValueError):
            abort(403)
        if not permitted:
            abort(403)
    elif not source.is_loopback:
        abort(403)
    if request.host != local+':8443' or not request.is_secure:
        abort(403)
    if request.method=='POST':
        if request.headers.get('Origin')!='https://'+request.host or not request.is_json:
            abort(403)
        if not session.get('csrf') or not secrets.compare_digest(
                request.headers.get('X-CSRF-Token','').encode(),session['csrf'].encode()):
            abort(403)

@app.after_request
def protect(r):
    r.headers.update({'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',
        'Content-Security-Policy':"default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'",
        'Referrer-Policy':'no-referrer','X-Frame-Options':'DENY'})
    return r

@app.get('/')
def home():
    return send_from_directory(WEB,'index.html')

@app.get('/<any("ui.css","ui.js","extras.js"):asset>')
def asset(asset):
    return send_from_directory(WEB,asset)

def credential():
    f=config/'auth'/'password'
    return f if f.exists() else config/'password'

def qr(d):
    def escape(v):
        return ''.join(('\\' if c in '\\;,:\"' else '')+c for c in v)
    name,pw=d.get('ssid'),d.get('password')
    if (type(name)!=str or type(pw)!=str or not 1<=len(name.encode())<=32 or
        not 8<=len(pw.encode())<=63 or not (name+pw).isprintable()):
        return jsonify(error='Enter the private Wi-Fi password.'),400
    data='WIFI:T:WPA;S:'+escape(name)+';P:'+escape(pw)+';;'
    image=subprocess.run(['/usr/bin/qrencode','-o','-','-s','7','-l','M'],input=data.encode(),
        capture_output=True,check=True,timeout=4).stdout
    return jsonify(data=base64.b64encode(image).decode())

@app.get('/session')
def start():
    return jsonify(factor=factor_enabled(),signed=bool(session.get('ok')),csrf=session.setdefault('csrf',secrets.token_urlsafe(32)))

@app.post('/api')
def api():
    d=request.get_json()
    if type(d)!=dict:
        abort(400)
    if d.get('op')=='login':
        ip=request.remote_addr
        with lock:
            now=time.monotonic()
            attempts[ip]=[t for t in attempts.get(ip,[]) if now-t<120]
            if len(attempts[ip])>=6:
                return jsonify(error='Too many attempts. Wait two minutes.'),429
            attempts[ip].append(now)
        pw=d.get('password')
        if type(pw)!=str or len(pw)>256 or not check_password_hash(credential().read_text().strip(),pw):
            return jsonify(error='Incorrect administrator password.'),401
        second=factor_enabled()
        if second:
            try: ok=rpc(dict(op='factor_login',code=d.get('code'))).get('data')
            except (OSError,ValueError): ok=False
            if not ok: return jsonify(error='Check your authenticator or use a recovery code.'),401
        with lock:
            attempts.pop(ip,None)
        session.clear()
        session.update(ok=True,factor=second,csrf=secrets.token_urlsafe(32),generation=credential().stat().st_mtime_ns,
                       issued=time.time())
        return jsonify(data=True)
    if not session.get('ok'):
        abort(401)
    if d.get('op')=='factor_login': abort(403)
    if d.get('op')=='qr': return qr(d)
    if d.get('op')=='logout':
        session.clear()
        return jsonify(data=True)
    if d.get('op')=='route':
        # Trust the receiving socket, never a browser-provided session address.
        d['_local']=request.environ['gunicorn.socket'].getsockname()[0]
    try:
        response=rpc(d)
        if d.get('op')=='status' and 'data' in response:
            response['data']['sessionIP']=request.environ['gunicorn.socket'].getsockname()[0]
            response['data']['clientIP']=request.remote_addr
        return jsonify(response)
    except (OSError,ValueError):
        return jsonify(error='Network control is unavailable. Try again.'),503
