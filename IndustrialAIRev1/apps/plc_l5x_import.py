#!/usr/bin/env python3
"""Offline L5X index builder. Generates a SQL file for administrator review/import.
No PLC connections, no credentials, no SQL execution. Python standard library only.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET
from collections import Counter

DDL = '''\\set ON_ERROR_STOP on
BEGIN;
DO $$ BEGIN
  IF current_database() <> 'plc_historian' THEN
    RAISE EXCEPTION 'Run this import in plc_historian';
  END IF;
END $$;
CREATE SCHEMA IF NOT EXISTS plc_program AUTHORIZATION postgres;
REVOKE ALL ON SCHEMA plc_program FROM PUBLIC, plc_memory, plc_collector;
CREATE TABLE IF NOT EXISTS plc_program.revisions (
  revision_id text PRIMARY KEY CHECK (length(revision_id)=64),
  source_name text NOT NULL,
  controller text NOT NULL,
  processor text NOT NULL,
  firmware text NOT NULL,
  software text NOT NULL,
  export_date text NOT NULL,
  imported_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  activated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  counts jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS plc_program.entries (
  revision_id text NOT NULL REFERENCES plc_program.revisions(revision_id),
  entry_id integer NOT NULL,
  kind text NOT NULL,
  section text NOT NULL,
  location text NOT NULL,
  name text NOT NULL,
  body text NOT NULL,
  PRIMARY KEY (revision_id,entry_id)
);
CREATE INDEX IF NOT EXISTS program_section_idx ON plc_program.entries(revision_id,section,entry_id);
REVOKE ALL ON ALL TABLES IN SCHEMA plc_program FROM PUBLIC, plc_ai, plc_memory, plc_collector;
GRANT USAGE ON SCHEMA plc_program TO plc_ai;
GRANT SELECT ON plc_program.revisions, plc_program.entries TO plc_ai;
'''

def txt(e, path):
    return (e.findtext(path) or '').strip()

def attrs(e, omit=()):
    return ' '.join(f'{k}={v}' for k,v in e.attrib.items() if k not in omit)

def xml(e):
    return ET.tostring(e, encoding='unicode').strip()

def parse(path):
    raw = Path(path).read_bytes()
    if len(raw)>100_000_000:
        raise ValueError('Export exceeds 100 MB import limit')
    source = raw.decode('utf-8-sig')
    if re.search(r'<!\s*(?:DOCTYPE|ENTITY)\b', source, re.I):
        raise ValueError('DTD/entities not accepted')
    root = ET.fromstring(source)
    c = root.find('Controller')
    if root.tag != 'RSLogix5000Content' or root.get('TargetType')!='Controller' or c is None or len(root.findall('Controller'))!=1:
        raise ValueError('Expected full controller L5X export')
    entries=[]
    def add(kind,section,location,name,body):
        entries.append(dict(entry_id=len(entries)+1,kind=kind,section=section,location=location,name=name,body=body))
    def tag(t,scope,kind='tag'):
        n=t.get('Name',''); section=scope+'/Tags'
        # Do not import tag data values, which may contain runtime process data or secrets.
        body=attrs(t)+'\n'+txt(t,'Description')
        add(kind,section,scope+'/'+n,n,body.strip())
    def routine(r,scope):
        n=r.get('Name',''); section=scope+'/'+n; typ=r.get('Type','')
        add('routine',section,section,n,attrs(r)+'\n'+txt(r,'Description'))
        for i,x in enumerate(r.findall('RLLContent/Rung')):
            loc=section+'/rung '+x.get('Number',str(i))
            add('rung',section,loc,n,txt(x,'Text')+'\n'+txt(x,'Comment'))
        for i,x in enumerate(r.findall('STContent/Line')):
            loc=section+'/line '+x.get('Number',str(i))
            add('st_line',section,loc,n, (x.text or '').strip('\r\n'))
        for i,sheet in enumerate(r.findall('FBDContent/Sheet')):
            loc=section+'/sheet '+sheet.get('Number',str(i+1))
            add('fbd_sheet',section,loc,n,attrs(sheet))
            for j,element in enumerate(sheet):
                add('fbd_element',section,loc+'/'+element.tag+' '+str(j),n,xml(element))
        # Preserve other routine types as raw XML for inspection, not interpreted semantics.
        for content in r:
            if content.tag not in ('RLLContent','STContent','FBDContent','Description'):
                add('routine_xml',section,section+'/'+content.tag,n,xml(content))
    for t in c.findall('Tags/Tag'): tag(t,'Controller')
    for p in c.findall('Programs/Program'):
        n=p.get('Name',''); scope='Program:'+n
        add('program','Programs',scope,n,attrs(p)+'\n'+txt(p,'Description'))
        for t in p.findall('Tags/Tag'): tag(t,scope)
        for r in p.findall('Routines/Routine'): routine(r,scope)
    for t in c.findall('Tasks/Task'):
        n=t.get('Name',''); scheduled=[x.get('Name','') for x in t.findall('ScheduledPrograms/ScheduledProgram')]
        add('task','Tasks','Task:'+n,n,attrs(t)+'\nScheduled programs: '+', '.join(scheduled))
    for d in c.findall('DataTypes/DataType'):
        n=d.get('Name',''); scope='UDT:'+n
        add('udt',scope,scope,n,attrs(d)+'\n'+txt(d,'Description'))
        for m in d.findall('Members/Member'):
            mn=m.get('Name',''); add('udt_member',scope,scope+'/'+mn,mn,attrs(m)+'\n'+txt(m,'Description'))
    for a in c.findall('AddOnInstructionDefinitions/AddOnInstructionDefinition'):
        n=a.get('Name',''); scope='AOI:'+n
        add('aoi',scope,scope,n,attrs(a,('CreatedBy','EditedBy'))+'\n'+txt(a,'Description')+'\n'+txt(a,'RevisionNote'))
        for p in a.findall('Parameters/Parameter'):
            pn=p.get('Name',''); add('aoi_parameter',scope+'/Parameters',scope+'/'+pn,pn,attrs(p)+'\n'+txt(p,'Description'))
        for t in a.findall('LocalTags/LocalTag'): tag(t,scope,'aoi_local_tag')
        for r in a.findall('Routines/Routine'): routine(r,scope)
    for m in c.findall('Modules/Module'):
        n=m.get('Name',''); add('module','Modules','Module:'+n,n,attrs(m)+'\n'+txt(m,'Description'))
    rev=dict(revision_id=hashlib.sha256(raw).hexdigest(),source_name=Path(path).name,controller=c.get('Name',''),processor=c.get('ProcessorType',''),firmware=c.get('MajorRev','')+'.'+c.get('MinorRev',''),software=root.get('SoftwareRevision',''),export_date=root.get('ExportDate',''),counts=dict(Counter(x['kind'] for x in entries)))
    return rev,entries

def json_expr(obj):
    # Hex encoding avoids SQL quoting and psql metacommand injection from arbitrary XML text.
    hexval=json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode('utf-8').hex()
    return "convert_from(decode('"+hexval+"','hex'),'UTF8')::jsonb"

def build_sql(rev,entries):
    yield DDL
    yield '''INSERT INTO plc_program.revisions (revision_id,source_name,controller,processor,firmware,software,export_date,counts)
SELECT revision_id,source_name,controller,processor,firmware,software,export_date,counts
FROM jsonb_to_record('''+json_expr(rev)+''') AS r(revision_id text,source_name text,controller text,processor text,firmware text,software text,export_date text,counts jsonb)
WHERE true
ON CONFLICT (revision_id) DO UPDATE SET activated_at=clock_timestamp();\n'''
    for start in range(0,len(entries),100):
        batch=[dict(x,revision_id=rev['revision_id']) for x in entries[start:start+100]]
        yield '''INSERT INTO plc_program.entries (revision_id,entry_id,kind,section,location,name,body)
SELECT revision_id,entry_id,kind,section,location,name,body
FROM jsonb_to_recordset('''+json_expr(batch)+''') AS r(revision_id text,entry_id integer,kind text,section text,location text,name text,body text)
WHERE true
ON CONFLICT (revision_id,entry_id) DO NOTHING;\n'''
    yield 'COMMIT;\n'

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('l5x'); p.add_argument('output'); args=p.parse_args()
    rev,entries=parse(args.l5x)
    if Path(args.l5x).resolve()==Path(args.output).resolve(): raise ValueError('Output must differ from input')
    with open(args.output,'w',encoding='utf-8',newline='\n') as f:
        f.writelines(build_sql(rev,entries))
    print(json.dumps(rev,indent=2)); print(f'Indexed {len(entries)} entries. SQL written to {args.output}')

if __name__=='__main__': main()
