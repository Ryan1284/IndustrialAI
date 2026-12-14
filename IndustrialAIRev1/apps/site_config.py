"""Shared settings contract. Files are local to a single Compose installation."""
import json
import os
from pathlib import Path
import re
import tempfile
import time
from urllib.parse import urlsplit

ROOT = Path(os.environ['INDUSTRIAL_CONFIG']) if os.environ.get('INDUSTRIAL_CONFIG') else None
RANGES = dict(discovery=(10,86400), catalog=(2,3600), maxTags=(1,100), batch=(1,100),
              queue=(10,20000), flush=(0.1,10), retry=(0.5,60), write=(1,200))
RATES = (250,500,1000,2000)
IDENTITY = ('namespace','controller')


class Invalid(ValueError):
    """Only fixed, safe messages are returned to the browser."""


def defaults(c):
    u=urlsplit(c.PLC_URL)
    if u.scheme!='opc.tcp' or u.username is not None or u.password is not None or u.path not in ('','/'):
        raise Invalid('Unsupported preconfigured endpoint.')
    host,port=u.hostname,u.port or 4840
    if os.environ.get('INDUSTRIAL_PLC_ENDPOINTS','').strip():
        host,port=allowed({})[0].rsplit(':',1)
        port=int(port)
    return dict(controller=c.CONTROLLER, host=host, port=port,
                namespace=c.PLC_NAMESPACE, poll=int(c.POLL_INTERVAL*1000),
                discovery=c.DISCOVERY_INTERVAL, catalog=c.REFRESH_INTERVAL,
                maxTags=c.MAX_ACTIVE_TAGS, batch=c.READ_BATCH, queue=c.QUEUE_CYCLES,
                flush=c.FLUSH_INTERVAL, retry=c.RETRY_INTERVAL, write=c.MAX_WRITE_CYCLES)


def authority(c):
    return f"{c['host']}:{c['port']}"


def allowed(base):
    values=os.environ.get('INDUSTRIAL_PLC_ENDPOINTS','').strip()
    return [s.strip().lower() for s in values.split(',')] if values else [authority(base)]


def validate(c,base):
    if not isinstance(c,dict) or set(c)!=set(base):
        raise Invalid('Unexpected or missing configuration fields.')
    if any(c[k]!=base[k] for k in IDENTITY):
        raise Invalid('This installation is bound to one controller and namespace.')
    if (not isinstance(c['host'],str) or len(c['host'])>253 or
            not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.-]*',c['host']) or
            type(c['port']) is not int or not 1<=c['port']<=65535 or authority(c) not in allowed(base)):
        raise Invalid('Select a site-approved endpoint for this controller.')
    if type(c['poll']) is not int or c['poll'] not in RATES:
        raise Invalid('Choose a supported polling interval.')
    for k,(lo,hi) in RANGES.items():
        v=c[k]
        if type(v) not in (int,float) or not lo<=v<=hi or (k not in ('flush','retry') and int(v)!=v):
            raise Invalid(f'Invalid {k}. Allowed range {lo} to {hi}.')
        if k not in ('flush','retry'):
            c[k]=int(v)
    return c


def load(name,default=None):
    if ROOT is None:
        return default
    try:
        return json.loads((ROOT/name).read_text(encoding='utf8'))
    except FileNotFoundError:
        return default


def write(name,value,root=None):
    root=root or ROOT
    fd, tmp=tempfile.mkstemp(dir=root)
    try:
        with os.fdopen(fd,'w',encoding='utf8') as f:
            json.dump(value,f,allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp,root/name)
        if os.name=='posix':
            handle=os.open(root,os.O_RDONLY)
            try:
                os.fsync(handle)
            finally:
                os.close(handle)
    finally:
        Path(tmp).unlink(missing_ok=True)


def initial(base):
    return dict(version=0,config=base.copy(),history=[],rates=[],request='',at=0)


def active(base):
    state=load('active.json',initial(base))
    validate(state['config'],base)
    return state


def pending(state):
    req=load('request.json')
    if (req and req['version']==state['version'] and time.time()<req['expires']
            and load('rejected.json',{}).get('id')!=req['id']):
        return req


def commit(state, req):
    now=time.time()
    if req['version']!=state['version'] or now>=req['expires']:
        raise Invalid('Request expired or superseded.')
    saved={k:state[k] for k in ('version','config','at')}
    rates=state['rates'][:]
    if state['config']['poll']!=req['config']['poll']:
        rates.append([now,state['config']['poll'],req['config']['poll']])
    record=dict(version=state['version']+1,at=now,config=req['config'],request=req['id'],
                history=([saved]+state['history'])[:20],rates=rates[-500:])
    write('active.json',record)
    return record


def rate(start=None,end=None):
    state=load('active.json')
    if not state:
        return 500
    ms=state['config']['poll']
    if start is not None:
        for ts,previous,current in reversed(state['rates']):
            if ts>=end.timestamp():
                ms=previous
            elif ts>=start.timestamp():
                raise Invalid('The window spans a polling interval change. Select a shorter or different window.')
            else:
                break
    return ms


def expected(start,end):
    return round((end-start).total_seconds()*1000/rate(start,end))


def endpoint(default):
    state=load('active.json')
    if state:
        return 'opc.tcp://'+authority(state['config'])
    if ROOT and os.environ.get('INDUSTRIAL_PLC_ENDPOINTS','').strip():
        return 'opc.tcp://'+allowed({})[0]
    return default


async def check_identity(client, config):
    namespaces=await client.get_namespace_array()
    if len(namespaces)<=6 or namespaces[6]!=config['namespace']:
        raise Invalid('OPC UA namespace did not match this installation.')
    matches=0
    for node in await client.nodes.objects.get_children():
        if node.nodeid.NamespaceIndex==6:
            name=(await node.read_display_name()).Text or ''
            matches+=name.split(',')[-1].strip().lower()==config['controller'].lower()
    if matches!=1:
        raise Invalid('Expected one matching controller root.')
