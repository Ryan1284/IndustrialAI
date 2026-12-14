"""Evidence-only instruction reports shared by the console and dashboard."""
import re
from urllib.parse import urlsplit

from instruction_library import mentions, canonical, LADDER_OPERANDS, reference_request

IDENT = r'[A-Za-z_][A-Za-z_0-9]*'
CALL = re.compile(r'\b('+IDENT+r')\s*\(')
CONTEXT = re.compile(r'\b(?:instructions?|mnemonics?|opcodes?|operands?|ladder|rungs?|function blocks?|AOIs?|structured text|PID loops?|integral gain|proportional gain|derivative gain|control variable|process variable|prescan)\b', re.I)
NOISE = set('the a an this that logix rockwell plc ladder instruction instructions mnemonic opcode '
            'what which does is are do how in on of for to at my our and or vs with about by from '
            'explain describe show list me all unknown supported mean means work works used uses '
            'called named tell compare between difference versus define where can you'.upper().split())
SOURCE_TOOLS = {'search_program','find_program_references','get_program_section','get_program_entry',
                'get_tag_dependencies','trace_tag_graph','compare_program_revisions'}


def needs_guard(evidence):
    return any(e['tool'] in SOURCE_TOOLS or e['tool']=='get_instruction_semantics' for e in evidence)


def prose_calls(text):
    """Parenthetical units and qualifiers in prose are not ladder calls.

    Only filter spaced prose in model output. Keep explicit requests, indexed
    source, adjacent calls and unknown identifiers subject to verification.
    """
    for match in CALL.finditer(text):
        name=match[1]
        if (match.end()-match.end(1)>1 and name.upper() in
                {'AT','VALUES','VALUE','WINDOW','TRUE','FALSE','PRESET','READINGS','SAMPLES','TIME','UTC'}
                and not CONTEXT.search(text)):
            continue
        yield match


def requested(text):
    """Include unfamiliar names, including mixed known and unknown requests."""
    direct = reference_request(text)
    if direct == []:
        return []
    names = list(direct or [])
    # Keep tag operands out of the mnemonic list, including nested calls.
    calls = list(CALL.finditer(text))
    if calls and not text.strip().lower().startswith('get_instruction_semantics'):
        names = []
        # Use a linear pass so nested operands never become standalone names.
        outside = []
        depth = 0
        for char in text:
            if char == '(':
                depth += 1
            elif char == ')':
                depth = max(depth-1, 0)
            elif not depth:
                outside.append(char)
        text = ''.join(outside)
    names.extend((m[1].upper(),m[2].upper() if m[2] else None) for m in mentions(text)
                 if m[1].upper() not in {'DELETE','INSERT','LOWER','SIZE','NE'} or CONTEXT.search(text))
    for m in calls:
        if m[1].lower() != 'get_instruction_semantics':
            names.append((m[1].upper(),None))
    # AND, OR and similar English words may be literal Logix mnemonics.
    explicit = re.fullmatch(
        r'(?:(?:please|can you)\s+)?(?:explain|describe|define|what does|how does|what is)\s+'
        r'(?:the\s+)?('+IDENT+r')(?:\s+(?:instruction|opcode|mnemonic))?(?:\s+(?:do|work|mean))?[.?!]*',
        text.strip(), re.I)
    if explicit and explicit[1].upper() in {'AND','OR','NOT','UNKNOWN'}:
        names.append((explicit[1].upper(),None))
    patterns = [
        r'\b(?:instruction|mnemonic|opcode|AOI)\s+(?:(?:called|named)\s+)?[*\x60"]*('+IDENT+r')',
        r'\b('+IDENT+r')[*\x60"]*\s+(?:instruction|mnemonic|opcode|AOI)\b',
        r'\b(?:explain|define|describe|what (?:is|does|about)|how does|tell me about)\s+(?:the\s+)?('+IDENT+r')(?:\s+(?:do|mean|work))?[?.!]*$',
        r'\b(?:explain\s+|compare\s+)?('+IDENT+r')\s+(?:vs\.?|versus|and)\s+('+IDENT+r')[?.!]*$',
    ]
    # Avoid treating ordinary tag comparisons as instruction questions.
    if not names and not re.search(r'(?i)\b(?:explain|instruction|vs|versus)\b',text):
        patterns.pop()
    for p in patterns:
        for match in re.finditer(p,text.strip(),re.I):
            for name in match.groups():
                if name.upper() not in NOISE | {'HEALTH','COLLECTION','STATUS','TIMING','HISTORY','MEMORY','MISMATCHES'} and not any(k==name.upper() for k,_ in names):
                    names.append((name.upper(),None))
    for m in re.finditer(r'\b(?:what does|how does|explain|describe)\s+(?:the\s+)?('+IDENT+r')\s+(?:do|work|mean|in|on|for)\b',text,re.I):
        if m[1].upper() not in NOISE:
            names.append((m[1].upper(),None))
    if re.fullmatch(r'[A-Z][A-Z0-9_]+[?]?',text.strip()):
        names.append((text.strip().rstrip('?'),None))
    if CONTEXT.search(text) or names or re.search(r'(?i)\b(explain|define|compare|describe|what does|how does|how is|tell me about|does|can|what is|what about|when will|how do|meaning of)\b',text):
        for name in re.findall(r'(?<![.\w])([A-Z][A-Z0-9_]+)\b',text):
            if name not in NOISE | {'PID_ENHANCED','ST','FBD','HMI','DB','UTC','SQL','OK','BOOL','REAL','DINT','L5X','IO','I','CPU','OPC','UA','AI'} and not any(k==name for k,_ in names):
                names.append((name,None))
    return list(dict.fromkeys(names))


