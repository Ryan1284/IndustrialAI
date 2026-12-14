"""Bounded conversation context. Subjects are hints, never fresh evidence."""
from collections import OrderedDict
import re
import secrets
import time

import instruction_guard as guard

LIMIT = 10
TAG = r'[A-Za-z_]\w*(?:[.:/]\w+|\[\d+(?:,\d+)*\])*'
RETRY = re.compile(r'(?:the )?(?:specific )?instance(?: in the program)?[?!.]*|no\?|check again[?.]*',re.I)
TUNE = re.compile(r'\b(?:tun(?:e|ed|ing)|gains?|tuning parameters?|kp|ki|kd)\b',re.I)
PRONOUN = re.compile(r'\b(it|its|that|those|them|there|same|this|these|previous|above|they)\b',re.I)


class Sessions:
    """Used only under the dashboard chat lock. No disk, cookies or shared default."""
    def __init__(self):
        self.items=OrderedDict()

    def open(self,token,revision):
        now=time.monotonic()
        while self.items and (now-next(iter(self.items.values()))[0]>1800):
            self.items.popitem(last=False)
        old=self.items.get(token)
        if old and old[1]==revision:
            return token,list(old[2]),''
        reason='' if not token else ('Program revision changed.' if old else 'Conversation expired.')
        return secrets.token_hex(24),[],reason

    def save(self,token,revision,turns):
        self.items[token]=(time.monotonic(),revision,turns[-LIMIT:])
        self.items.move_to_end(token)
        while len(self.items)>32:
            self.items.popitem(last=False)


def remember(turns,question,answer,state,records):
    """Keep short summaries and identifiers, never the tool transcript."""
    if state=='error':
        return
    focus=next((e['binding'] for e in records if e.get('binding')), {})
    for e in records:
        tool,args,r=e['tool'],e['arguments'],e['result']
        if r.get('error'):
            continue
        if tool=='trace_tag_graph':
            focus=dict(tag=args['tag'],depth=args.get('depth',6),direction=args['direction'])
            if r.get('next_offset') is not None:
                focus['offset']=r['next_offset']
            break
        if tool in ('get_current_value','get_tag_statistics','get_tag_history','get_tag_trend'):
            if not TUNE.search(question) and not focus.get('entry'):
                focus=dict(tag=args['tag_name'])
            break
        if tool in ('find_program_references','get_tag_dependencies'):
            focus=dict(tag=args['tag'])
            break
        if tool=='get_graph_routine_links' and args.get('query'):
            focus=dict(section=args['query'])
        if tool=='get_program_section':
            focus=dict(section=args['section'])
            if r.get('next_offset') is not None:
                focus['page']=r['next_offset']
        if tool=='search_program' and not focus:
            exact=[m for m in r.get('matches',[]) if m.get('name','').casefold()==args['query'].casefold()]
            if args.get('kind') in ('routine','program','task','udt','aoi') and len(exact)==1 and r.get('next_offset') is None:
                focus=dict(section=exact[0]['location'])
            else:
                focus=dict(query=args['query'])
        if tool=='investigate_math_diagnostic':
            focus=dict(diagnostic=True)
        if tool=='get_collection_health':
            focus=dict(health=True)
    if not focus:
        ops=[e['arguments'].get('instruction') for e in records if e['tool']=='get_instruction_semantics'
             and e['result'].get('entries') and e['arguments'].get('instruction')]
        if len(ops)==1:
            focus=dict(op=ops[0])
    if turns and (TUNE.search(question) and turns[-1]['focus'].get('op')=='PID'
                  and any(e['tool']=='get_program_entry' for e in records)):
        focus=turns[-1]['focus']
    if turns and not records and answer.startswith(('Previous subject:', 'Your previous question was')):
        focus=turns[-1]['focus']
    if turns and RETRY.fullmatch(question.strip()) and not focus:
        focus=turns[-1]['focus']
    turns.append(dict(question=question[:500],answer=answer[:800],status=state,focus=focus))
    del turns[:-LIMIT]


