"""Bounded, read-only searches of the pinned source index. No model-generated SQL."""
import re
from collections import Counter
from xml.etree import ElementTree as ET

import instruction_guard as guard
from instruction_library import KNOWN, canonical
from graph_model import invocations, QUOTED

PAGE = 12
IDENT = r'[A-Za-z_]\w*'
WORDS = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split()
NUM = {word: i for i, word in enumerate(WORDS)}
for i, word in enumerate('twenty thirty forty fifty sixty seventy eighty ninety'.split(), 2):
    NUM[word] = i * 10
    for j in range(1, 10):
        NUM[word+' '+WORDS[j]] = i * 10 + j
NUMBER = r'(?:\d{1,6}|'+'|'.join(k.replace(' ', '[ -]') for k in sorted(NUM, key=len, reverse=True))+r')\b'
SCOPE = r'(program|routine|aoi)'
KEYWORDS = {'IF','FOR','AND','OR','NOT','XOR','MOD'}


def number(value):
    return int(value) if value.isdecimal() else NUM[value.lower().replace('-', ' ')]


def filters(text):
    """Consume explicit scope phrases only, never use filler words as operand filters."""
    scope = {}
    def take(m):
        kind, name = (m[1],m[2]) if m[1] else (m[4],m[3])
        kind = kind.lower()
        if kind in scope and scope[kind].casefold()!=name.casefold():
            scope['conflict'] = True
        scope[kind] = name
        return ' '
    text = re.sub(r'(?i)\b(?:(?:in|of|from|within|inside|under|for|on)\s+)?(?:the\s+)?(?:'
                  + SCOPE + r'(?:\s*[:=]\s*|\s+)(' + IDENT + r')|'
                  r'(?!(?:show|find|me|see|read|in|of|the|explain|display|search|list|for|from|within|and)\b)('
                  + IDENT + r')\s+' + SCOPE + r')\b', take, text)
    return ' '.join(text.split()),scope