def verified(result, name):
    rows = result.get('entries') or []
    if result.get('error') or not isinstance(rows,list) or len(rows)!=1 or not isinstance(rows[0],dict):
        return None
    row = rows[0]
    if not isinstance(row.get('members') or {},dict):
        return None
    if row.get('instruction') != canonical(name):
        return None
    if not all(isinstance(row.get(k),str) and row[k].strip() for k in ('summary','source_url','source_version')):
        return None
    try:
        url = urlsplit(row['source_url'])
        if url.scheme=='https' and (url.hostname or '').endswith('.rockwellautomation.com'):
            return row
    except ValueError:
        pass
    return None


async def references(run, names):
    rows = {}
    lines = []
    missing = len(names)>16
    for name,member in names[:16]:
        if name not in rows:
            result = await run('get_instruction_semantics',{'instruction':name})
            row = rows[name] = verified(result,name)
            if not row:
                lines.append(f'No verified reference available for {name}. Behavior and operand roles unknown.')
                missing = True
                continue
            lines.extend([name+': '+row['summary'],row['source_version']+' • '+row['source_url']])
        row = rows[name]
        if not row:
            continue
        fields = row.get('members') or {}
        selected = [(k,v) for k,v in fields.items() if not member or k.upper()==member]
        if member and not selected:
            lines.append('No verified entry for .'+member+' in this reference.')
            missing = True
        lines.extend('  .'+k+': '+str(v) for k,v in selected)
    if len(names)>16:
        lines.append('Reference limit reached. Narrow the request.')
    return rows, lines, missing


def source_calls(evidence, parse):
    """Only complete ladder source may receive positional labels."""
    names, calls = [], []
    seen = set()
    for item in evidence:
        if item['tool'] not in SOURCE_TOOLS:
            continue
        result = item['result']
        for key in ('matches','entries','entry','nodes','changes'):
            records = result.get(key) or []
            for row in ([records] if isinstance(records,dict) else records):
                # The graph synthesizes ST_ASSIGN for :=. It is not a PLC call.
                assignment = row.get('kind')=='instruction' and row.get('name')=='ST_ASSIGN'
                if row.get('kind')=='instruction' and not assignment:
                    names.append(row['name'].upper())
                for field in ('text','preview','code','body','before','after'):
                    text = row.get(field)
                    if not isinstance(text,str) or not text.strip():
                        continue
                    code = text.splitlines()[0] if row.get('kind')=='rung' else text
                    st = assignment or row.get('kind')=='st_line'
                    if st:
                        code = re.sub(r'''//[^\n]*|\(\*.*?\*\)|'[^']*'|"[^"]*"''', ' ', code, flags=re.S)
                        names.extend(re.findall(r'\b(?:MOD|AND|OR|NOT|IF|FOR)\b',code.upper()))
                    names.extend(m[1].upper() for m in CALL.finditer(code)
                                 if not (assignment and m[1]=='ST_ASSIGN')
                                 and not (st and m[1].upper() in {'TO','BY','DO','THEN','ELSIF'}))
                    if row.get('kind')=='fbd_element':
                        names.extend(re.findall(r'\bType="(\w+)"',code.upper(),re.I))
                    if (row.get('kind')!='rung' or field not in ('preview','text')
                            or len(text)!=row.get('body_chars') or not result.get('revision_id')):
                        continue
                    token = (result['revision_id'],row.get('entry_id'),row.get('location'))
                    if token not in seen:
                        seen.add(token)
                        for op,args in parse(code):
                            calls.append((token,op,args))
    return list(dict.fromkeys(names)),calls


