"""Single-process local configuration API. No Docker control or SQL writes."""
import asyncio
import getpass
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import threading
import time

import site_config as cfg

ADMIN=Path(os.environ.get('INDUSTRIAL_ADMIN','/var/lib/industrial-admin'))
LOCK=threading.Lock()
SESSIONS={}
TICKETS={}
FAILURES=[]


def provision():
    if not os.isatty(0):
        raise SystemExit('Use an interactive terminal.')
    first=getpass.getpass('New configuration passphrase (12 or more characters): ')
    if not 12<=len(first)<=256 or first!=getpass.getpass('Repeat passphrase: '):
        raise SystemExit('Passphrases differ or length invalid.')
    set_password(first)
    print('Configuration access ready. Unlock in the local dashboard.')


def set_password(value):
    salt=secrets.token_bytes(20)
    digest=hashlib.pbkdf2_hmac('sha256',value.encode(),salt,600000)
    cfg.write('admin.json',dict(salt=salt.hex(),digest=digest.hex()),ADMIN)


def access_mode():
    if (ADMIN/'admin.json').is_file():
        return 'protected'
    if os.environ.get('INDUSTRIAL_DASHBOARD_ACCESS')=='local' or (ADMIN/'local.json').is_file():
        return 'local'
    return 'new'


def authorized(token):
    mode=access_mode()
    if mode=='local':
        return True
    entry=SESSIONS.get(token)
    return bool(mode=='protected' and entry and entry[0]>time.monotonic() and
                entry[1]==(ADMIN/'admin.json').stat().st_mtime_ns)


def setup(data):
    """Only the first explicit choice initializes this installation."""
    if access_mode()!='new':
        raise cfg.Invalid('Setup is already complete. Refresh this page.')
    mode=data.get('mode')
    if mode=='local' and data.get('confirm') is True:
        cfg.write('local.json',{'mode':'local'},ADMIN)
    elif mode=='protected':
        value=data.get('passphrase')
        if not isinstance(value,str) or not 12<=len(value)<=256 or not value.strip():
            raise cfg.Invalid('Enter a passphrase of 12 to 256 characters.')
        if value!=data.get('repeat'):
            raise cfg.Invalid('The passphrases do not match.')
        set_password(value)
    else:
        raise cfg.Invalid('Choose how to manage this installation.')
    return {'mode':access_mode()}


def authenticate(value):
    now=time.monotonic()
    FAILURES[:]=[ts for ts in FAILURES if ts>now-60]
    if len(FAILURES)>=5:
        raise cfg.Invalid('Too many attempts. Wait one minute.')
    if not isinstance(value,str) or not 1<=len(value)<=256 or not (ADMIN/'admin.json').exists():
        raise cfg.Invalid('Use the configuration setup in the dashboard.')
    record=json.loads((ADMIN/'admin.json').read_text())
    attempt=hashlib.pbkdf2_hmac('sha256',value.encode(),bytes.fromhex(record['salt']),600000)
    if not hmac.compare_digest(attempt.hex(),record['digest']):
        FAILURES.append(now)
        raise cfg.Invalid('Access denied.')
    token=secrets.token_urlsafe(32)
    SESSIONS.clear()
    TICKETS.clear()
    SESSIONS[token]=(now+900,(ADMIN/'admin.json').stat().st_mtime_ns)
    return {'token':token}


def info(base):
    state=cfg.active(base)
    return dict(version=state['version'],endpoints=cfg.allowed(base),history=state['history'],
                pending=bool(cfg.pending(state)),profiles=cfg.load('profiles.json',{}),
                ready=access_mode()!='new',access=access_mode(),active=state['config'],
                lab_retention=LAB is not None)


async def probe(c):
    from asyncua import Client
    client=Client(url='opc.tcp://'+cfg.authority(c),timeout=4)
    async with client:
        await cfg.check_identity(client,c)


# Disposable test harness injects a test-only policy adapter. No production adapter.
LAB=None