def request(question, focus):
    text=' '.join(question.strip().rstrip('?.!').replace('’',"'").split())
    prev=focus.get('logic_search')
    if prev:
        if re.fullmatch(r'(?i)(?:show |give me )?(?:more|next(?: page| results)?|continue)',text):
            return dict(prev,offset=focus['next']) if focus.get('next') is not None else {'issue':'No further results for this search.'}
        if re.fullmatch(r'(?i)(?:what does (?:it|that|this rung) do|explain (?:it|that|this rung)|show (?:the )?(?:code|logic)|how many(?: are there)?)',text):
            return dict(prev)
        m=re.fullmatch(r'(?i)(?:show )?(next|previous|prior) rung',text)
        if m and prev.get('rung') is not None:
            n=prev['rung']+(1 if m[1].lower()=='next' else -1)
            return dict(prev,rung=n) if n>=0 else {'issue':'No rung before rung 0.'}
        m=re.fullmatch(r'(?i)(?:what about|how about|and|show) ('+NUMBER+r')',text)
        if m and prev.get('rung') is not None:
            return dict(prev,rung=number(m[1]))
        m=re.fullmatch(r'(?i)(?:what about|how about|and) ('+IDENT+r')(?: functions?| instructions?)?',text)
        if m and m[1].upper() in KNOWN:
            return dict(prev,op=canonical(m[1].upper()),rung=None,offset=0)
    text=re.sub(r'(?i)^(?:please |can you |could you |would you |you can\'t |can\'t you |why can\'t you )+', '',text)
    text=re.sub(r'(?i)\b(?:in|of|from) (?:the |my |our )?(?:plc )?program$', '',text)
    text=re.sub(r'(?i)\ball of the\b','all',text)
    text=re.sub(r'(?i)\b(?:program:)?('+IDENT+r')/('+IDENT+r')\b',r'program \1 routine \2',text)
    body,scope=filters(text)
    if not scope:
        bare=re.search(r'(?i)\b(?:in|of|from|within) (?:the )?('+IDENT+r')(?= do$|$)',body)
        if bare and bare[1].upper() not in KNOWN and bare[1].lower() not in ('it','them','this','that','there'):
            scope['area']=bare[1]
            body=(body[:bare.start()]+body[bare.end():]).strip().replace('  ',' ')
        short=re.fullmatch(r'(?i)((?:(?:show(?: me)?|explain|see|find|read) )?)('+IDENT+r') (rung .+)',body)
        if short and short[2].lower() not in ('the','next','previous','show','see','explain','find','read','and','about','does','me'):
            scope['routine']=short[2]
            body=short[1]+short[3]
    if scope.pop('conflict',False) or ('program' in scope and 'aoi' in scope):
        return {'issue':'Please choose one program or AOI and one routine.'}
    if prev and scope and re.fullmatch(r'(?i)(?:only|just|what about|how about|and|show|)',body):
        saved=dict(prev)
        saved.pop('area',None)
        if 'program' in scope or 'aoi' in scope:
            saved.pop('program',None)
            saved.pop('aoi',None)
        return dict(saved,**scope,offset=0)
    m=re.fullmatch(r'(?i)(?:(?:see|show|find|locate|display|explain|read|what does|what is on|what is|what about|how about|and|go to)(?: me)? )?(?:the )?rung *(?:number |#)?('+NUMBER+r')(?: do)?',body)
    if m:
        if prev and not scope:
            scope={k:v for k,v in prev.items() if k in ('program','routine','aoi')}
        return dict(scope,rung=number(m[1]),offset=0)
    body=re.sub(r'(?i)\b(?:are there any|are there|do we have|do you see|where (?:is|are)|where do we use|how many|what does|list|show(?: me)?|find|locate|see|search for|explain|describe)\s+', '',body,count=1)
    m=re.fullmatch(r'(?i)(?:(?:all|any|the|every|each) )*(?:(?:uses|instances|occurrences) of )?'
                   r'(?:(?:instruction|function) )?('+IDENT+r')(?: (?:instructions?|functions?|calls?|instances?|blocks?|occurrences?))?'
                   r'(?: (?:do|used|do we have|are there|are used|is used))?',body)
    if not m:
        return None
    key=m[1].upper()
    if key not in KNOWN and key.endswith('S') and key[:-1] in KNOWN:
        key=key[:-1]
    if key not in KNOWN and not re.search(r'(?i)\b(?:functions?|instructions?|opcodes?)\b',body):
        return None
    if key in {'THE','ALL','ANY','MY','PLC','IT','THAT','THIS','WHAT','WHICH','SUPPORTED','LIBRARY','UNKNOWN',
               'INSTRUCTIONS','INSTRUCTION','FUNCTION','FUNCTIONS','OPCODES'}:
        return None
    if not (scope or re.search(r'(?i)\b(?:find|list|search|locate|occurrences?|where|how many|instances?|used|show|see|are there|do we have|all)\b',text)):
        return None
    if key in {'AND','OR','NOT','FOR','IF','ADD','MOVE','SIZE','LIMIT','LOWER'} and not (m[1].isupper() or m[1].upper()!=key or re.search(r'(?i)\b(?:instructions?|functions?|calls?|instances?|blocks?|occurrences?|all|any)\b',text)):
        return None
    return dict(scope,op=canonical(key),offset=0)


def select_sections(rows, spec):
    sections=set()
    for r in rows:
        parent,sep,routine=r['section'].partition('/')
        if not sep:
            continue
        if spec.get('area') and spec['area'].casefold() not in (parent.partition(':')[2].casefold(),routine.casefold()):
            continue
        if any(k in spec and parent.casefold()!=f"{k}:{spec[k]}".casefold() for k in ('program','aoi')):
            continue
        if spec.get('routine') and routine.casefold()!=spec['routine'].casefold():
            continue
        sections.add(r['section'])
    return sections


