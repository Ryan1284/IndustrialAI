"""Conservative, revision-scoped Logix graph builder. No database or PLC access."""
import re
from collections import Counter, defaultdict, deque
from graph_process import pide, fbd
from instruction_library import GRAPH_V4_NAMES
from graph_instructions import fixed_range, LAYOUTS, RESET, describe
from graph_ladder import link_guards
from graph_aoi import prepare_instances
from graph_symbols import Symbols, REF, SIMPLE, IDENT
VERSION = 4
MAX_ENTRIES=20000
MAX_GRAPH=150000
QUOTED=re.compile(r'"(?:\$"|[^"\n])*"|\'(?:\$\'|[^\'\n])*\'')
EXPRESSION_WORDS = set('AND OR XOR NOT MOD TRUE FALSE'.split())
RADIX = re.compile(r'\b(?:2#[01_]+|8#[0-7_]+|16#[A-Fa-f0-9_]+)\b')
ST_DEST = re.compile(r'(' + IDENT + r'(?:\.(?:' + IDENT + r'|\d+)|\[[^\[\];]+\])*)\s*:=\s*([^;]+);')
WRITE={'MOVE':1,'MOV':1,'MUL':2,'ADD':2,'SUB':2,'DIV':2,'MOD':2,'CPT':0,'OTE':0,'OTL':0,'OTU':0,'CLR':0}
COND={'XIC','XIO','EQ','EQU','NE','NEQ','LT','LES','LE','LEQ','GT','GRT','GE','GEQ','LIM','LIMIT','CMP'}
STATE={'TON','TOF','RTO','CTU','CTD','RES'}
TIMER={'TON','TOF','RTO'}
COUNTER={'CTU','CTD'}
NOTES = ('Offline indexed source. Guards and dependencies are candidates, never execution evidence. Unsupported branches fall back to same-rung guards. Jumps and scan order are unmodeled. '
         'Only bounded compatible array ranges are expanded. BTD is word-level. PID/PIDE and FIFO effects are partial. ST supports simple assignments, selected calls and single-line IF headers. Loops and multiline expressions are unmodeled. Dynamic addresses, module I/O, unsupported FBD pins, external writes, '
         'unsupported types and shared or unsupported AOI calls can leave gaps. See coverage warnings.')


def invocations(code, spans=None):
    # Mask string literals for parsing, preserve raw operand slices separately.
    mask=QUOTED.sub(lambda m:' '*len(m.group()),code)
    pos=0; out=[]
    while (m:=re.search(r'\b('+IDENT+r')\s*\(',mask[pos:])):
        op=m.group(1).upper(); start=pos+m.end(); i=start; stack=[')']; args=[]; arg=start
        while i<len(mask):
            c=mask[i]
            if c in '([': stack.append(')' if c=='(' else ']')
            elif c in ')]':
                if c != stack.pop(): return out,False
                if not stack:
                    args.append(code[arg:i].strip()); break
            elif c==',' and len(stack)==1:
                args.append(code[arg:i].strip()); arg=i+1
            i+=1
        if stack: return out,False
        if spans is not None:
            spans.append((pos+m.start(),i+1))
        out.append((op,args)); pos=i+1
    return out,True

