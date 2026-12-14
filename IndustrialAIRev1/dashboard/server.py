"""Local IndustrialAI dashboard. Only fixed read operations are exposed."""
import asyncio
import json
import os
import re
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
STATIC = {'/program.js': ('program.js','text/javascript'),'/': ('index.html', 'text/html'), '/style.css': ('style.css', 'text/css'),
          '/ui.js': ('ui.js', 'text/javascript')}
LIMIT = threading.BoundedSemaphore(3)
CHAT = threading.Lock()
SESSIONS = None


def settings(c):
    # Packaged source, not a direct observation of the separate collector process.
    endpoint = urlsplit(c.PLC_URL)
    if endpoint.scheme != 'opc.tcp' or endpoint.username is not None or endpoint.password is not None:
        raise ValueError('Unsupported endpoint')
    return dict(controller=c.CONTROLLER, host=endpoint.hostname, port=endpoint.port or 4840,
                namespace=c.PLC_NAMESPACE, poll=int(c.POLL_INTERVAL*1000),
                discovery=c.DISCOVERY_INTERVAL, catalog=c.REFRESH_INTERVAL,
                maxTags=c.MAX_ACTIVE_TAGS, batch=c.READ_BATCH, queue=c.QUEUE_CYCLES,
                flush=c.FLUSH_INTERVAL, retry=c.RETRY_INTERVAL, write=c.MAX_WRITE_CYCLES,
                retention=None)


async def snapshot(h, p, graph, minutes, collector):
    import agent
    agent.TURN_END.set(datetime.now(timezone.utc)-timedelta(seconds=10))
    cfg = settings(collector)
    management=None
    if os.environ.get('INDUSTRIAL_CONFIG'):
        import manage,site_config as site
        management=manage.info(site.defaults(collector))
        cfg.update(management['active'])
    try:
        health = await h.get_collection_health(minutes)
    except ValueError:
        if management is None:
            raise
        health = await h.get_collection_health_unrated(minutes)
    status = await graph.get_graph_status()
    try:
        rows = await h.query("""SELECT extract(epoch FROM (config->>'drop_after')::interval)/3600 AS hours
            FROM timescaledb_information.jobs WHERE proc_name='policy_retention'
            AND hypertable_schema='public' AND hypertable_name='tag_history' AND scheduled""")
        if len(rows)==1 and rows[0]['hours'] is not None:
            cfg['retention'] = float(rows[0]['hours'])
    except Exception:
        pass  # Do not elevate privileges to discover a retention policy.
    return dict(management=management,config=cfg,health=health,revision=p.pinned['revision_id'][:12],
                graph={k:status.get(k) for k in ('graph_version','node_count','edge_count')},
                model=agent.MODEL,context=agent.CONTEXT)


async def query(data):
    global SESSIONS
    import agent
    if data['action']=='forget':
        if SESSIONS is not None:
            SESSIONS.items.pop(data['conversation'],None)
        return dict(cleared=True)
    import collector
    h = agent.Historian(Path('/run/secrets/plc_ai').read_text().strip())
    if await h.query("SELECT current_user AS role, current_setting('transaction_read_only') AS ro") != [
            {'role':'plc_ai','ro':'on'}]:
        raise RuntimeError('Read-only role required')
    if data['action'] in ('programs','compare'):
        import program_portal as portal
        try:
            return await portal.report(h,agent.ProgramIndex43(h),data)
        except portal.Issue as exc:
            return {'problem':str(exc)}
    if data['action'] not in ('ask','snapshot'):
        import manage, site_config
        try:
            return await manage.handle(data,h,site_config.defaults(collector))
        except site_config.Invalid as exc:
            return {'problem':str(exc)}
    p = agent.ProgramIndex43(h)
    try:
        p.pinned = await p.active()
    except ValueError:
        if data['action']!='snapshot':
            raise
        p.pinned={'revision_id':''}
    graph = agent.KnowledgeGraph(h,p)
    if data['action']=='snapshot':
        return await snapshot(h,p,graph,data['minutes'],collector)
    # Initialize only on the serialized chat path. Legacy preview images
    # can still serve snapshots without exposing an unguarded answer path.
    if not hasattr(agent,'dialogue'):
        return dict(answer='Conversation requires the current managed dashboard image.',state='partial',tools=[])
    if SESSIONS is None:
        SESSIONS=agent.dialogue.Sessions()
    lib = agent.InstructionLibrary(h)
    diag = agent.MathDiagnostic(h,p,lib)
    tools = {fn.__name__:fn for fn in (
        h.list_tags,h.search_tags,h.get_current_value,h.get_current_values,h.get_tag_statistics,
        h.get_tag_history,h.get_tag_trend,h.correlate_tags,h.verify_relationship,h.get_collection_health,
        p.list_program_revisions,p.compare_program_revisions,p.get_tag_dependencies,p.get_program_info,
        p.get_execution_order,p.list_program_sections,p.find_program_references,p.search_program,
        p.get_program_section,p.get_program_entry,p.get_tag_scope,p.search_indexed_logic,p.list_pid_loops,p.analyze_pid_history,lib.get_instruction_semantics,diag.investigate_math_diagnostic,
        graph.get_graph_status,graph.trace_tag_graph,graph.get_graph_routine_links)}
    ai = agent.ollama.AsyncClient(host=agent.OLLAMA_URL)
    rid=p.pinned['revision_id']
    previous=data.get('conversation')
    token,turns,notice=SESSIONS.open(previous,rid)
    if notice and (agent.dialogue.PRONOUN.search(data['question']) or agent.dialogue.RETRY.fullmatch(data['question'])):
        answer,state,records='Please name the tag, routine or instruction again.','partial',[]
    else:
        answer,state,records=await agent.ask_ai(ai,tools,data['question'],{},turns)
    if notice:
        SESSIONS.items.pop(previous,None)
    SESSIONS.save(token,rid,turns)
    return dict(answer=answer,state=state,conversation=token,notice=notice,revision=rid[:12],
                tools=[r['tool'] for r in records])


