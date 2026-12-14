"""One-time installer for a new, isolated cluster. No upgrade mode."""
from pathlib import Path
import json, psycopg
from psycopg import sql
from psycopg.types.json import Jsonb
root=Path(__file__).parent
def secret(n):
    v=(Path('/run/secrets')/n).read_text().strip()
    if len(v)<40: raise ValueError('Incomplete secret')
    return v
roles='plc_ai plc_collector plc_graph_writer plc_program_importer plc_memory'.split()
def main():
    opts=dict(host='database',user='postgres',password=secret('postgres_password'),connect_timeout=8)
    keys={k:secret(k) for k in roles}
    refs=json.loads((root/'references.json').read_text(encoding='utf8'))
    if len(refs)!=9: raise ValueError()
    with psycopg.connect(**opts,dbname='postgres',autocommit=True) as c:
        if c.execute("SELECT 1 FROM pg_database WHERE NOT datistemplate AND datname <> 'postgres'").fetchone() or c.execute("SELECT 1 FROM pg_roles WHERE rolname=ANY(%s)",(roles,)).fetchone():
            print('Existing databases or application roles detected. Fresh installation required.')
            raise SystemExit(2)
        c.execute('CREATE DATABASE plc_historian')
    with psycopg.connect(**opts,dbname='plc_historian') as c:
        q=c.execute
        q("CREATE EXTENSION IF NOT EXISTS timescaledb")
        q("CREATE EXTENSION IF NOT EXISTS timescaledb_toolkit")
        q("SET LOCAL log_min_error_statement='panic'")
        q("SET LOCAL log_statement='none'")
        for role,key in keys.items():
            q(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(role),sql.Literal(key)))
        q("""REVOKE ALL ON DATABASE plc_historian FROM PUBLIC;
        GRANT CONNECT ON DATABASE plc_historian TO plc_ai,plc_memory,plc_collector,plc_program_importer,plc_graph_writer;
        REVOKE CREATE ON SCHEMA public FROM PUBLIC;
        ALTER ROLE plc_ai SET default_transaction_read_only=on;
        CREATE SCHEMA plc_graph;
        CREATE SCHEMA plc_knowledge;
        CREATE SCHEMA ai_memory;
        CREATE TABLE public.tags(tag_id serial PRIMARY KEY,tag_name text UNIQUE NOT NULL,node_id text UNIQUE NOT NULL,description text,engineering_units text,enabled boolean NOT NULL DEFAULT true);
        CREATE TABLE public.tag_current(tag_id integer PRIMARY KEY REFERENCES public.tags,collected_at timestamptz NOT NULL,source_timestamp timestamptz,value double precision,quality text NOT NULL);
        CREATE TABLE public.tag_history(tag_id integer REFERENCES public.tags,collected_at timestamptz NOT NULL,source_timestamp timestamptz,value double precision,quality text NOT NULL,PRIMARY KEY(tag_id,collected_at));
        SELECT create_hypertable('public.tag_history','collected_at',chunk_time_interval=>interval '1 hour');
        SELECT add_retention_policy('public.tag_history',interval '48 hours');
        CREATE TABLE plc_knowledge.instruction_semantics(instruction text PRIMARY KEY,summary text,members jsonb,source_url text,source_version text);
        CREATE TABLE ai_memory.turns(turn_id uuid PRIMARY KEY,conversation text,created_at timestamptz DEFAULT clock_timestamp(),question text,answer text,status text,model text,evidence jsonb);
        CREATE TABLE ai_memory.notes(note_id uuid PRIMARY KEY,created_at timestamptz DEFAULT clock_timestamp(),kind text,body text);
        GRANT SELECT ON public.tags,public.tag_history,public.tag_current TO plc_ai;
        GRANT SELECT,INSERT ON public.tags,public.tag_history,public.tag_current TO plc_collector;
        GRANT UPDATE ON public.tag_current TO plc_collector;
        GRANT USAGE ON SEQUENCE public.tags_tag_id_seq TO plc_collector;
        GRANT USAGE ON SCHEMA ai_memory TO plc_memory;
        GRANT SELECT,INSERT ON ALL TABLES IN SCHEMA ai_memory TO plc_memory;""")
        for f in ['program.sql','graph.sql']: q((root/f).read_text())
        for row in refs:
            row['members']=Jsonb(row['members'])
            q('INSERT INTO plc_knowledge.instruction_semantics VALUES (%(instruction)s,%(summary)s,%(members)s,%(source_url)s,%(source_version)s)',row)
    print('New historian initialized. Application roles and reference data installed.')
if __name__=='__main__':
    try: main()
    except Exception as e:
        print('Setup stopped:',type(e).__name__,getattr(e,'sqlstate',None),'Preserve the installation for review.')
        raise SystemExit(1) from None
