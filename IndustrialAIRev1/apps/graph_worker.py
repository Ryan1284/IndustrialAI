"""Build graphs for imported revisions, never connect to the PLC or historian data."""
import time
import program_portal as portal
from pathlib import Path
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from graph_model import build,VERSION,MAX_ENTRIES

SETTINGS=dict(host='database',port=5432,dbname='plc_historian',user='plc_graph_writer',connect_timeout=5,row_factory=dict_row,options='-c statement_timeout=60000 -c lock_timeout=5000')

def verify(conn):
    row=conn.execute("""SELECT current_user AS username,
      has_table_privilege(current_user,'plc_graph.nodes','INSERT') AS graph_write,
      EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
      WHERE c.relkind IN ('r','p') AND (n.nspname IN ('ai_memory','plc_program','plc_knowledge') OR (n.nspname='public' AND c.relname IN ('tags','tag_current','tag_history')))
      AND has_table_privilege(current_user,c.oid,'INSERT,UPDATE,DELETE,TRUNCATE')) AS forbidden_write""").fetchone()
    if row != dict(username='plc_graph_writer',graph_write=True,forbidden_write=False): raise RuntimeError('Unexpected graph writer privileges')

def once(password):
    progress={}
    try:
        return build_once(password,progress)
    except Exception:
        if progress:
            portal.publish(portal.PROGRESS,revision=progress['revision'],stage='failed')
        raise


def build_once(password,progress):
    with psycopg.connect(**SETTINGS,password=password) as conn:
        verify(conn)
        if not conn.execute('SELECT pg_try_advisory_xact_lock(5069,4401) AS locked').fetchone()['locked']: return False
        # Limit the first V4.5 rollout to the active revision. No implicit backfill.
        rev=conn.execute('''WITH active AS (
            SELECT revision_id,counts FROM plc_program.revisions WHERE lower(controller)='testbed'
            ORDER BY activated_at DESC, revision_id DESC LIMIT 1)
          SELECT * FROM active r WHERE NOT EXISTS (
            SELECT 1 FROM plc_graph.builds b WHERE b.revision_id=r.revision_id AND b.graph_version=%s)
          ''',(VERSION,)).fetchone()
        if not rev:return False
        rid=rev['revision_id']
        progress['revision']=rid
        def stage(label):
            portal.publish(portal.PROGRESS,revision=rid,stage=label)
        stage('reading')
        rows=conn.execute('SELECT entry_id,kind,section,location,name,body FROM plc_program.entries WHERE revision_id=%s ORDER BY entry_id LIMIT %s',(rid,MAX_ENTRIES+1)).fetchall()
        if len(rows)!=sum(rev['counts'].values()): raise RuntimeError('Source entry count differs from revision manifest')
        sem=[r['instruction'] for r in conn.execute('SELECT instruction FROM plc_knowledge.instruction_semantics')]
        stage('analyzing')
        nodes,edges,warnings=build(rows,sem)
        stage('writing')
        conn.execute('INSERT INTO plc_graph.builds(revision_id,graph_version,source_entries,node_count,edge_count,warnings) VALUES (%s,%s,%s,%s,%s,%s)',(rid,VERSION,len(rows),len(nodes),len(edges),Jsonb(warnings)))
        with conn.cursor() as cur:
            cur.executemany('INSERT INTO plc_graph.nodes(revision_id,graph_version,node_id,kind,name,location,body,meta) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)',[(rid,VERSION,n['node_id'],n['kind'],n['name'],n['location'],n['body'],Jsonb(n['meta'])) for n in nodes])
            cur.executemany('INSERT INTO plc_graph.edges(revision_id,graph_version,source,target,relation) VALUES (%s,%s,%s,%s,%s)',[(rid,VERSION,*e) for e in edges])
        stage('verifying')
        counts = conn.execute('''SELECT
          (SELECT count(*) FROM plc_graph.nodes WHERE revision_id=%s AND graph_version=%s) AS n,
          (SELECT count(*) FROM plc_graph.edges WHERE revision_id=%s AND graph_version=%s) AS e''',
          (rid,VERSION,rid,VERSION)).fetchone()
        if (counts['n'],counts['e']) != (len(nodes),len(edges)):
            raise RuntimeError('Stored graph differs from manifest')
    stage('committed')
    print(f'[GRAPH] Committed version={VERSION} revision={rid[:12]} source_entries={len(rows)} nodes={len(nodes)} edges={len(edges)} warnings={sum(warnings.values())}',flush=True)
    return True

def main():
    pw=Path('/run/secrets/plc_graph_writer').read_text().strip()
    print('[GRAPH] Worker started; checking for imported revisions every 30 seconds when idle.',flush=True)
    while True:
        try:
            if once(pw): continue
        except Exception as exc:
            print(f'[GRAPH ERROR] {type(exc).__name__}: {str(exc)[:300]}',flush=True)
        time.sleep(30)
if __name__=='__main__': main()
