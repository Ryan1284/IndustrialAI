"""Static Logix scheduling evidence and conservative TestBed timing analysis."""
from collections import defaultdict
import re
from statistics import median

IDENT = r'[A-Za-z_][A-Za-z_0-9]*'
CALL = re.compile(r'\bJSR\s*\(\s*(' + IDENT + r')\s*(?=,|\))', re.I)
PLAIN = re.compile(r'\s*JSR\s*\(\s*' + IDENT + r'\s*,\s*0\s*\)\s*;\s*', re.I)
CONTROL = re.compile(r'\b(JMP|JXR|RET|TND|MCR|SFC|JSR|RETURN|GOTO|EXIT)\b', re.I)
NOTE = ('Indexed export only. Each task has its own schedule. Calls show source order, '
        'not actual executions. Conditions, preemption, other languages and external writes '
        'can change runtime behavior. No measured scan duration or global task order.')


def attr(row, key):
    match = re.search(r'(?:^|\s)' + key + r'=([^\s]+)', row['body'].split('\n')[0], re.I)
    return match.group(1) if match else ''


def index(rows):
    """Keep program scopes separate. Never use the ordering of hashed entry IDs."""
    programs, routines, lines = (defaultdict(list) for _ in range(3))
    tasks, issues = [], set()
    for r in rows:
        kind = r['kind']
        section = r['section'].lower()
        if kind == 'task':
            tasks.append(r)
        elif kind == 'program':
            programs[r['name'].lower()].append(r)
        elif kind == 'routine':
            routines[section].append(r)
        elif kind in ('rung', 'st_line'):
            num = re.search(r'/(?:rung|line) (\d{1,8})$', r['location'], re.I)
            if num:
                code = r['body'].split('\n')[0] if kind == 'rung' else r['body'].split('//')[0]
                lines[section].append((int(num[1]), code.strip(), r))
            else:
                issues.add(section)
    for sec, items in lines.items():
        items.sort(key=lambda item: item[0])
        if len({i[0] for i in items}) != len(items):
            issues.add(sec)
    return tasks, programs, routines, lines, issues


def schedule(data):
    tasks, programs, routines, lines, issues = data
    result = []
    remaining = 256
    budget = 20000
    for row in sorted(tasks, key=lambda r: r['name'].lower()):
        task = dict(name=row['name'], type=attr(row,'Type'), priority=attr(row,'Priority'),
                    rate=attr(row,'Rate'), inhibited=attr(row,'InhibitTask').lower(), programs=[])
        result.append(task)
        names = row['body'].partition('Scheduled programs:')[2]
        for name in filter(None, map(str.strip, names.split(','))):
            remaining -= 1
            if remaining < 0:
                return result, True
            entry = dict(name=name, main='', calls=[], disabled='', issues=[])
            task['programs'].append(entry)
            matches = programs.get(name.lower(), [])
            if len(matches) != 1:
                entry['issues'].append('missing or ambiguous program')
                continue
            main = attr(matches[0], 'MainRoutineName')
            entry.update(main=main, disabled=attr(matches[0], 'Disabled').lower())
            prefix = 'program:' + name.lower() + '/'

            def visit(target, stack):
                nonlocal remaining, budget
                sec = prefix + target.lower()
                if sec in stack or len(stack) >= 12:
                    entry['issues'].append('cycle or depth limit at ' + target)
                    return
                if len(routines.get(sec, [])) != 1 or sec in issues:
                    entry['issues'].append('missing or ambiguous routine/order at ' + target)
                    return
                kind = attr(routines[sec][0], 'Type').upper()
                if kind not in ('RLL','ST'):
                    entry['issues'].append('unexpanded ' + (kind or 'routine') + ' at ' + target)
                    return
                for number, code, r in lines.get(sec, []):
                    budget -= 1
                    if budget < 0:
                        return
                    for match in CALL.finditer(code):
                        remaining -= 1
                        if remaining < 0:
                            return
                        direct = kind == 'RLL' and bool(PLAIN.fullmatch(code))
                        entry['calls'].append(dict(caller=target, target=match[1], number=number,
                            unit='rung' if kind == 'RLL' else 'line', direct=direct, depth=len(stack)))
                        visit(match[1], stack + (sec,))
                        if remaining < 0 or budget < 0:
                            return
            visit(main, ())
            if remaining < 0 or budget < 0:
                return result, True
    return result, False