def resolve(question,turns):
    if not turns:
        return question
    f=turns[-1]['focus']
    q=question.strip()
    if RETRY.fullmatch(q):
        if f.get('op') and not f.get('entry'):
            return 'Find the specific instance of '+f['op']+' in the program'
        if f.get('entry'):
            return next((t['question'] for t in reversed(turns)
                         if t['focus'].get('entry')==f['entry'] and not RETRY.fullmatch(t['question'])
                         and not TUNE.search(t['question'])),q)
    if f.get('tag'):
        m=re.fullmatch(r'(?i)(?:and |what about |show |trace |go |now )*(?:(?:it|that) )?(upstream|downstream)(?: (?:of|from) (?:it|that))?(?: depth (\d+))?[?.!]*',q)
        depth=re.fullmatch(r'(?i)(?:at |now |go to )?depth (\d+)[?.!]*',q)
        more=re.fullmatch(r'(?i)(?:show )?(?:more|next(?: page)?)[?.!]*',q)
        if m or (depth and f.get('direction')) or (more and 'offset' in f):
            direction=m[1] if m else f['direction']
            n=(m[2] if m else depth[1] if depth else None) or f.get('depth',6)
            return f"Trace {direction} from {f['tag']} depth {n}"+(f" offset {f['offset']}" if more else '')
    if f.get('op') and not f.get('entry') and re.fullmatch(r'(?i)what does (?:it|that) do[?.]*',q):
        return 'Explain '+f['op']
    if f.get('op'):
        member=re.fullmatch(r'(?i)(?:what (?:does|about|is) |explain )?(?:its |the )?\.([a-z_]\w*)(?: mean)?[?.!]*',q)
        if member:
            return 'Explain '+f['op']+'.'+member[1]
    window=re.fullmatch(r'(?i)(?:and |what about |now |for |over |the |last |past )*(\d+) (?:min|minute)s?[?.!]*',q)
    if window and (f.get('health') or f.get('diagnostic')):
        return ('Explain math mismatches' if f.get('diagnostic') else 'Collection health')+' over the last '+window[1]+' minutes'
    return question


def recent_context(turns):
    # Keep context small enough for fresh tool results in a 16k context.
    return [dict(question=t['question'][:240],subject=t['focus'],status=t['status'],
                 answer=t['answer'][:450] if i>=len(turns)-3 else '') for i,t in enumerate(turns)]


def current_line(name,r):
    if r.get('error') or r.get('value') is None:
        return name+' unavailable',False
    if r.get('stale_or_clock_skew') is not False or r.get('quality')!='Good':
        return name+' withheld (stale, clock mismatch or bad quality)',False
    return f"{name} = {r['value']}  ({r['quality']}, {r['collected_at']})",True


async def tuning(q,f,run,parse):
    """Recheck the exact indexed call and member availability before using historian data."""
    if not f.get('entry') or f.get('op')!='PID' or not f.get('roles'):
        return 'Which loop? Locate a specific PID instance first so I can check its recorded parameters.','partial'
    row=await run('get_program_entry',dict(entry_id=f['entry'],revision_id=f['revision']))
    ref=guard.verified(await run('get_instruction_semantics',dict(instruction='PID')),'PID')
    entry=row.get('entry',{})
    roles=f['roles']
    if (not ref or row.get('revision_id')!=f['revision'] or entry.get('kind')!='rung'
            or row.get('next_offset') or entry.get('location')!=f['location']
            or ('PID',list(roles.values())) not in parse(entry.get('text','').partition('\n')[0])):
        return 'Unable to verify the indexed loop and PID reference. Locate the loop again.','partial'
    base=roles['PID control structure']
    if not re.fullmatch(r'[a-zA-Z_]\w*',base):
        return 'The PID instance needs an unambiguous historian mapping.','partial'
    fields=['KP','KI','KD','UPD','SP','MO','SWM']
    lines=[f"PID {base} • {f['location']} • offline revision {f['revision'][:12]}",
           'Latest historian samples (UTC). These are not direct PLC readings.']
    available=0
    scope=await run('get_tag_scope',dict(tag=base))
    if scope.get('scopes')!=['Controller'] or scope.get('revision_id')!=f['revision']:
        return 'The PID tag is not uniquely controller-scoped. No historian mapping assumed.','partial'
    for key in fields:
        if key not in ref.get('members',{}):
            continue
        name=base+'.'+key
        line,ok=current_line(name,await run('get_current_value',dict(tag_name=name)))
        available+=int(ok)
        lines.append(line)
    assess=bool(re.search(r'\b(?:well|performance|good|poor|bad|oscillat\w*|stable|tuned)\b',q,re.I))
    if assess:
        lines.append('Last 5 minutes • good sample count and range')
        for name in (base+'.SP',roles['Process variable'],roles['Control variable (output)']):
            if name!=base+'.SP':
                if not re.fullmatch(r'[a-zA-Z_]\w*',name):
                    continue
                scope=await run('get_tag_scope',dict(tag=name))
                if scope.get('scopes')!=['Controller'] or scope.get('revision_id')!=f['revision']:
                    lines.append(name+' • historian scope unverified')
                    continue
            r=await run('get_tag_statistics',dict(tag_name=name,minutes=5))
            if r.get('good_numeric_samples'):
                lines.append(f"{name} • {r['good_numeric_samples']}/{r['expected_samples']} good, {r['minimum']} to {r['maximum']}")
            else:
                lines.append(name+' • no verified history')
        lines.append('Tuning quality is undetermined. Ranges alone cannot establish tracking, overshoot or settling time. Check a known automatic-mode response against the operating target and tolerance.')
    lines.insert(1,f'{available} of {len(fields)} PID fields have fresh, good samples.')
    lines.append(ref['source_url'])
    return '\n'.join(lines),'partial' if assess or available<len(fields) else 'complete'