def scan(rows,spec):
    """Count every matching site before slicing the response page."""
    sections=select_sections(rows,spec)
    rung=spec.get('rung')
    op=spec.get('op')
    if not sections:
        return dict(issue='No matching indexed scope. Check the program and routine names.')
    ambiguous_area=spec.get('area') and any(s.split('/')[1].casefold()==spec['area'].casefold() for s in sections)
    if len(sections)>1 and (rung is not None or spec.get('routine') or ambiguous_area):
        return dict(issue='Which routine? '+', '.join(sorted(sections)[:14]))
    hits=[]
    skipped=0
    counts=Counter()
    def add(r,kind,code,ops):
        counts[kind]+=1
        if spec['offset']<counts.total()<=spec['offset']+PAGE:
            hits.append(dict(location=r['location'],kind=kind,code=code[:1000],ops=ops[:16],
                             clipped=len(code)>1000 or len(ops)>16))
    comments=set()
    for r in rows:
        if r['section'] not in sections:
            continue
        kind=r['kind']
        if rung is not None and (kind!='rung' or r['location']!=r['section']+'/rung '+str(rung)):
            continue
        if r['body'] is None:
            skipped+=1
            continue
        code=r['body'].strip()
        if kind=='rung':
            spans=[]
            calls,ok=invocations(code,spans)
            if not ok:
                skipped+=1
                continue
            if rung is not None:
                add(r,kind,code,[canonical(name) for name,_ in calls])
            else:
                for (name,args),(start,stop) in zip(calls,spans):
                    if canonical(name)==op:
                        add(r,kind,code[start:stop],[op])
        elif kind=='st_line':
            comment=r['section'] in comments
            clean=QUOTED.sub(lambda m:' '*len(m[0]),code)
            parts=[]
            i=0
            for t in re.finditer(r'\(\*|\*\)|//',clean):
                if comment:
                    if t[0]=='*)':
                        i=t.end()
                        comment=False
                else:
                    parts.append(clean[i:t.start()])
                    if t[0]=='//':
                        i=len(clean)
                        break
                    comment=True
            if not comment:
                parts.append(clean[i:])
                comments.discard(r['section'])
            else:
                comments.add(r['section'])
            clean=' '.join(parts)
            for token in re.finditer(r'(?<![\w.])([a-zA-Z_]\w*)\b',clean):
                if canonical(token[1].upper())==op and (op in KEYWORDS or clean[token.end():].lstrip().startswith('(')):
                    add(r,kind,code,[op])
        elif kind=='fbd_element':
            try:
                node=ET.fromstring(code)
            except ET.ParseError:
                skipped+=1
                continue
            if node.tag in ('Block','AddOnInstruction','Function') and canonical(node.get('Type','').upper())==op:
                add(r,kind,op+' '+node.get('Operand',''),[op])
    skipped+=len(comments)
    total=counts.total()
    if rung is not None and total>1:
        return dict(issue='Duplicate indexed rung numbers. No unique rung selected.')
    start=spec['offset']
    return dict(total=total,counts=dict(counts),skipped=skipped,
                page=hits,next_offset=start+PAGE if start+PAGE<total else None,
                section=next(iter(sections)) if len(sections)==1 else None)


async def search(historian,revision,spec):
    # Read only code and locations. Comments follow the first line of an indexed rung.
    rows=await historian.query("""WITH source AS (
        SELECT entry_id,kind,section,location,
               CASE WHEN kind='rung' THEN split_part(body,chr(10),1) ELSE body END AS code
        FROM plc_program.entries WHERE revision_id=%s
        AND kind IN ('rung','st_line','fbd_element')
        ORDER BY entry_id LIMIT 20001
    ), bounded AS (
        SELECT *,sum(octet_length(code)) OVER () AS bytes FROM source
    ) SELECT kind,section,location,bytes,CASE WHEN bytes<=16000000 AND length(code)<=65536 THEN code END AS body
      FROM bounded ORDER BY entry_id""",(revision,))
    if len(rows)>20000 or (rows and rows[0]['bytes']>16000000):
        return dict(issue='The source exceeds the search limit. No complete count available.')
    return dict(scan(rows,spec),revision=revision)


