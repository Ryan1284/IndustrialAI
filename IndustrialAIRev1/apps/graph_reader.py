"""Read-only graph tools for the existing agent."""
from graph_model import VERSION,NOTES,trace,MAX_GRAPH
import re

class KnowledgeGraph:
    def __init__(self,historian,program): self.h=historian; self.p=program
    async def get_graph_status(self)->dict:
        """Report whether the current offline L5X revision has a committed graph, counts and known coverage limitations."""
        rid=(await self.p.active())['revision_id']
        rows=await self.h.query('SELECT * FROM plc_graph.builds WHERE revision_id=%s AND graph_version=%s',(rid,VERSION))
        if not rows:return {'revision_id':rid,'error':'Graph for this revision not ready; inspect graph worker logs and retry. No older revision substituted.'}
        kinds=await self.h.query('SELECT kind,count(*) AS n FROM plc_graph.nodes WHERE revision_id=%s AND graph_version=%s GROUP BY kind ORDER BY kind',(rid,VERSION))
        relations=await self.h.query('SELECT relation,count(*) AS n FROM plc_graph.edges WHERE revision_id=%s AND graph_version=%s GROUP BY relation ORDER BY relation',(rid,VERSION))
        aliases=await self.h.query('''SELECT
             CASE WHEN meta->>'scope' LIKE 'Instance:%%' THEN 'instance'
                  WHEN meta->>'scope' LIKE 'Template:%%' THEN 'template copy'
                  ELSE 'declaration' END AS origin,
             count(*) AS total, count(*) FILTER (WHERE meta->>'resolution'='resolved') AS resolved
             FROM plc_graph.nodes WHERE revision_id=%s AND graph_version=%s
             AND kind='tag' AND meta->>'alias'='true'
             GROUP BY 1 ORDER BY 1''',(rid,VERSION))
        return {**rows[0],'alias_coverage':aliases,'node_kinds':kinds,'relations':relations,'note':NOTES}
    async def trace_tag_graph(self,tag:str,direction:str='downstream',depth:int=6,offset:int=0)->dict:
        """Trace candidate upstream or downstream tag/instruction edges from the current offline revision. Tag can be unqualified or Controller/Tag or Program:Name/Tag; ambiguous names require scope. Depth 1–10 graph edges, offset pages. Not runtime causality."""
        if not isinstance(tag,str) or not 0<len(tag)<=256: raise ValueError('Invalid tag')
        if direction not in ('upstream','downstream'):raise ValueError('direction must be upstream or downstream')
        if type(depth)!=int or not 1<=depth<=10 or type(offset)!=int or not 0<=offset<=MAX_GRAPH:raise ValueError('Invalid depth or offset')
        status=await self.get_graph_status()
        if status.get('error'):return status
        rid=status['revision_id']; params=(rid,VERSION)
        if status['node_count']+status['edge_count']>MAX_GRAPH:raise ValueError('Graph exceeds trace safety limit')
        ns=await self.h.query('SELECT node_id,kind,name,location,body,meta FROM plc_graph.nodes WHERE revision_id=%s AND graph_version=%s',params)
        es=await self.h.query('SELECT source,target,relation FROM plc_graph.edges WHERE revision_id=%s AND graph_version=%s',params)
        if len(ns)!=status['node_count'] or len(es)!=status['edge_count']:raise ValueError('Graph manifest count mismatch')
        nd={n['node_id']:n for n in ns}; ed=[(e['source'],e['target'],e['relation']) for e in es]
        candidates=[n for n in ns if n['kind'] in ('tag','tag_member') and tag.casefold() in (n['name'].casefold(),n['location'].casefold())]
        if len(candidates)!=1:return {'revision_id':rid,'error':'Tag not found or ambiguous; use exact scoped path. Members only exist if indexed as candidates.','candidates':[n['location'] for n in candidates[:20]]}
        if candidates[0]['meta'].get('ambiguous'):
            return {'revision_id':rid,'error':'Conflicting declarations in this scope.'}
        seed=candidates[0]['node_id']; result=trace(nd,ed,seed,direction,depth,24,offset)
        meta = candidates[0]['meta']
        canonical = meta.get('canonical', seed)
        if meta.get('alias'):
            result['alias_resolution'] = meta.get('resolution', 'unknown')
            if canonical != seed:
                result['canonical_target'] = nd[canonical]['location']
        elif canonical != seed:
            result['reference_target'] = nd[canonical]['location']
        # Link current historian catalog by exact known scope conventions, not a live reading or revision assertion.
        catalog=await self.h.query('SELECT tag_name,enabled FROM public.tags ORDER BY tag_name LIMIT 10001')
        lookup={r['tag_name'].casefold():r for r in catalog}
        for n in result['nodes']:
            if n['kind'] in ('tag','tag_member'):
                scope=n['meta']['scope']; name=n['name'] if scope=='Controller' else scope+'.'+n['name'] if scope.startswith('Program:') else None
                n['historian_candidate']=lookup.get(name.casefold()) if name else None
            n['body']=n['body'][:500]
        # Show only address metadata relevant to the seed or instructions on this page.
        page_ids = {n['node_id'] for n in result['nodes']}
        bases = [dict(source=nd[s]['location'],target=nd[t]['location'],relation=rel)
                 for s,t,rel in ed if rel in ('indirect_destination_base','indirect_source_base','dimension_source')
                 and (s in page_ids or t in page_ids)]
        result['address_references'] = sorted(bases,key=lambda x:(x['source'],x['target'],x['relation']))[:12]
        result['address_reference_count'] = len(bases)
        # Unknown operands are visible but not traversed as causal edges.
        related=[dict(location=nd[t]['location'],instruction=nd[t]['name'],code=nd[t]['body'][:300]) for s,t,r in ed if s==canonical and r=='unclassified_reference']
        return {'revision_id':rid,'seed':candidates[0]['location'],'direction':direction,'depth':depth,**result,'unclassified_seed_references':related[:12],'unclassified_seed_count':len(related),'historian_catalog_truncated':len(catalog)>10000,'note':NOTES+' Exact name-based historian links are candidates only.'}
    async def get_graph_routine_links(self,query:str='',offset:int=0)->dict:
        """Retrieve task schedules, program main routines and candidate JSR calls from the current graph. Optional exact substring filter on endpoint path, page by offset."""
        if not isinstance(query,str) or len(query)>256 or type(offset)!=int or not 0<=offset<=MAX_GRAPH:raise ValueError('Invalid query or offset')
        status=await self.get_graph_status()
        if status.get('error'):return status
        rid=status['revision_id']; rows=await self.h.query('''SELECT s.location AS source,t.location AS target,e.relation,s.kind AS source_kind,s.body AS source_code
          FROM plc_graph.edges e JOIN plc_graph.nodes s ON (s.revision_id,s.graph_version,s.node_id)=(e.revision_id,e.graph_version,e.source)
          JOIN plc_graph.nodes t ON (t.revision_id,t.graph_version,t.node_id)=(e.revision_id,e.graph_version,e.target)
          WHERE e.revision_id=%s AND e.graph_version=%s AND e.relation IN ('schedules','main_routine','calls_candidate')
          AND (strpos(lower(s.location),lower(%s))>0 OR strpos(lower(t.location),lower(%s))>0 OR %s='')
          ORDER BY s.location,t.location,e.relation,e.source LIMIT 21 OFFSET %s''',(rid,VERSION,query,query,query,offset))
        return {'revision_id':rid,'links':[{**r,'source_code':r['source_code'][:250]} for r in rows[:20]],'next_offset':offset+20 if len(rows)>20 else None,'note':NOTES+' Calls may be conditional; schedules do not establish runtime execution order.'}