def timing_path(data, tasks, deps, rungs):
    """Only promote two unique, direct calls in one scheduled program."""
    _, programs, routines, lines, issues = data
    refs = deps['RandomValue']['matches']
    writers = [r for r in refs if re.match(r'^\s*RandomValue\s*:=', r['code'], re.I)]
    if len(writers) != 1 or any(set(r['roles']) != {'read_candidate'} for r in refs if r not in writers):
        return {'reason':'Input writer missing, ambiguous or unclassified.'}
    if any(set(r['roles']) != {'read_candidate'} for r in deps['DoubleValueAR']['matches']
           if r['entry_id'] != rungs[0]['entry_id']):
        return {'reason':'Additional possible output writes.'}
    writer = writers[0]
    src, dst = writer['section'].lower(), rungs[0]['section'].lower()
    scope = src.rsplit('/',1)[0]
    if not scope.startswith('program:') or dst.rsplit('/',1)[0] != scope or src == dst:
        return {'reason':'Expected separate routines in one program.'}
    scheduled = [(t,p) for t in tasks for p in t['programs'] if 'program:'+p['name'].lower()==scope]
    if len(scheduled) != 1:
        return {'reason':'Program schedule missing or ambiguous.'}
    task, prog = scheduled[0]
    if any(not issue.startswith('unexpanded ') for issue in prog['issues']):
        return {'reason':'Unresolved routine or cycle in the scheduled call tree.'}
    if (task['inhibited'] != 'false' or prog['disabled'] != 'false'
            or task['type'].upper() not in ('CONTINUOUS','PERIODIC')):
        return {'reason':'Task or program disabled, event-driven or unknown.'}
    main = scope + '/' + prog['main'].lower()
    for sec, typ in ((main,'RLL'),(src,'ST'),(dst,'RLL')):
        if (sec in issues or len(routines.get(sec,[]))!=1 or
                attr(routines[sec][0],'Type').upper()!=typ or not lines.get(sec)):
            return {'reason':'Unresolved routine, language or source order.'}
    pair = []
    for section in (src, dst):
        calls = [c for c in prog['calls'] if scope+'/'+c['target'].lower()==section]
        if len(calls)!=1 or not calls[0]['direct'] or calls[0]['depth']:
            return {'reason':'Calls are missing, repeated, nested or conditional.'}
        pair.append(calls[0])
    before, after = [c['number'] for c in pair]
    if before >= after:
        return {'reason':'Input update does not precede the multiply in main routine order.'}
    for c in prog['calls']:
        if not c['depth'] and c['number']<=after:
            called=scope+'/'+c['target'].lower()
            if attr(routines[called][0],'Type').upper() not in ('RLL','ST'):
                return {'reason':'Unexpanded routine before calculation.'}
    if any(code and not PLAIN.fullmatch(code) for n,code,_ in lines[main] if n<=after):
        return {'reason':'Main path contains unsupported or conditional logic.'}
    if any(CONTROL.search(code) for sec in (src,dst) for _,code,_ in lines[sec]):
        return {'reason':'Additional calls or control transfers on the math path.'}
    prior = []
    for n,code,r in lines[src]:
        if r['entry_id']==writer['entry_id']:
            break
        prior.append(code)
    else:
        return {'reason':'Input location missing.'}
    if any(re.search(r'\b(IF|CASE|WHILE|FOR|REPEAT)\b|\(\*|\*\)',s,re.I) for s in prior):
        return {'reason':'Input assignment may be guarded.'}
    return dict(task=task['name'],type=task['type'],program=prog['name'],main=prog['main'],
                writer=writer['location'],multiply=rungs[0]['location'],calls=pair,
                between=[c['target'] for c in prog['calls'] if not c['depth'] and before<c['number']<after],
                loops=sum(bool(re.match(r'FOR\b',code,re.I)) for i,code,_ in lines[src] if i>n))


async def analyze(historian, rev, deps=None, rungs=None):
    rid = rev['revision_id']
    rows = await historian.query("""SELECT entry_id,kind,section,name,location,body
        FROM plc_program.entries WHERE revision_id=%s ORDER BY entry_id LIMIT 20001""",(rid,))
    if len(rows)>20000 or len(rows)!=sum(rev['counts'].values()):
        return {'revision_id':rid,'error':'Incomplete or oversized indexed revision.'}
    data = index(rows)
    tasks, truncated = schedule(data)
    result = dict(revision_id=rid,tasks=tasks,truncated=truncated,note=NOTE)
    if deps is not None:
        result['path'] = ({'reason':'Call expansion limit reached.'} if truncated else
                          timing_path(data,tasks,deps,rungs))
    return result