def explain(hit,refs):
    """Only interpret complete flat patterns with verified references."""
    code=hit['code']
    if hit['kind']!='rung' or hit['clipped'] or not all(refs.get(k) for k in hit['ops']):
        return ''
    spans=[]
    calls,valid=invocations(code,spans)
    if not valid or not calls or re.sub(r'\s+','',code)!=''.join(re.sub(r'\s+','',code[a:b]) for a,b in spans)+(';' if code.endswith(';') else ''):
        return ''
    ops=[canonical(k) for k,_ in calls]
    args=calls[-1][1]
    if ops==['CPT'] and len(args)==2 and all(args):
        return f"When enabled, CPT evaluates {args[1]} and stores the result in {args[0]}."
    if ops==['MOVE'] and len(args)==2 and all(args):
        return f"When enabled, MOVE copies {args[0]} into {args[1]}."
    comparisons={'GT':'>','LT':'<','GE':'>=','LE':'<=','EQ':'=','NE':'!='}
    if len(ops)==2 and ops[0] in comparisons and ops[1]=='MOVE' and len(calls[0][1])==len(args)==2:
        a,b=calls[0][1]
        action=f"If {a} {comparisons[ops[0]]} {b}, MOVE copies {args[0]} into {args[1]}."
        if a and b and [b,a]==args and ops[0] in ('GT','LT'):
            bound='upper' if ops[0]=='GT' else 'lower'
            return action+f" This rung sets the {bound} limit for {a}."
        return action+' Otherwise this MOVE does not write.'
    if len(ops)==2 and ops[0] in ('XIC','XIO') and ops[1]=='ADD' and len(calls[0][1])==1 and len(args)==3:
        state='set' if ops[0]=='XIC' else 'clear'
        return f"If {calls[0][1][0]} is {state}, ADD stores {args[0]} + {args[1]} in {args[2]}."
    return ''


async def answer(spec,focus,run,evidence):
    if 'issue' in spec:
        return spec['issue'],'partial'
    result=await run('search_indexed_logic',dict(spec=spec))
    if result.get('error') or result.get('issue'):
        if result.get('revision'):
            evidence[0]['binding']=dict(logic_search=spec,revision=result['revision'])
        return result.get('issue','Indexed search unavailable. No result verified.'),'partial'
    revision=result['revision']
    if focus.get('logic_search') and focus.get('revision')!=revision:
        return 'The imported revision changed. Please repeat the search with an explicit scope.','partial'
    hits=result['page']
    op=spec.get('op')
    rung=spec.get('rung')
    ops=[op] if op else list(dict.fromkeys(k for h in hits for k in h['ops']))
    refs,_,missing=await guard.references(run,[(k,None) for k in ops])
    total=result['total']
    limited=bool(result['skipped'])
    lines=[]
    if rung is not None:
        if not hits:
            return f"Rung {rung} could not be verified in {result['section']} (indexed revision {revision[:12]}).",'partial'
    else:
        scope=result['section'] or spec.get('program') or spec.get('aoi') or spec.get('area') or 'all indexed programs and AOIs'
        kinds={'rung':'Ladder','st_line':'Structured Text','fbd_element':'Function blocks'}
        detail=', '.join(f"{kinds[k]} {v}" for k,v in result['counts'].items())
        noun='match' if total==1 else 'matches'
        lines.append(f"{op} in {scope} | "+('at least ' if limited else '')+f"{total} indexed {noun}"+(f" ({detail})" if detail else ''))
        if total>PAGE:
            lines.append(f"Showing {spec['offset']+1} to {spec['offset']+len(hits)} of {total}.")
    for hit in hits:
        lines.append(hit['location']+'   '+hit['code']+(' [truncated]' if hit['clipped'] else ''))
        if len(hits)==1:
            explanation=explain(hit,refs)
            if explanation:
                lines.append(explanation)
    if result['next_offset'] is not None:
        lines.append('Ask "next page" for more matches.')
    if limited:
        lines.append(f"{result['skipped']} entries could not be parsed. Counts may be incomplete.")
    if any(h['clipped'] for h in hits):
        limited=True
        lines.append('Some source or instruction lists were shortened.')
    for name in ops[:16]:
        ref=refs.get(name)
        if ref:
            lines.append(f"{name} | {ref['summary']}\n{ref['source_url']}")
        else:
            lines.append(f"No verified reference available for {name}. Behavior and operand roles unknown.")
    if len(ops)>16:
        lines.append('Instruction reference limit reached. Narrow the request.')
    lines.append(f"Indexed revision {revision[:12]}. Live execution is unverified.")
    saved=dict(spec)
    if rung is not None and result['section']:
        saved.pop('area',None)
        parent,routine=result['section'].split('/',1)
        kind,name=parent.split(':',1)
        saved.update({kind.lower():name,'routine':routine})
    evidence[0]['binding']=dict(logic_search=saved,revision=revision,next=result['next_offset'])
    return '\n'.join(lines),'partial' if missing or limited else 'complete'
