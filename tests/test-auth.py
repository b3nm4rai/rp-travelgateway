"""Exercise the actual Flask routes and factor helper against throwaway credentials."""
import tempfile, os, secrets, sys, time
from pathlib import Path
import pyotp

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'gateway'))
import app, factor, control, features, password
from werkzeug.security import generate_password_hash

class Local:
    def getsockname(self): return ('127.0.0.1',8443)

def test():
    with tempfile.TemporaryDirectory() as tmp:
        base=Path(tmp)
        (base/'auth').mkdir()
        app.config=base
        password.ROOT=base
        app.app.secret_key=secrets.token_bytes(32)
        factor.PATH=base/'auth'/'factor'
        def rpc(d):
            try: return dict(data=control.handle(d))
            except factor.Problem as exc: return dict(error=str(exc))
        app.rpc=rpc
        pw=secrets.token_hex(16)
        (base/'password').write_text(generate_password_hash(pw,method='scrypt:32768:8:1'))
        c=app.app.test_client()
        origin='https://127.0.0.1:8443'
        args=dict(base_url=origin,environ_overrides={'gunicorn.socket':Local()})
        for asset in ('index.html','ui.css','ui.js','extras.js'):
            url='/' if asset=='index.html' else '/'+asset
            with c.get(url,**args) as response:
                assert response.status_code==200 and response.data==(app.WEB/asset).read_bytes()
        def state(): return c.get('/session',**args).get_json()
        def request(op,**values):
            return c.post('/api',json=dict(op=op,**values),headers={'X-CSRF-Token':state()['csrf'],'Origin':origin},**args)
        assert not state()['signed'] and not state()['factor']
        assert request('timeout',minutes=5,confirm=True).status_code==401
        assert request('login',password=pw,minutes=15).status_code==200
        assert password.timeout(base)==60
        assert request('timeout',minutes=90,confirm=True).get_json().get('error')
        assert request('timeout',minutes=5,confirm=True).get_json().get('data')
        assert password.timeout(base)==5
        assert request('logout').status_code==200
        assert request('login',password=pw,minutes=60).status_code==200
        original=app.time
        from types import SimpleNamespace
        app.time=SimpleNamespace(time=lambda:time.time()+301)
        assert not state()['signed']
        app.time=original
        assert request('login',password=pw).status_code==200
        print('PASS authenticated persistent timeout and server expiry despite login override')
        assert state()['signed']
        assert request('factor_start',password='incorrect',confirm=True).get_json().get('error')
        pair=request('factor_start',password=pw,confirm=True).get_json()['data']
        assert len(pair['codes'])==6 and pair['image'].startswith('iVBOR')
        assert not factor.PATH.exists()
        code=pyotp.TOTP(pair['seed']).now()
        assert request('factor_finish',nonce=pair['nonce'],code=code,confirm=True).get_json()['data']
        assert not state()['signed'] and state()['factor']
        assert (factor.PATH.stat().st_mode&0o777)==0o600
        assert request('login',password=pw,code=code).status_code==401
        assert request('login',password=pw,code=pair['codes'][0]).status_code==200
        assert request('logout').status_code==200
        assert request('login',password=pw,code=pair['codes'][0]).status_code==401
        assert request('login',password=pw,code=pair['codes'][1]).status_code==200
        assert request('factor_remove',password=pw,code=pair['codes'][2],confirm=True).get_json()['data']
        assert not state()['signed'] and not state()['factor']
        print('PASS disposable login, authenticator enrollment, replay rejection, single-use recovery, removal and invalidation')

if __name__=='__main__': test()