def build(rows,semantic_names=()):
    if len(rows)>MAX_ENTRIES or sum(len(r['body']) for r in rows)>20_000_000: raise ValueError('Graph source exceeds V4.5.2 limit')
    nodes={}; edges=set(); paths={}; warnings=Counter()
    def node(key,kind,name,location='',body='',**meta):
        if len(nodes)+len(edges)>MAX_GRAPH: raise ValueError("Graph size limit")
        nodes.setdefault(key,dict(node_id=key,kind=kind,name=name,location=location,body=body,meta=meta))
        return key
    def edge(src,dst,relation):
        if src!=dst: edges.add((src,dst,relation))
        if len(edges)+len(nodes)>MAX_GRAPH:
            raise ValueError('Graph size limit')
    def scope_of(r): return r['location'].split('/')[0]
    symbols = Symbols(rows, nodes, node, edge, warnings)
    resolve = symbols.resolve
    for r in rows:
        k=r['kind']; loc=r['location']; scope=scope_of(r)
        if k in ('tag','aoi_parameter','aoi_local_tag'):
            symbols.declare(scope, r)
        elif k in ('program','routine','task','aoi'):
            key='entry:'+str(r['entry_id']); node(key,k,r['name'],loc,r['body'][:1500]); paths[loc.casefold()]=key
        elif k=='routine_xml': warnings['unsupported_'+k]+=1
    for key,n in list(nodes.items()):
        if n['kind']=='tag':
            parent=paths.get(n['meta']['scope'].casefold());
            if parent: edge(parent,key,'declares')
        elif n['kind']=='routine':
            parent=paths.get(n['location'].rsplit('/',1)[0].casefold());
            if parent: edge(parent,key,'contains')
        elif n['kind']=='task':
            for name in n['body'].partition('Scheduled programs: ')[2].split(','):
                target=paths.get(('Program:'+name.strip()).casefold())
                if target: edge(key,target,'schedules')
        elif n['kind']=='program':
            m=re.search(r'\bMainRoutineName=(\S+)',n['body'].split('\n')[0])
            if m and (target:=paths.get((n['location']+'/'+m.group(1)).casefold())): edge(key,target,'main_routine')
    for name in sorted(set(semantic_names).union(GRAPH_V4_NAMES)): node('sem:'+name.upper(),'semantics',name.upper())
    definitions, extra, calls = prepare_instances(rows, symbols, invocations, edge, warnings)
    symbols.resolve_aliases()
    fbd(rows,symbols,node,edge,warnings)
    def balanced(text):
        level = 0
        for ch in text:
            level += (ch == '[') - (ch == ']')
            if level not in (0,1):
                return False
        return level == 0

    def refs(scope,arg):
        masked=QUOTED.sub(' ',arg)
        if ':' in re.sub(r'\bProgram:\w+[./]', '', masked, flags=re.I):
            warnings['module_or_qualified_operand'] += 1
            return []
        if '[' in masked and not balanced(masked):
            warnings['malformed_address'] += 1
            return []
        # Drop whole indirect paths so an index is never reported as the data value.
        if '[' in masked:
            def without_dynamic(match):
                return ' ' if any(re.search(r'[^0-9, ]', s) for s in
                                  re.findall(r'\[(.*?)\]', match[0])) else match[0]
            masked = re.sub(r'\b\w+(?:\.\w+|\[[^\]]*\])+', without_dynamic, masked)
        found=[]
        masked = RADIX.sub(' ', masked)
        for m in REF.finditer(masked):
            if m.group().upper() in EXPRESSION_WORDS or masked[m.end():].lstrip().startswith('('):
                continue
            key=resolve(scope,m.group())
            if key and key not in found: found.append(key)
        return found
    def access(scope,opkey,op,args,language):
        writes=[]; guards=[]
        def rd(k,rel='read_candidate'): edge(k,opkey,rel)
        def wr(k): edge(opkey,k,'write_candidate'); writes.append(opkey)
        # Keep only address dependencies for unsupported indirect operands.
        for pos,arg in enumerate(args):
            masked = QUOTED.sub(' ',arg)
            indices = re.findall(r'\[([^\[\]]*)\]',masked)
            if not balanced(masked):
                warnings['malformed_address'] += 1
                continue
            for expr in indices:
                if re.search(r'[^0-9, ]',expr):
                    warnings['indirect_operand'] += 1
                    if op in COND or op in WRITE or op in STATE or op in LAYOUTS or op in ('ST_ASSIGN','FAL','FFL','FFU','PID','PIDE'):
                        # Preserve the source base separately from the data-flow edges.
                        dest = (LAYOUTS[op].dest if op in LAYOUTS else WRITE.get(op, {'ST_ASSIGN':0,'FAL':4,'FFU':1,'PID':3}.get(op)))
                        if pos!=dest:
                            for match in re.finditer(r'(?<![\w.:])('+IDENT+r'(?:\.'+IDENT+r')*)\[([^\[\]]+)\]',masked):
                                if match[2]!=expr:
                                    continue
                                try:
                                    base=symbols.lookup(scope,match[1])
                                except ValueError:
                                    continue
                                if nodes[base]['meta'].get('dimensions'):
                                    edge(base,opkey,'indirect_source_base')
                        for k in refs(scope,expr):
                            rd(k,'index_candidate')
        def destination(operand):
            if not balanced(operand):
                warnings['malformed_destination'] += 1
                return
            if re.search(r'\[[^\]]*[^0-9, \]][^\]]*\]',operand):
                # Describe an indexed destination without writing the whole array
                # or representing any one element as a definite destination.
                base = operand.partition('[')[0]
                key = resolve(scope,base)
                if key and nodes[key]['meta'].get('dimensions'):
                    edge(opkey,key,'indirect_destination_base')
                    nodes[opkey]['meta']['indirect_destination'] = operand
                    warnings['indirect_destination'] += 1
                    return
                warnings['unresolved_destination'] += 1
                return
            target = resolve(scope,operand)
            if target:
                wr(target)
            else:
                warnings['unresolved_destination'] += 1

        if op == 'PIDE':
            if language!='st_line' or len(args)!=1:
                warnings['unsupported_pide_form']+=1
            elif pide(scope,args[0],opkey,symbols,edge,warnings):
                writers.append(opkey)
        elif op=='ONS':
            bit=resolve(scope,args[0]) if len(args)==1 else None
            if bit and nodes[bit]['meta']['datatype']=='BOOL':
                rd(bit)
                wr(bit)
                guards.append(opkey)
            else:
                warnings['unresolved_ons_storage']+=1
        elif op=='PID':
            state=resolve(scope,args[0]) if len(args)==7 else None
            if not state or nodes[state]['meta']['datatype']!='PID' or nodes[state]['meta']['dimensions']!=():
                warnings['unresolved_pid_structure']+=1
                return writes,guards
            edge(opkey,state,'uses_structure')
            for name in 'SP KP KI KD UPD BIAS SO MO SWM MAXO MINO'.split():
                if (k:=resolve(scope,args[0]+'.'+name)):
                    rd(k)
            for i in (1,2,5,6):
                for k in refs(scope,args[i]):
                    rd(k)
            destination(args[3])
            warnings['pid_partial_state']+=1
        elif op in ('FAL','FFL','FFU'):
            if len(args)!=(6 if op=='FAL' else 5):
                warnings['bad_operand_count']+=1
                return writes,guards
            ctl=resolve(scope,args[0 if op=='FAL' else 2])
            if not ctl or nodes[ctl]['meta']['datatype']!='CONTROL':
                warnings['unresolved_file_control']+=1
                return writes,guards
            rd(ctl)
            wr(ctl)
            if op=='FAL':
                for k in refs(scope,args[5]):
                    rd(k)
                destination(args[4])
            else:
                if op=='FFL':
                    for k in refs(scope,args[0]):
                        rd(k)
                else:
                    destination(args[1])
                array=args[1 if op=='FFL' else 0].partition('[')[0]
                root=resolve(scope,array)
                if root and nodes[root]['meta']['dimensions']:
                    if op=='FFU':
                        rd(root)
                    wr(root)
                else:
                    warnings['unresolved_fifo_base']+=1
            warnings['file_effects_unexpanded']+=1
        elif op=='GSV':
            if len(args)==4:
                destination(args[3])
                warnings['system_attribute_unmapped']+=1
            else:
                warnings['bad_operand_count']+=1
        elif op=='SIZE':
            if len(args)==3:
                source=resolve(scope,args[0])
                if source:
                    edge(source,opkey,'dimension_source')
                destination(args[2])
            else:
                warnings['bad_operand_count']+=1
        elif op in LAYOUTS:
            layout = LAYOUTS[op]
            pairs = fixed_range(op,args,scope,symbols)
            if pairs and all(args):
                meta=nodes[opkey]['meta']
                meta.update(extent='paired_elements',element_count=len(pairs))
                for j,(src,dst) in enumerate(pairs):
                    key=opkey if j==0 else node(opkey+':element:'+str(j),'instruction',op,
                            nodes[opkey]['location'],f'{op} element {j} ({src}, {dst})',element_index=j)
                    if j:
                        edge(opkey,key,'range_element')
                        edge(key,'sem:'+op,'instruction_semantics')
                    for k in refs(scope,src):
                        edge(k,key,'read_candidate')
                    target=resolve(scope,dst)
                    if target:
                        edge(key,target,'write_candidate')
                        writes.append(key)
                return writes,guards
            if not describe(layout,args,nodes[opkey]['meta'],warnings):
                return writes,guards
            destination(args[layout.dest])
            for pos, arg in enumerate(args):
                if pos != layout.dest and not (op=='SWPB' and pos==1):
                    for k in refs(scope,arg):
                        rd(k)
        elif op in COND:
            for arg in args:
                for k in refs(scope,arg): rd(k); guards.append(k)
        elif op in WRITE or op=='ST_ASSIGN':
            dest=0 if op=='ST_ASSIGN' else WRITE[op]
            if len(args)<=dest: warnings['bad_operand_count']+=1; return writes,guards
            destination(args[dest])
            for i,arg in enumerate(args):
                if i!=dest:
                    for k in refs(scope,arg): rd(k)
        elif op in STATE:
            target=resolve(scope,args[0]) if args else None
            if target:
                rd(target); wr(target)
                dtype=nodes[target]['meta'].get('datatype')
                if op in TIMER and dtype=='TIMER' or op in COUNTER and dtype=='COUNTER':
                    base=nodes[target]['name']; root_scope=nodes[target]['meta']['scope']
                    for member in ('PRE','ACC'):
                        if (k:=resolve(root_scope,base+'.'+member)): rd(k)
                    for member in (('ACC','EN','TT','DN') if op in TIMER else ('ACC','DN','CU','OV') if op=='CTU' else ('ACC','DN','CD','UN')):
                        if (k:=resolve(root_scope,base+'.'+member)): wr(k)
                elif op=='RES':
                    if dtype in RESET:
                        for member in RESET[dtype]:
                            if (k:=resolve(nodes[target]['meta']['scope'],nodes[target]['name']+'.'+member)):
                                wr(k)
                    else:
                        warnings['reset_member_effects_unexpanded']+=1
                for arg in args[1:]:
                    for k in refs(scope,arg): rd(k)
            else: warnings['unresolved_stateful_operand']+=1
        else:
            warnings['unclassified_instruction:'+op]+=1
            for arg in args:
                for k in refs(scope,arg): edge(k,opkey,'unclassified_reference')
        return writes,guards
    # Conditional ST candidates are emitted only for closed, well-formed
    # single-line IF headers. Every ELSIF also depends on earlier predicates.
    conditions = defaultdict(list)
    st_links = defaultdict(list)
    invalid_st = set()
    block_comment=defaultdict(bool)
    for r in sorted(rows,key=lambda r:r['entry_id']) + extra:
        if r['kind'] not in ('rung','st_line'): continue
        scope=scope_of(r); location=r['location']; routine=paths.get(r['section'].casefold())
        code=r['body'].split('\n',1)[0].strip(); ops=[]
        if not code: continue
        if r['kind']=='rung':
            spans=[]
            ops,valid=invocations(code,spans)
            if not valid:
                warnings['unparsed_rung']+=1
                continue
        else:
            if block_comment[r['section']] or '(*' in code or '/*' in code:
                block_comment[r['section']]=not ('*)' in code or '*/' in code); warnings['st_comment_line_skipped']+=1; continue
            code=code.split('//',1)[0].strip()
            if not code: continue
            section = r['section']
            stack = conditions[section]
            head = re.fullmatch(r'(IF|ELSIF)\b\s*(.+?)\s+THEN',code,re.I)
            if head and ';' not in head[2]:
                if head[1].upper()=='IF':
                    stack.append([set(), False])
                elif not stack or stack[-1][1]:
                    invalid_st.add(section)
                    continue
                stack[-1][0].update(refs(scope,head[2]))
                continue
            if code.upper()=='ELSE':
                if not stack or stack[-1][1]:
                    invalid_st.add(section)
                else:
                    stack[-1][1]=True
                continue
            if re.fullmatch(r'END_IF\s*;?',code,re.I):
                if stack:
                    stack.pop()
                else:
                    invalid_st.add(section)
                continue
            if re.match(r'^(?:IF|ELSIF|ELSE|END_IF)\b',code,re.I):
                invalid_st.add(section)
            m=ST_DEST.fullmatch(code) or re.fullmatch(r'('+SIMPLE.pattern+r')\s*:=\s*([^;]+);',code)
            if m: ops=[('ST_ASSIGN',[m.group(1),m.group(2)])]
            elif re.fullmatch(r'(?:COP|CPS|FLL|BTD|CONCAT|MID|PIDE|SWPB|SIZE|DTOS|STOD|LOWER|DELETE|INSERT|GSV|PID)\s*\([^;]*\)\s*;',code,re.I):
                ops,valid=invocations(code)
                if not valid or len(ops)!=1:
                    warnings['unsupported_st_line']+=1
                    continue
            else: warnings['unsupported_st_line']+=1; continue
        if not ops: continue
        stmt=node('entry:'+str(r['entry_id']),r['kind'],r['name'],location,code)
        if routine: edge(routine,stmt,'contains')
        effects=[]
        for i,(op,args) in enumerate(ops):
            guards=[]; writers=[]
            effects.append((guards,writers))
            opkey=node('op:'+str(r['entry_id'])+':'+str(i),'instruction',op,location,op+'('+','.join(args)+')',operand_index=i)
            edge(stmt,opkey,'contains')
            sem='sem:'+('NE' if op=='NEQ' else op)
            if sem in nodes: edge(opkey,sem,'instruction_semantics')
            if op in definitions:
                if opkey in calls:
                    instance, links = calls[opkey]
                    edge(opkey, instance, 'calls_instance')
                    for src, dst, relation in links:
                        edge(src, dst, relation)
                        edge(opkey, dst, 'bound_parameter')
                        writers.append(dst)
                else:
                    warnings['aoi_template_call' if scope.startswith('AOI:') else 'aoi_unbound_call'] += 1
                    for arg in args:
                        for k in refs(scope,arg):
                            edge(k,opkey,'unclassified_reference')
            elif op=='JSR':
                target=paths.get((scope+'/'+(args[0] if args else '')).casefold())
                if target: edge(opkey,target,'calls_candidate'); edge(routine or stmt,target,'calls_candidate')
                else: warnings['unresolved_jsr']+=1
                # Parameter directions are not known without SBR/RET analysis.
                for arg in args[1:]:
                    for k in refs(scope,arg): edge(k,opkey,'unclassified_reference')
            else:
                w,g=access(scope,opkey,op,args,r['kind']); writers+=w; guards+=g
        if r['kind']=='rung':
            link_guards(code, spans, effects, edge, warnings)
        elif stack and any(writers for _,writers in effects):
            for writer in {w for _,writers in effects for w in writers}:
                st_links[section].append((set().union(*(f[0] for f in stack)),writer))
    for section, stack in conditions.items():
        if stack or section in invalid_st:
            warnings['st_unbalanced_or_unsupported_if'] += 1
            continue
        for sources,opkey in st_links[section]:
            for source in sources:
                edge(source, opkey,'possible_st_guard')
    if any(src not in nodes or dst not in nodes for src,dst,_ in edges):
        raise ValueError('Graph contains dangling references')
    if len(nodes)+len(edges)>MAX_GRAPH: raise ValueError('Graph size exceeds V4.5.2 limit')
    return list(nodes.values()),sorted(edges),dict(warnings)