def render_order(result):
    if result.get('error'):
        return result['error']
    out = ['PLC execution order | indexed revision '+result['revision_id'][:12],NOTE]
    for t in result['tasks']:
        rate = ' rate='+t['rate']+' ms' if t['rate'] else ''
        out.append(f"{t['name']} {t['type']}{rate} priority={t['priority']} inhibited={t['inhibited'] or 'unknown'}")
        for i,p in enumerate(t['programs'],1):
            out.append(f"  {i}. {p['name']} -> {p['main']} disabled={p['disabled'] or 'unknown'}")
            for c in p['calls']:
                flag = '' if c['direct'] else ' [conditional or lexical candidate]'
                out.append('    '+'  '*c['depth']+f"{c['caller']} {c['unit']} {c['number']} -> {c['target']}"+flag)
            out.extend('    '+msg for msg in p['issues'])
    if not result['tasks']:
        out.append('No indexed tasks.')
    if result['truncated']:
        out.append('Expansion limit reached. Sequence incomplete.')
    return '\n'.join(out)


def sampling(valid, paired, joint, mismatches, expected, path, extra, poll_ms=500):
    x, y = valid['RandomValue'], valid['DoubleValueAR']
    gaps = [(b-a).total_seconds()*1000 for a,b in zip(paired,paired[1:])]
    equal = sum(x[t]['source_timestamp'] is not None and x[t]['source_timestamp']==y[t]['source_timestamp']
                for t in mismatches)
    observed = any(r['value']!=0 for name in ('MathError','MathErrorCount.ACC') for r in valid[name].values())
    example = None
    if mismatches:
        t = min(mismatches)
        example = dict(at=t.isoformat(),input=x[t]['value'],output=y[t]['value'],expected=2*x[t]['value'])
    if observed:
        state = 'diagnostic_activity'
    elif len(joint)!=expected or len(paired)!=expected or any(len(v)!=expected for v in valid.values()):
        state = 'incomplete_coverage'
    elif not mismatches:
        state = 'no_mismatch'
    elif extra or not path or 'reason' in path:
        state = 'order_unresolved'
    else:
        state = 'possible_intermediate_state'
    return dict(state=state,path=path,example=example,equal_sources_on_mismatch=equal,
                median_interval_ms=round(median(gaps),3) if gaps else None,
                gap_threshold=poll_ms*1.5, gap_count=sum(g>poll_ms*1.5 for g in gaps))


def render_timing(s):
    path = s['path']
    lines = ['Scan timing analysis | '+s['state'].replace('_',' '),
             f"Historian median pair interval (ms): {s['median_interval_ms']}, gaps over {s['gap_threshold']:g} ms: {s['gap_count']}. This does not measure the PLC scan."]
    if path.get('reason'):
        lines.append('Order unresolved: '+path['reason'])
    elif path:
        a,b = path['calls']
        lines.extend([f"Indexed sequence: {path['task']} ({path['type']}) -> {path['program']}/{path['main']}",
            f"Rung {a['number']} calls {a['target']} -> {path['writer']} updates RandomValue.",
            f"Intervening direct calls: {', '.join(path['between']) or 'none'}. FOR statements after the update in {a['target']}: {path['loops']}.",
            f"Rung {b['number']} calls {b['target']} -> {path['multiply']} updates DoubleValueAR before the error check and counter."])
    if s['example']:
        e = s['example']
        lines.append(f"First joint mismatch at {e['at']}: input {e['input']}, expected {e['expected']}, recorded {e['output']}.")
        lines.append(f"Joint mismatches with equal source timestamps: {s['equal_sources_on_mismatch']}. Equal timestamps cannot establish a completed scan.")
    lines.append({
        'possible_intermediate_state': 'Timing hypothesis: a read after RandomValue changes but before the multiply can pair a new input with the prior output. The subsequent error check can see the corrected pair, leaving MathError zero and giving the counter no rising edge. Asynchronous acquisition can also mix states. No arithmetic failure or specific cause is established. Confirm with a coherent completed-scan snapshot and sequence ID.',
        'diagnostic_activity': 'Nonzero diagnostic or counter samples observed. Check baseline, transitions and resets before attributing mismatches to timing.',
        'no_mismatch': 'No mismatch observed in this window.',
        'incomplete_coverage': 'Incomplete or unexpected joint coverage. Timing classification withheld.',
        'order_unresolved': 'Execution order or writer evidence is insufficient for the timing hypothesis.'
    }[s['state']])
    return lines


def sequence_question(q):
    return bool(re.search(r'\b(?:execution order|routine sequenc(?:e|ing)|order of (?:the )?routines|scan order|task schedule|scan timing|which routine runs first|get_execution_order)\b',q,re.I)
                and not re.search(r'\b(?:recall|remember|archived|saved|previous|compare|history|live|measured|duration|average|latest|last)\b',q,re.I))