async def lookup_instances(op,run,evidence,parse):
    await run('search_program',dict(query=guard.canonical(op),kind='logic'))
    return (await guard.report(run,evidence,[(op,None)],parse,op))[:2]


async def route(q,turns,run,parse,evidence):
    """Handle unambiguous requests with fresh tools. Other questions use recent context."""
    q=q.strip()
    f=turns[-1]['focus'] if turns else {}
    if re.fullmatch(r'(?i)(?:which|what) (?:tag|routine|instruction|loop) (?:were|are) we (?:tracing|discussing|looking at)[?.]*',q):
        subject=f.get('tag') or f.get('location') or f.get('section') or f.get('op')
        return (('Previous subject: '+subject,'complete') if subject else ('Which subject do you mean?','partial'))
    if TUNE.search(q) and not re.search(r'\b(?:PID|PIDE)\b',q,re.I):
        if f.get('op')=='PID' and not re.search(r'\b(?:another|different|other)\b',q,re.I):
            return await tuning(q,f,run,parse)
        if PRONOUN.search(q) or 'tuning parameters' in q.lower():
            return 'Which loop do you mean? Locate a specific PID instance to check its recorded tuning fields.','partial'
    if re.fullmatch(r'(?i)(?:what (?:did I ask|was my (?:last|previous) question)|repeat my last question)\??',q):
        return (('Your previous question was “'+turns[-1]['question']+'”','complete') if turns else
                ('There is no earlier question in this conversation.','partial'))
    if re.fullmatch(r'(?i)(?:what (?:is|was)|show|which is) (?:its |the |that )?(?:input|output|destination|source|process variable|control variable)(?: tag)?[?.]*',q) and f.get('entry'):
        row=await run('get_program_entry',dict(entry_id=f['entry'],revision_id=f['revision']))
        if row.get('error') or row.get('revision_id')!=f['revision']:
            return 'The indexed location could not be rechecked.','partial'
        return (await guard.report(run,evidence,[(f['op'],None)],parse,f['op']))[:2]
    section=f.get('section') or f.get('location','').split('/rung ')[0]
    if section and not (f.get('roles') and 'used' in q.lower()) and re.fullmatch(r'(?i)(?:who|what) calls (?:it|this|that|this routine)|where is (?:it|this routine) (?:called|used)|what does it call',q.rstrip('?.!')):
        r=await run('get_graph_routine_links',dict(query=section))
        if r.get('error'):
            return 'Routine graph unavailable.','partial'
        side='source' if q.lower().startswith('what does') else 'target'
        links=[x for x in r.get('links',[]) if x[side]==section or x[side].startswith(section+'/')]
        if not links:
            return 'No exact routine links verified on this graph page for '+section,'partial'
        lines=['Offline links for '+section+' \u00b7 execution is unverified.']
        lines.extend(x['source']+' -> '+x['target']+' ('+x['relation']+')' for x in links)
        if r.get('next_offset'):
            lines.append('Additional graph matches may exist.')
        return '\n'.join(lines),'partial' if r.get('next_offset') else 'complete'
    if section and re.fullmatch(r'(?i)(?:what(?: is|.s) in (?:it|there)|what instructions (?:are in it|does it use)|show (?:its |the )?(?:rungs|logic|instructions|contents)|next page|show more)',q.rstrip('?.!')):
        more=q.lower().startswith(('next','show more'))
        if more and 'page' not in f:
            return 'No further section page is available.','partial'
        r=await run('get_program_section',dict(section=section,offset=f.get('page',0) if more else 0))
        if not r.get('entries'):
            return 'No indexed entries verified in '+section,'partial'
        lines=[section+' \u00b7 '+r['revision_id'][:12]]
        for row in r['entries']:
            lines.append(row['kind']+' \u00b7 '+row['location'])
        ops,_=guard.source_calls(evidence,parse)
        _,refs,missing=await guard.references(run,[(op,None) for op in ops])
        lines.extend(refs)
        if r.get('next_offset'):
            lines.append('Ask ?next page? to continue.')
        return '\n'.join(lines),'partial' if missing or r.get('next_offset') else 'complete'
    target=f.get('tag')
    role=re.search(r'\b(output|input|destination|source|process variable|control variable)(?: tag)?\b',q,re.I)
    if role and f.get('roles'):
        key=role[1].lower()
        labels={'output':('Control variable (output)','Destination','Quotient destination','Remainder destination'),
                'input':('Process variable','Source'),'control variable':('Control variable (output)',)}
        target=next((f['roles'][k] for k in labels.get(key,(key.capitalize(),)) if k in f['roles']),None)
    if f.get('roles') and not target:
        target=f['roles'].get('PID control structure') or f['roles'].get('Bit')
    explicit=re.fullmatch(r'(?i)(?:show|find|look up|search for|tell me about|explain) (?:the )?(tag|routine|program|aoi|udt|task) ('+TAG+r')[?]*',q)
    if explicit and explicit[1].lower()!='tag':
        result=await run('search_program',dict(query=explicit[2],kind=explicit[1].lower()))
        matches=[r for r in result.get('matches',[]) if r.get('name','').casefold()==explicit[2].casefold()]
        if not matches:
            return 'No exact match verified on this page of the indexed program.','partial'
        return ('Offline revision '+result['revision_id'][:12]+'\n'+'\n'.join(r['location'] for r in matches),
                'partial' if result.get('next_offset') else 'complete')
    used=re.fullmatch(r'(?i)(?:where (?:is|was)|what (?:writes to|writes|reads|uses|drives)|show (?:references|dependencies) (?:to|for)) (?:the |tag )?('+TAG+r')(?: (?:used|referenced|written|read|calculated|set|written to))?[?.]*',q)
    current=re.fullmatch(r"(?i)(?:what(?:'s| is) (?:the )?(?:current |latest )?value of |show (?:the )?(?:current |latest )?value of |current value of )("+TAG+r')[?.]*',q)
    history=re.fullmatch(r'(?i)(?:show |what about |over |for |the |last |past |trend |history |its |it |statistics )*(\d+) (?:min|minute)s?[?.!]*',q)
    if explicit or used or current:
        name=(explicit[2] if explicit else (used or current)[1])
        if name.lower() not in ('it','that','this','them','there'):
            target=name
    wants_value=current or re.fullmatch(r"(?i)(?:what(?:'s| is)|show|read) (?:its|the|that) (?:current |latest )?(?:value|reading)(?: now)?[?.]*",q)
    if used and used[1].lower() in ('it','this','that') and f.get('op') and not target:
        return await lookup_instances(f['op'],run,evidence,parse)
    direction=re.search(r'\b(writes?|written|writers?|drives|sets|reads?|readers?|input|output)\b',q,re.I)
    usage=bool(re.fullmatch(r'(?i)(?:is|was) (?:that tag|it|this tag) (?:an? )?(?:input|output)(?: (?:to|of|for) (?:any |other |any other )?instructions?)?[?.!]*',q))
    if not (explicit or used or usage or wants_value or (history and target)):
        return None
    if not target or not re.fullmatch(TAG,target) or target.lower() in ('it','this','that'):
        return 'Which tag do you mean? Give its name or scoped path.','partial'
    if wants_value:
        line,ok=current_line(target,await run('get_current_value',dict(tag_name=target)))
        return 'Historian cache • '+line,'complete' if ok else 'partial'
    if history:
        if not 1<=int(history[1])<=1440:
            return 'Specify 1 to 1440 minutes.','partial'
        r=await run('get_tag_statistics',dict(tag_name=target,minutes=int(history[1])))
        if not r.get('good_numeric_samples'):
            return target+' • no good numeric samples verified for this window.','partial'
        return (f"{target} • {r['from_utc']} to {r['to_utc']}\n"
                f"Good samples {r['good_numeric_samples']}/{r['expected_samples']} • min {r['minimum']} • mean {r['average']} • max {r['maximum']}",
                'complete' if r['good_numeric_samples']==r['expected_samples'] else 'partial')
    result=await run('get_tag_dependencies',dict(tag=target))
    if result.get('error'):
        return 'Unable to verify dependencies for '+target,'partial'
    ops,_=guard.source_calls(evidence,parse)
    rows,_,missing=await guard.references(run,[(op,None) for op in ops])
    lines=[f"{target} • indexed candidates • {result['revision_id'][:12]}"]
    desired=None
    if direction and (used or usage):
        desired='read' if direction[1].lower().startswith(('read','input')) else 'write'
    hits=0
    uncertain=[]
    for item in result.get('matches',[]):
        labels=[]
        for operand in item.get('operands',[]):
            op=operand['instruction']
            role=operand.get('role','')
            if not rows.get(op) or role=='unclassified_reference':
                continue
            if desired and desired not in role:
                continue
            labels.append(op+' '+role.replace('_',' '))
        if labels:
            hits+=1
            lines.append(item['location']+' | '+', '.join(dict.fromkeys(labels)))
        elif not item.get('operands') or any(x.get('role')=='unclassified_reference' or not rows.get(x['instruction'])
                                            for x in item['operands']):
            uncertain.append(item['location'])
    if not hits:
        lines.append('No classified '+((desired+' ') if desired else '')+'candidate on this page.')
        missing=True
    if uncertain:
        lines.append('Unclassified references: '+', '.join(uncertain))
        missing=True
    if missing:
        lines.append('Missing semantics: '+', '.join(op for op in ops if not rows.get(op)))
    if result.get('next_offset') or result.get('scan_truncated'):
        lines.append('More matches may exist. Narrow the question by routine or scope.')
        missing=True
    lines.append('Candidate references do not establish execution or live causation.')
    return '\n'.join(lines),'partial' if missing else 'complete'