def graph_route(question):
    q=question.strip()
    if re.search(r'\b(?:get_graph_status|knowledge graph status|graph summary|graph statistics)\b',q,re.I):return ('get_graph_status',{})
    if re.search(r'\b(?:get_graph_routine_links|graph routine links|graph task schedules)\b',q,re.I):return ('get_graph_routine_links',{})
    m=re.search(r'\btrace\s+(upstream|downstream)(?:\s+(?:tag )?dependencies)?\s+(?:of|from|for)\s+[`\"]?([A-Za-z_][\w.:/\[\],]*)(?=[`\"\s?.!]|$)',q,re.I)
    if m:
        depth=re.search(r'\bdepth\s*[=:]?\s*(\d+)\b',q,re.I)
        offset=re.search(r'\boffset\s*[=:]?\s*(\d+)\b',q,re.I)
        return ('trace_tag_graph',dict(tag=m.group(2).rstrip('.'),direction=m.group(1).lower(),depth=int(depth.group(1)) if depth else 6,offset=int(offset.group(1)) if offset else 0))
    return None

def render_graph(name,r):
    if r.get('error'):return 'Graph unavailable: '+r['error']+ (' Candidates: '+', '.join(r['candidates']) if r.get('candidates') else '')
    lines=['Knowledge graph — offline revision '+r['revision_id']]
    if name=='get_graph_status':
        lines.append(f"Graph version {r['graph_version']}")
        lines.append(f"Source records: {r['source_entries']}; nodes: {r['node_count']}; edges: {r['edge_count']}")
        lines.extend(f"  {x['kind']}: {x['n']}" for x in r['node_kinds']); lines.extend(f"  {x['relation']}: {x['n']}" for x in r['relations'])
        for row in r.get('alias_coverage',[]):
            lines.append(f"Aliases ({row['origin']}) resolved {row['resolved']} of {row['total']}")
        lines.append('Warning counts include expanded copies. They describe parser coverage, not controller faults.')
        lines.append('Coverage warnings: '+str(r['warnings']))
    elif name=='get_graph_routine_links':
        lines.extend(f"  {e['source']} --{e['relation']}--> {e['target']}" for e in r['links'])
    else:
        lines.append(f"{r['direction']} from {r['seed']}; depth {r['depth']} graph edges; {r['reachable_nodes']} reachable nodes; {r['total_edges']} candidate edges.")
        if 'alias_resolution' in r:
            lines.append('Alias ' + r['alias_resolution'] + ' ' + r.get('canonical_target', ''))
        if 'reference_target' in r:
            lines.append('InOut reference to ' + r['reference_target'])
        nd={n['node_id']:n for n in r['nodes']}
        def label(k):
            n=nd[k];return n['location']+(' ['+n['body']+']' if n['kind']=='instruction' else '')
        lines.extend(f"  {label(e['source'])} --{e['relation']}--> {label(e['target'])}" for e in r['edges'])
        for item in r.get('address_references',[]):
            lines.append(f"  Address metadata only: {item['source']} --{item['relation']}--> {item['target']}")
        if r.get('address_reference_count',0)>12:
            lines.append('Showing the first 12 address references on this page.')
        if not r['edges']:lines.append('No classified edges found in this direction; not proof of no dependencies.')
        lines.extend('  Unclassified reference: '+e['location']+' '+e['code'] for e in r['unclassified_seed_references'])
        lines.append('Historian name matches on this page: '+', '.join(n['historian_candidate']['tag_name'] for n in r['nodes'] if n.get('historian_candidate')))
    if r.get('next_offset') is not None:lines.append('More results: next_offset='+str(r['next_offset']))
    lines.append(r['note']);return '\n'.join(lines)