async def report(run, evidence, names, parse, focus=None, question=''):
    discovered,calls = source_calls(evidence,parse)
    names = names + [(k,None) for k in discovered if not any(k==n for n,_ in names)]
    rows,refs,missing = await references(run,names)
    lines = []
    if not focus:
        # Keep useful, directly observed source locations even without a schema.
        locations = []
        for item in evidence:
            if item['tool'] in SOURCE_TOOLS:
                result = item['result']
                for row in result.get('matches',[]) + result.get('entries',[]):
                    if row.get('location'):
                        locations.append(row['location'])
        if locations:
            lines.append('Indexed matches (candidate locations only):')
            lines.extend(dict.fromkeys(locations[:12]))
    if focus:
        if canonical(focus) not in LADDER_OPERANDS:
            missing = True
        calls = [c for c in calls if canonical(c[1])==canonical(focus)]
        # Only name fragments present in the indexed location/operands can match.
        terms = re.findall(r'\w+',question.lower())
        terms = [t for t in terms if t.upper() not in NOISE and t.upper()!=focus and t not in
                 ('specific','instance','locate','see','loop','loops','pid','pide','find','control','please','doing','program','routine','rung','running','configured','live','on','there','current','testbed','where','located','logic','in','uses','using','tag','tags','show','online','now','this','look','up','have','any','check','us','its','it')]
        if terms:
            calls = [c for c in calls if all(t in (' '.join([c[0][2]]+c[2])).lower() for t in terms)]
    if focus and len(calls)>1:
        lines.append('Multiple matching calls. Check the location and operands to identify the instance.')
        missing = True
    for (revision,entry_id,location),op,args in calls[:8]:
        lines.append(f'{location}  ·  {op}  ·  offline revision {revision[:12]}')
        schema = LADDER_OPERANDS.get(canonical(op))
        if not rows.get(op) or not schema:
            missing = True
            lines.append('Source operands in order (roles unverified): '+', '.join(args))
            continue
        labels,url = schema
        tag = r'[A-Za-z_]\w*(?:[.:]\w+|\[\d+(?:,\d+)*\])*'
        if (len(args)!=len(labels)
                or not all(re.fullmatch(tag+r'|[+-]?\d+(?:\.\d+)?',a) for a in args)
                or (op=='PID' and not all(re.fullmatch(tag,args[i]) for i in (0,3)))):
            lines.append('Unverified operand layout. No roles assigned.')
            missing = True
            continue
        if len(calls)==1 and entry_id and all(len(arg)<=256 for arg in args):
            # Record the verified binding, never parse a generated answer for context.
            for record in evidence:
                if record['tool']=='get_instruction_semantics' and record['arguments'].get('instruction')==op:
                    record['binding']=dict(op=op,entry=entry_id,revision=revision,location=location,
                                           roles=dict(zip(labels,args)))
                    break
        lines.extend(f'{i}. {label}: {arg}' for i,(label,arg) in enumerate(zip(labels,args),1))
        lines.append('Operand order • '+url)
        if op=='PID':
            lines.append('These operands do not establish tuning gains, mode or actual output.')
    if focus and not calls:
        lines.append('No matching complete ladder call verified in the searched entries.')
        missing = True
    if len(calls)>8 or any(e['result'].get('next_offset') for e in evidence):
        lines.append('Partial source results. Other matches may exist.')
        missing = True
    if calls or discovered:
        lines.append('Indexed source only. Live controller identity and execution are unverified.')
    if not calls and discovered:
        lines.append('No complete matching ladder operands verified. Only library definitions are shown.')
        missing = True
    if not names:
        lines.append('No verified instruction identified. Specify a mnemonic or a complete call.')
        missing = True
    return '\n'.join(lines+refs),'partial' if missing else 'complete',evidence