FLOW={'pide_candidate','fbd_wire_candidate','possible_st_guard','index_candidate','aoi_input','aoi_output','read_candidate','write_candidate','possible_rung_guard'}
def trace(nodes,edges,seed,direction='downstream',depth=6,limit=24,offset=0):
    """Breadth-first candidate relationships; depth in graph edges, not PLC scans."""
    adj=defaultdict(list)
    for s,t,r in edges:
        if r not in FLOW: continue
        if direction=='upstream': s,t=t,s
        adj[s].append((t,r))
    canonical = nodes[seed]['meta'].get('canonical', seed)
    visited={canonical}; q=deque([(canonical,0)]); found=[]
    while q:
        s,d=q.popleft()
        if d>=depth: continue
        for t,r in sorted(adj[s]):
            found.append((s,t,r,d+1))
            if t not in visited: visited.add(t); q.append((t,d+1))
    page=found[offset:offset+limit]; used={seed,canonical}|{x for s,t,_,_ in page for x in (s,t)}
    return dict(edges=[dict(source=s if direction=='downstream' else t,target=t if direction=='downstream' else s,relation=r,depth=d) for s,t,r,d in page],nodes=[nodes[k] for k in sorted(used)],reachable_nodes=len(visited)-1,total_edges=len(found),next_offset=offset+limit if offset+limit<len(found) else None)