async def handle(data,h,base):
    if not LOCK.acquire(False):
        raise cfg.Invalid('A settings operation is already running.')
    try:
        return await operation(data,h,base)
    finally:
        LOCK.release()


async def operation(data,h,base):
    action=data.get('action')
    if not cfg.ROOT or not (cfg.ROOT/'active.json').is_file():
        raise cfg.Invalid('Collector has not initialized configuration storage.')
    if action=='setup':
        return setup(data)
    if action=='unlock':
        return authenticate(data.get('passphrase'))
    token=data.get('token')
    now=time.monotonic()
    if access_mode()=='local':
        if action not in ('profile','test','apply'):
            raise cfg.Invalid('Unknown local operation.')
        # Separate short-lived test tickets across browser tabs.
        client=data.get('client')
        if not isinstance(client,str) or not re.fullmatch('[a-f0-9]{32}',client):
            raise cfg.Invalid('Refresh this dashboard.')
        token='local:'+client
        for key,tested in list(TICKETS.items()):
            if tested[3]<=now:
                TICKETS.pop(key,None)
        if action=='test' and len(TICKETS)>=32 and token not in TICKETS:
            raise cfg.Invalid('Wait for previous connection tests to expire.')
    else:
        session=SESSIONS.get(token) if isinstance(token,str) else None
        if not session or session[0]<=now or session[1]!=(ADMIN/'admin.json').stat().st_mtime_ns:
            raise cfg.Invalid('Unlock configuration again.')
        if action=='lock':
            SESSIONS.clear()
            TICKETS.clear()
            return {'locked':True}
    state=cfg.active(base)
    if data.get('version')!=state['version']:
        raise cfg.Invalid('Another revision is active. Refresh and review changes.')
    if action=='retention' and LAB is not None:
        return await LAB(data)
    c=cfg.validate(data.get('config'),base)
    if action=='profile':
        label=data.get('label')
        if not isinstance(label,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 ._-]{0,47}',label):
            raise cfg.Invalid('Use a short profile name with letters and numbers.')
        profiles=cfg.load('profiles.json',{})
        if label in profiles or len(profiles)>=100:
            raise cfg.Invalid('Choose a new name. Maximum 100 saved profiles.')
        profiles[label]=c
        cfg.write('profiles.json',profiles)
        return {'profiles':profiles}
    if cfg.pending(state):
        raise cfg.Invalid('An apply request is still pending. Refresh to check it.')
    if action=='test':
        TICKETS.pop(token,None)
        count=(await h.query("SELECT count(*) AS n FROM public.tags WHERE enabled"))[0]['n']
        if c['maxTags']<count:
            raise cfg.Invalid('Tag limit is below the number of enabled tags.')
        try:
            await asyncio.wait_for(probe(c),10)
        except cfg.Invalid:
            raise
        except Exception:
            raise cfg.Invalid('OPC UA read failed. Verify the approved endpoint and network.')
        ticket=secrets.token_urlsafe(24)
        TICKETS[token]=(ticket,c,state['version'],time.monotonic()+120)
        return dict(ticket=ticket,enabled=count)
    if action!='apply' or data.get('confirm') is not True:
        raise cfg.Invalid('Explicit confirmation required.')
    tested=TICKETS.pop(token,None)
    if not tested or tested[:3]!=(data.get('ticket'),c,state['version']) or tested[3]<=now:
        raise cfg.Invalid('Test this exact configuration again before applying.')
    if c==state['config']:
        raise cfg.Invalid('No changes to apply.')
    req=dict(id=secrets.token_hex(16),config=c,version=state['version'],expires=time.time()+25)
    cfg.write('request.json',req)
    for _ in range(106):
        await asyncio.sleep(.25)
        current=cfg.active(base)
        if current['request']==req['id']:
            return dict(applied=current['version'])
        rejection=cfg.load('rejected.json',{})
        if rejection.get('id')==req['id']:
            raise cfg.Invalid(rejection['reason'])
    raise cfg.Invalid('No collector acknowledgement. Refresh to verify active settings.')


if __name__=='__main__':
    provision()