async def timer_report(q,focus,run,parse):
    """Recognize only a complete, simple self-resetting TON and nearby ADD calls."""
    match=re.fullmatch(r'(?i)(?:what does|can you see|explain|show me|tell me about|how does) (?:the )?'
        r'([a-z_]\w*)(?:\.DN)?(?: do| execute| work| trigger| control)?[.?! ]*'
        r'(?:(?:can you see|what about|show me) (?:the )?ADD(?: instruction)?[.?! ]*)?',q)
    name=match[1] if match else None
    if re.fullmatch(r'(?i)(?:explain (?:to me )?what it does|what does it do|how does it work|what about the add(?: instruction)?)[?.!]*',q):
        name=focus.get('tag')
    if not name or not re.fullmatch(r'(?i)\w*timer\w*',name) or name.upper()=='TIMER':
        return None
    scope=await run('get_tag_scope',dict(tag=name))
    if not scope.get('scopes'):
        return None
    if len(scope['scopes'])!=1:
        return 'Which scope should I use for '+name+'? Multiple declarations are indexed.','partial'
    rev=scope['revision_id']
    found=await run('find_program_references',dict(tag=name))
    if found.get('revision_id')!=rev or found.get('next_offset') is not None:
        return 'I could not verify all references for '+name+' in one revision.','partial'
    rungs=[r for r in found['matches'] if r['kind']=='rung']
    if not 1<=len(rungs)<=5:
        return 'I found the tag but could not isolate a short set of ladder references for '+name+'.','partial'
    simple=[]
    locations=[]
    for item in rungs:
        data=await run('get_program_entry',dict(entry_id=item['entry_id'],revision_id=rev))
        if data.get('revision_id')!=rev or data.get('next_offset') is not None:
            return 'Incomplete timer rung. No sequence inferred.','partial'
        row=data['entry']
        code=row['text'].splitlines()[0]
        if re.search(r'\b'+re.escape(name)+r'\b',code,re.I):
            locations.append(row['location'])
        if re.fullmatch(r'XIO\('+re.escape(name)+r'\.DN\)TON\('+re.escape(name)+r',[^(),]+,[^(),]+\);',re.sub(r'\s+','',code),re.I):
            simple.append(row)
    if len(simple)!=1:
        return 'Indexed references for '+name+': '+', '.join(locations)+'. I could not verify a unique self-resetting TON pattern.','partial'
    row=simple[0]
    refs,_,missing=await guard.references(run,[('XIO',None),('TON','DN')])
    if missing or not refs['TON'].get('members',{}).get('DN'):
        return 'Timer instruction evidence incomplete. No behavior inferred.','partial'
    lines=[f"{name} is a self-resetting on-delay timer on {row['location']}.",
           f"While {name}.DN is clear, XIO enables TON. At completion TON sets .DN. On the next evaluation, if .DN is still set, XIO disables TON and the timer resets. It can start again on the following evaluation."]
    partial=any(r['kind']!='rung' for r in found['matches'])
    unresolved=set(locations)-{row['location']}
    contact_ref=None
    if scope['scopes']==['Controller']:
        pre=await run('get_current_value',dict(tag_name=name+'.PRE'))
        value,good=current_line(name+'.PRE',pre)
        lines.append(value+' (ms)' if good and refs['TON']['members'].get('PRE') else 'No fresh verified preset. The period is unknown.')
    section=row['section']
    adds=await run('search_program',dict(query='ADD',kind='rung',section=section))
    add_ref=guard.verified(await run('get_instruction_semantics',dict(instruction='ADD')),'ADD')
    if 'ADD' not in guard.LADDER_OPERANDS:
        add_ref=None
    shown=0
    if adds.get('revision_id')==rev and add_ref:
        partial |= adds.get('next_offset') is not None
        for hit in adds.get('matches',[]):
            if hit['section']!=section or hit['body_chars']>len(hit['preview']):
                partial=True
                continue
            code=hit['preview'].splitlines()[0].strip()
            for op,args in parse(code):
                if op!='ADD' or len(args)!=3 or not all(args):
                    continue
                shown+=1
                addition=f"{args[0]} + {args[1]} in {args[2]}"
                if re.fullmatch(r'ADD\([^();]+\);',code,re.I):
                    lines.append(f"{hit['location']} has no contact on this rung. ADD stores {addition} whenever execution reaches it.")
                elif re.fullmatch(r'XIC\('+re.escape(name)+r'\.DN\)ADD\([^();]+\);',re.sub(r'\s+','',code),re.I):
                    contact_ref=guard.verified(await run('get_instruction_semantics',dict(instruction='XIC')),'XIC')
                    if not contact_ref:
                        lines.append('XIC reference unavailable. No condition inferred.')
                        partial=True
                        continue
                    unresolved.discard(hit['location'])
                    lines.insert(0,f"On {hit['location']}, XIC checks {name}.DN. If it is set when the rung is evaluated, ADD stores {addition}.")
                else:
                    lines.append(f"{hit['location']} contains ADD with additional logic. The enabling conditions are unverified.")
                    partial=True
    else:
        partial=True
    if unresolved:
        lines.append('Other timer references need review: '+', '.join(sorted(unresolved)))
        partial=True
    if contact_ref:
        lines.append(contact_ref['source_url'])
    if not shown and re.search(r'\badd\b',q,re.I):
        lines.append('No complete ADD verified in the inspected routine.')
        partial=True
    lines.append('Indexed revision '+rev[:12]+'. Live execution is unverified.')
    lines.extend(r['source_url'] for r in [refs['TON'],refs['XIO'],add_ref if shown else None] if r)
    return '\n'.join(lines),'partial' if partial else 'complete'