def valid(data):
    if not isinstance(data,dict):
        return False
    if data.get('action') in ('programs','compare'):
        return True
    if data.get('action')=='snapshot':
        n=data.get('minutes')
        return set(data)=={'action','minutes'} and type(n) is int and 1<=n<=30
    if data.get('action') in ('setup','unlock','lock','test','apply','profile','retention'):
        return True
    if 'conversation' in data and (not isinstance(data['conversation'],str)
                                   or not re.fullmatch(r'[0-9a-f]{48}',data['conversation'])):
        return False
    if data.get('action')=='forget':
        return set(data)=={'action','conversation'}
    q=data.get('question')
    return (set(data)-{'conversation'}=={'action','question'} and data['action']=='ask' and isinstance(q,str)
            and 0<len(q.strip())<=4000 and not q.strip().startswith('/'))


class UI(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def send(self,code,body=b'',mime='text/plain'):
        self.send_response(code)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'")
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        return re.fullmatch(r'(127\.0\.0\.1|localhost)(:\d{1,5})?',self.headers.get('Host',''))

    def do_GET(self):
        if not self.local():
            return self.send(403)
        if self.path=='/health':
            return self.send(200,b'ok')
        if self.path not in STATIC:
            return self.send(404)
        name,mime=STATIC[self.path]
        self.send(200,(ROOT/name).read_bytes(),mime)

    def upload(self):
        import program_portal as portal
        import manage
        if self.headers.get_content_type()!='application/octet-stream':
            return self.send(415)
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=portal.MAX_UPLOAD:
                return self.send(413)
            token=self.headers.get('X-Validation','') if self.path=='/import' else None
            if token is not None and (not re.fullmatch('[A-Za-z0-9_-]{43}',token)
                                      or self.headers.get('X-Confirm')!='import'):
                return self.send(400)
            if not manage.authorized(self.headers.get('X-Session','')):
                return self.send(403)
        except ValueError:
            return self.send(400)
        if not LIMIT.acquire(False):
            return self.send(429)
        try:
            self.connection.settimeout(45)
            raw=self.rfile.read(size)
            if len(raw)!=size:
                return self.send(400)
            result=portal.relay(raw,token)
        except Exception:
            return self.send(503)
        finally:
            LIMIT.release()
        self.send(200,json.dumps(result).encode(),'application/json')

    def do_POST(self):
        if (not self.local() or self.path not in ('/api','/validate','/import') or self.headers.get('Origin')!='http://'+self.headers['Host']
                or self.headers.get('X-IndustrialAI')!='1'):
            return self.send(403)
        if self.path!='/api':
            return self.upload()
        if self.headers.get_content_type()!='application/json':
            return self.send(415)
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 1<=size<=20000:
                return self.send(413)
            data=json.loads(self.rfile.read(size))
            if not valid(data):
                return self.send(400)
        except (ValueError,UnicodeError):
            return self.send(400)
        if not LIMIT.acquire(False):
            return self.send(429)
        chat=data['action'] in ('ask','forget')
        if chat and not CHAT.acquire(False):
            LIMIT.release()
            return self.send(429)
        try:
            import agent
            result=asyncio.run(asyncio.wait_for(query(data),timeout=180 if chat else 35))
            payload=agent.json_text(result).encode()
        except Exception:
            return self.send(503)
        finally:
            if chat:
                CHAT.release()
            LIMIT.release()
        self.send(200,payload,'application/json')


if __name__=='__main__':
    # The agent's CLI prints tool arguments and evidence. Never emit those to container logs.
    import sys
    sys.stdout=open(os.devnull,'w')
    ThreadingHTTPServer(('0.0.0.0',8765),UI).serve_forever()
