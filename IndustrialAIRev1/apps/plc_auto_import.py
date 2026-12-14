#!/usr/bin/env python3
"""One-shot offline TestBed L5X importer. No PLC access, no AI credentials, no DDL."""
import argparse
import getpass
import json
import os
from pathlib import Path
import sys
import tempfile
from plc_l5x_import import parse

HOME = Path(__file__).resolve().parent
SECRET = HOME / 'importer.password'
SETTINGS = dict(host='database', port=5432, dbname='plc_historian',
                user='plc_program_importer', connect_timeout=8,
                application_name='plc-auto-import')
MAX_BYTES = 100_000_000


def load_export(path):
    path = Path(path)
    if not path.is_file() or not 0 < path.stat().st_size <= MAX_BYTES:
        raise ValueError('Missing, empty or oversized L5X (100 MB limit)')
    rev, entries = parse(path)
    if rev['controller'].casefold() != 'testbed' or rev['processor'] != '5069-L330ERM':
        raise ValueError('Expected full TestBed / 5069-L330ERM controller export')
    kinds = rev['counts']
    if not all(kinds.get(k, 0) for k in ('task', 'program', 'routine', 'tag')):
        raise ValueError('Export lacks required full-controller sections')
    if not any(kinds.get(k, 0) for k in ('rung', 'st_line', 'fbd_element', 'routine_xml')):
        raise ValueError('Export has no indexed executable logic')
    return rev, entries


def connect(password):
    import psycopg
    return psycopg.connect(**SETTINGS, password=password)


def verify_permissions(conn):
    row = conn.execute("""SELECT current_user,
      has_table_privilege(current_user,'plc_program.revisions','SELECT') AND
      has_table_privilege(current_user,'plc_program.revisions','INSERT') AND
      has_table_privilege(current_user,'plc_program.entries','SELECT') AND
      has_table_privilege(current_user,'plc_program.entries','INSERT'),
      has_table_privilege(current_user,'plc_program.revisions','UPDATE,DELETE,TRUNCATE') OR
      has_table_privilege(current_user,'plc_program.entries','UPDATE,DELETE,TRUNCATE'),
      EXISTS (SELECT FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
       WHERE c.relkind IN ('r','p') AND (n.nspname='ai_memory' OR (n.nspname='public' AND c.relname IN ('tags','tag_current','tag_history')))
       AND has_table_privilege(current_user,c.oid,'INSERT,UPDATE,DELETE,TRUNCATE'))""").fetchone()
    if row != ('plc_program_importer', True, False, False):
        raise RuntimeError('Unexpected importer permissions; aborting')


def configure():
    password = getpass.getpass('New plc_program_importer database password: ')
    if not password or '\n' in password or '\r' in password:
        raise ValueError('Password must be nonempty and single-line')
    with connect(password) as conn:
        verify_permissions(conn)
    fd, temp = tempfile.mkstemp(prefix='.importer-', dir=HOME)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(password)
        os.chmod(temp, 0o600)
        os.replace(temp, SECRET)
    finally:
        if os.path.exists(temp): os.unlink(temp)
    print('Importer connection and permissions verified. Password saved in WSL with mode 0600.')


class StaleRevision(RuntimeError):
    pass


def save_revision(conn, rev, entries, expected_active=None):
    # Connection context manages the transaction. Nothing commits if any validation fails.
    verify_permissions(conn)
    conn.execute("SET LOCAL lock_timeout = '10s'")
    if not conn.execute('SELECT pg_try_advisory_xact_lock(5069, 4840)').fetchone()[0]:
        raise RuntimeError('Another automatic import is in progress')
    rid = rev['revision_id']
    existing = conn.execute('SELECT revision_id FROM plc_program.revisions WHERE revision_id=%s', (rid,)).fetchone()
    active = conn.execute("""SELECT revision_id FROM plc_program.revisions WHERE lower(controller)='testbed'
        ORDER BY activated_at DESC, revision_id DESC LIMIT 1""").fetchone()
    if expected_active is not None and expected_active != (active[0] if active else ''):
        raise StaleRevision('Active revision changed')
    if existing:
        if conn.execute('SELECT count(*) FROM plc_program.entries WHERE revision_id=%s', (rid,)).fetchone()[0] != len(entries):
            raise RuntimeError('Existing revision entry count differs; manual review required')
        status = 'already-active' if active and active[0] == rid else 'archived-not-reactivated'
        return status
    conn.execute('''INSERT INTO plc_program.revisions
        (revision_id,source_name,controller,processor,firmware,software,export_date,counts)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s::jsonb)''',
        tuple(rev[k] for k in ('revision_id','source_name','controller','processor','firmware','software','export_date')) + (json.dumps(rev['counts']),))
    with conn.cursor() as cur:
        cur.executemany('''INSERT INTO plc_program.entries
          (revision_id,entry_id,kind,section,location,name,body) VALUES (%s,%s,%s,%s,%s,%s,%s)''',
          [(rid, *(e[k] for k in ('entry_id','kind','section','location','name','body'))) for e in entries])
    if conn.execute('SELECT count(*) FROM plc_program.entries WHERE revision_id=%s',(rid,)).fetchone()[0] != len(entries):
        raise RuntimeError('Entry count validation failed; rolling back')
    latest = conn.execute("""SELECT revision_id FROM plc_program.revisions WHERE lower(controller)='testbed'
        ORDER BY activated_at DESC, revision_id DESC LIMIT 1""").fetchone()
    if not latest or latest[0] != rid:
        raise RuntimeError('New revision did not become active; rolling back')
    return 'imported'


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('l5x',nargs='?'); p.add_argument('--configure',action='store_true'); p.add_argument('--validate',action='store_true')
    a=p.parse_args()
    if a.configure:
        if a.l5x or a.validate: p.error('--configure must be used alone')
        configure(); return
    if not a.l5x: p.error('L5X path required')
    rev, entries = load_export(a.l5x)
    if a.validate:
        print(json.dumps({'status':'validated','revision':rev['revision_id'],'entries':len(entries),'counts':rev['counts']})); return
    if SECRET.stat().st_mode & 0o077:
        raise PermissionError('Importer password must have permissions 0600')
    with connect(SECRET.read_text(encoding='utf-8')) as conn:
        status=save_revision(conn,rev,entries)
    print(json.dumps({'status':status,'revision':rev['revision_id'],'entries':len(entries),'controller':rev['controller']}))

if __name__=='__main__':
    try: main()
    except Exception as exc:
        # No connection settings/password or XML contents printed intentionally.
        print(f'Import failed ({type(exc).__name__}): {str(exc)[:350]}',file=sys.stderr)
        sys.exit(1)
