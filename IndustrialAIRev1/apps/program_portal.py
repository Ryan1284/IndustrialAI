"""TestBed program management. The importer alone owns the import credential."""
from hashlib import sha256
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler
import json
import os
from pathlib import Path
import secrets
import socket
import socketserver
import tempfile
import threading
import time
from xml.etree.ElementTree import ParseError

# Headroom for the XML tree and index inside the importer.
MAX_UPLOAD = 16 * 1024 * 1024
SOCKET = os.environ.get('PROGRAM_SOCKET','')
PROGRESS = os.environ.get('GRAPH_PROGRESS','')
TICKETS = {}


class Issue(ValueError):
    pass


def publish(path, **event):
    if not path:
        return
    try:
        from site_config import write
        write(Path(path).name,dict(event,at=time.time()),Path(path).parent)
    except OSError:
        pass  # Observability must not break the graph or folder watcher.


def watched(status):
    if SOCKET:
        publish(Path(SOCKET).with_name('watch.json'),status=status)


def read_status(path):
    try:
        return json.loads(Path(path).read_text()) if path else {}
    except (OSError,ValueError):
        return {}


def parse_upload(raw):
    import plc_auto_import as importer
    if not 0<len(raw)<=MAX_UPLOAD:
        raise Issue('Select a nonempty L5X file up to 16 MiB.')
    try:
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'Dashboard.L5X'
            path.write_bytes(raw)
            rev,rows=importer.load_export(path)
    except UnicodeError:
        raise Issue('Export the full controller as UTF-8 L5X.')
    except ParseError as exc:
        raise Issue(f'Invalid XML near line {exc.position[0]}, column {exc.position[1]}.')
    except ValueError as exc:
        if 'DTD' in str(exc):
            raise Issue('XML declarations containing DTDs or entities are rejected.')
        raise Issue('Expected a full TestBed / 5069-L330ERM controller export with tasks, programs, tags, routines and logic.')
    except RecursionError:
        raise Issue('XML structure is too deeply nested.')
    if len(rows)>20000 or sum(len(r['body']) for r in rows)>20_000_000:
        raise Issue('This export exceeds the 20,000-entry graph limit.')
    if len(rev['firmware'])>40 or len(rev['software'])>80 or len(rev['export_date'])>128:
        raise Issue('Unexpected controller metadata lengths.')
    return rev,rows


def receive(raw, password, ticket=None):
    import plc_auto_import as importer
    now=time.monotonic()
    for key,(_,_,expiry) in list(TICKETS.items()):
        if expiry<=now:
            del TICKETS[key]
    if ticket is not None:
        tested=TICKETS.pop(ticket,None)
        if not tested or tested[0]!=sha256(raw).hexdigest():
            raise Issue('Validation expired or the file changed. Validate again.')
    rev,rows=parse_upload(raw)
    rid=rev['revision_id']
    with importer.connect(password) as conn:
        if ticket is None:
            conn.execute('SET TRANSACTION READ ONLY')
            active=conn.execute("""SELECT revision_id FROM plc_program.revisions
                WHERE lower(controller)='testbed' ORDER BY activated_at DESC, revision_id DESC LIMIT 1""").fetchone()
            old=active[0] if active else ''
            seen=conn.execute('SELECT 1 FROM plc_program.revisions WHERE revision_id=%s',(rid,)).fetchone()
            status='already-active' if rid==old else 'archived-not-reactivated' if seen else 'validated'
            token=''
            if not seen:
                # Dry-run with the bundled reference set. Only the graph worker stores edges.
                import graph_model
                try:
                    graph_model.build(rows)
                except (ValueError, RecursionError, KeyError, TypeError, IndexError):
                    raise Issue('Graph preflight failed. Check the program structure and graph size limits.')
                if len(TICKETS)>=32:
                    del TICKETS[next(iter(TICKETS))]
                token=secrets.token_urlsafe(32)
                TICKETS[token]=(rid,old,time.monotonic()+600)
            return dict(status=status,meta=rev,entries=len(rows),ticket=token,base=old)
        try:
            status=importer.save_revision(conn,rev,rows,expected_active=tested[1])
        except importer.StaleRevision:
            raise Issue('The active revision changed. Refresh and validate again.')
    return dict(status=status,revision_id=rid)


class ImportHandler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_POST(self):
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=MAX_UPLOAD or self.path not in ('/validate','/import'):
                raise Issue('Invalid file size or operation.')
            raw=self.rfile.read(n)
            if len(raw)!=n:
                raise Issue('Incomplete upload. Select the file again.')
            token=self.headers.get('X-Validation','') if self.path=='/import' else None
            result=receive(raw,self.server.password,token)
        except Issue as exc:
            result={'problem':str(exc)}
        except Exception:
            result={'problem':'Importer could not complete the operation. Check history and retry validation.'}
        body=json.dumps(result).encode()
        self.send_response(200)
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def serve(password):
    if not SOCKET:
        return
    Path(SOCKET).unlink(missing_ok=True)
    worker=socketserver.UnixStreamServer(SOCKET,ImportHandler)
    os.chmod(SOCKET,0o600)
    worker.password=password
    threading.Thread(target=worker.serve_forever,daemon=True).start()
    return worker


def relay(raw,ticket=None):
    if not SOCKET:
        raise Issue('The program importer is not enabled.')
    conn=HTTPConnection('localhost',timeout=90)
    try:
        conn.sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
        conn.sock.settimeout(90)
        conn.sock.connect(SOCKET)
        conn.request('POST','/validate' if ticket is None else '/import',raw,
                     {'X-Validation':ticket or ''})
        return json.loads(conn.getresponse().read(32768))
    finally:
        conn.close()


async def report(h,p,data):
    offset=data.get('offset',0)
    if type(offset)!=int or not 0<=offset<=1000000:
        raise Issue('Invalid page.')
    if data['action']=='compare':
        try:
            return await p.compare_program_revisions(data.get('old'),data.get('new'),offset)
        except ValueError:
            raise Issue('Select two distinct indexed revisions within the comparison size limit.')
    from graph_model import VERSION
    rows=await h.query("""SELECT r.revision_id,r.controller,r.processor,r.firmware,r.software,
        r.export_date,r.source_name,r.activated_at,r.counts,b.graph_version,b.node_count,b.edge_count,b.warnings
        FROM plc_program.revisions r LEFT JOIN plc_graph.builds b
        ON b.revision_id=r.revision_id AND b.graph_version=%s
        WHERE lower(r.controller)='testbed' ORDER BY r.activated_at DESC,r.revision_id DESC LIMIT 11 OFFSET %s""",
        (VERSION,offset))
    for r in rows:
        r['entries']=sum(r.pop('counts').values())
        r['warnings']=sum((r['warnings'] or {}).values())
    active=rows[0] if rows and not offset else None
    if offset:
        first=await h.query("""SELECT revision_id FROM plc_program.revisions WHERE lower(controller)='testbed'
                             ORDER BY activated_at DESC,revision_id DESC LIMIT 1""")
        active=first[0] if first else None
    rid=active['revision_id'] if active else ''
    progress=read_status(PROGRESS)
    if progress.get('revision')!=rid:
        progress={}
    if progress and time.time()-progress.get('at',0)>180:
        progress={'stage':'delayed'}
    watcher=read_status(Path(SOCKET).with_name('watch.json')) if SOCKET else {}
    return dict(active=rid,revisions=rows[:10],next_offset=offset+10 if len(rows)>10 else None,
                graph_version=VERSION,progress=progress,watch=watcher,
                available=bool(SOCKET and Path(SOCKET).is_socket()),limit=MAX_UPLOAD)
