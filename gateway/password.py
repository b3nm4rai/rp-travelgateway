import getpass
import grp
import os
import secrets
from pathlib import Path
from werkzeug.security import generate_password_hash

ROOT=Path('/etc/travel-gateway')
TIMEOUTS=(5,15,30,60)
def timeout(root):
    try:
        n=int((root/'auth'/'timeout').read_text())
        if n in TIMEOUTS: return n
    except (OSError,ValueError):
        pass
    return 60

def write(name,value):
    root=ROOT
    path=(root/'auth' if name in ('password','timeout') and (root/'auth').is_dir() else root)/name
    tmp=path.with_suffix('.tmp')
    tmp.write_text(value)
    os.chown(tmp,0,grp.getgrnam('travel-web').gr_gid)
    tmp.chmod(0o640)
    tmp.replace(path)

def set_password(password):
    os.umask(0o077)
    write('password',generate_password_hash(password,method='scrypt:32768:8:1'))
    write('session',secrets.token_urlsafe(48))

if __name__=='__main__':
    while True:
        password=getpass.getpass('New web administrator password (12–128 characters): ')
        if 12<=len(password)<=128 and not password.isspace() and password==getpass.getpass('Repeat web password: '):
            set_password(password)
            print('Administrator password saved.')
            break
        print('Use 12–128 characters and enter the same password twice.')
