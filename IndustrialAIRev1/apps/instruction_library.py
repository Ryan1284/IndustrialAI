"""Offline Rockwell references. Database rows take precedence for matching names."""
import re
from instruction_catalog import CATALOG, LAYOUTS, ALIASES, canonical

SOURCES = {
    'PIDE': 'https://literature.rockwellautomation.com/idc/groups/literature/documents/rm/1756-rm006_-en-p.pdf#page=67',
    'PID': 'https://www.rockwellautomation.com/en-id/docs/studio-5000-logix-designer/37-02/contents-ditamap/instruction-set/special-instructions/proportional-integral-derivative--pid-/using-pid-instructions.html',
    'ONS': 'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/37-02/contents-ditamap/instruction-set/bit-instructions1/one-shot--ons-1.html',
    'FAL': 'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/37-02/contents-ditamap/instruction-set/array-file-misc-instructions/file-arithmetic_logic-fal.html',
    'FFL': 'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/37-02/contents-ditamap/instruction-set/array--file--shift-instructions/fifo-load--ffl-.html',
    'FFU': 'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/37-02/contents-ditamap/instruction-set/array--file--shift-instructions/fifo-unload--ffu-.html',
    'SIZE': 'https://www.rockwellautomation.com/en-id/docs/studio-5000-logix-designer/37-02/contents-ditamap/instruction-set/array-file-misc-instructions/size-in-elements-size.html',
    'SWPB': 'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/37-02/contents-ditamap/instruction-set/move-logical-instructions/swap-byte--swpb-.html',
    'DTOS': 'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/37-02/contents-ditamap/instruction-set/ascii-conversion-instructions/dint-to-string-dtos.html',
    'STOD': 'https://www.rockwellautomation.com/en-in/docs/studio-5000-logix-designer/39-00/contents-ditamap/instruction-set/ascii-conversion-instructions/string-to-dint-stod.html',
    'LOWER': 'https://www.rockwellautomation.com/en-id/docs/studio-5000-logix-designer/37-00/contents-ditamap/instruction-set/ascii-conversion-instructions/lower-case-lower.html',
    'DELETE': 'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/39-00/contents-ditamap/instruction-set/ascii-string-instructions/string-delete--delete-.html',
    'INSERT': 'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/37-02/contents-ditamap/instruction-set/ascii-string-instructions/insert-string--insert-.html',
    'GSV': 'https://www.rockwellautomation.com/en-id/docs/studio-5000-logix-designer/37-00/contents-ditamap/instruction-set/input-output-instructions/get-and-set-system-data.html',
    'COP': 'https://www.rockwellautomation.com/en-gb/docs/studio-5000-logix-designer/38-01/contents-ditamap/instruction-set/array-file-misc-instructions/copy-synchronous-copy-file--cps-.html',
    'CPS': 'https://www.rockwellautomation.com/en-gb/docs/studio-5000-logix-designer/38-01/contents-ditamap/instruction-set/array-file-misc-instructions/copy-synchronous-copy-file--cps-.html',
    'FLL': 'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/39-00/contents-ditamap/instruction-set/array-file-misc-instructions/file-fill-fll.html',
    'BTD': 'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/39-00/contents-ditamap/instruction-set/move-logical-instructions/bit-field-distribute--btd-.html',
    'RES': 'https://www.rockwellautomation.com/en-no/docs/studio-5000-logix-designer/39-00/contents-ditamap/instruction-set/timer-and-counter-instructions/reset--res-.html',
    'MSG': 'https://www.rockwellautomation.com/en-mde/docs/studio-5000-logix-designer/37-02/contents-ditamap/instruction-set/input-output-instructions/message--msg-.html',
}

SUMMARIES = {
    'PIDE': ('Enhanced PID uses a velocity-form algorithm. In Structured Text use PIDE(loop) '
             'with a PID_ENHANCED tag. It is also a Function Block instruction, unavailable '
             'in ladder. Check control ownership, mode, PV quality, setpoint source, limits '
             'and update timing before interpreting an output. Mode requests alone do not '
             'establish the active mode.'),
    'PID': ('Classic PID is a separate instruction. Its ladder form takes a PID structure '
            'and separate process variable, tieback and control output operands. '
            'Its parameters are not interchangeable with PID_ENHANCED.'),
    'ONS': 'A rising rung condition passes for one execution. A storage bit tracks the prior condition and is initialized true on prescan.',
    'FAL': 'Evaluates an expression across a file. Mode, length and the control position determine which elements may be processed per execution.',
    'FFL': 'Loads a source into a FIFO using its control position. Check queue capacity and control state before inferring a change.',
    'FFU': 'Unloads the oldest queued item into the destination and shifts remaining items. Empty queues and control state affect execution.',
    'SIZE': 'Reports the element count for a selected dimension. Array capacity and the number of populated elements can differ.',
    'SWPB': 'Reorders bytes according to the selected order mode and stores the result. Mode is a selector, not a tag.',
    'DTOS': 'Produces decimal text from a numeric source in a destination string.',
    'STOD': 'Extracts an integer from numeric text. Verify the input characters and destination range before relying on the result.',
    'LOWER': 'Copies string content into a destination with alphabetic characters converted to lowercase.',
    'DELETE': 'Builds a destination string by omitting a requested character count at a starting position.',
    'INSERT': 'Forms the destination by inserting the second string into the first at the requested position.',
    'GSV': 'Retrieves a system attribute into a destination. Class, instance and attribute identify the information being requested.',
    'MSG': 'Transfers data through a configured message. Its control tag alone cannot establish the remote data path or successful completion.',
    'COP': 'Copies contiguous data without numeric conversion. Length is specified in destination elements. Source and destination widths matter.',
    'CPS': 'Performs a synchronous copy in destination element units. Synchronization here does not make separate historian reads atomic.',
    'FLL': 'Repeats a source value across a requested count of destination elements.',
    'BTD': 'Transfers a selected bit field into a destination at a specified bit offset. Other destination bits retain their prior values.',
    'RES': 'Resets a supported structure. Classic timers and counters clear accumulated value and status bits. Their preset is retained.',
}

PIDE_FIELDS = {
    'PV': 'Process measurement in engineering units.',
    'PVFault': 'Input indication of unreliable process feedback.',
    'PVEUMin': 'Lower end of the process measurement scale.',
    'PVEUMax': 'Upper end of the process measurement scale.',
    'SP': 'Effective setpoint in process units. Its source depends on mode and ownership.',
    'SPProg': 'Program setpoint when applicable outside cascade/ratio.',
    'SPOper': 'Operator setpoint when applicable outside cascade/ratio.',
    'SPCascade': 'Setpoint input for cascade or ratio operation.',
    'CV': 'Controller output expressed as a percentage.',
    'CVEU': 'Output converted from percent into the configured engineering scale.',
    'CVProg': 'Manual output specified by the program when it owns manual control.',
    'CVOper': 'Manual output from the operator when applicable. May track CV in other modes.',
    'CVHLimit': 'Upper output limit in percent. Its applicability depends on mode.',
    'CVLLimit': 'Lower output limit in percent. Its applicability depends on mode.',
    'E': 'Process error in process units. Sign follows ControlAction.',
    'ControlAction': 'True gives PV minus SP. False gives SP minus PV.',
    'ProgOper': 'True indicates program ownership. False indicates operator ownership.',
    'Auto': 'Automatic mode indication.',
    'Manual': 'Manual mode indication.',
    'CasRat': 'Cascade or ratio mode indication.',
    'Override': 'Override mode indication.',
    'Hand': 'Hand mode indication.',
    'DependIndepend': 'True selects the dependent equation. False selects independent gains.',
    'PGain': 'Proportional gain in independent form or controller gain in dependent form.',
    'IGain': 'Independent form uses inverse minutes. Dependent form uses minutes per repeat.',
    'DGain': 'Derivative parameter in minutes. Interpretation depends on equation form.',
    'TimingMode': '0 periodic, 1 oversample, 2 real-time sampling.',
    'DeltaT': 'Elapsed update interval used by the algorithm, in seconds.',
}

PID_SOURCE = 'https://www.rockwellautomation.com/en-us/docs/studio-5000-logix-designer/38-03/contents-ditamap/instruction-set/pid-structure.html'
SOURCES['PID'] = PID_SOURCE

FIELDS = {
    'PIDE': PIDE_FIELDS,
    'PID': {'SP':'Setpoint.', 'KP':'Proportional gain.', 'KI':'Integral parameter.',
            'KD':'Derivative parameter.', 'UPD':'Configured loop update time.',
            'MO':'Manual mode selection.', 'SWM':'Software manual selection.',
            'PE':'0 independent, 1 dependent gains.', 'CA':'0 uses SP minus PV, 1 uses PV minus SP.',
            'EN':'Enable status follows rung condition.', 'DB':'Deadband.',
            'MINS':'Low engineering scale.', 'MAXS':'High engineering scale.',
            'MINO':'Lower output limit in percent.', 'MAXO':'Upper output limit in percent.',
            'PV':'Scaled process variable.', 'OUT':'Output command in percent.'},
    'MSG': {'EN':'Enable status.', 'DN':'Completion indication.', 'ER':'Error indication.',
            'ERR':'Error code.', 'EXERR':'Extended error information.'},
}


# Positional schemas are independent of free-text summaries. Only bind exact forms.
LADDER_OPERANDS = {
    'PID': (('PID control structure', 'Process variable', 'Tieback',
             'Control variable (output)', 'PID master loop', 'Inhold bit', 'Inhold value'),
            'https://literature.rockwellautomation.com/idc/groups/literature/documents/pm/1756-pm010_-en-p.pdf#page=68')
}


# Published graph v4 builds have a fixed set of bundled semantic nodes.
GRAPH_V4_NAMES = frozenset(SUMMARIES)
for name, (url, summary) in CATALOG.items():
    SOURCES[name] = url
    SUMMARIES[name] = summary
    if name in LAYOUTS:
        LADDER_OPERANDS[name] = (LAYOUTS[name], url)


def reference(key):
    key = canonical(key)
    url = SOURCES[key]
    edition = ('1756-RM006P-EN-P, chapter 1' if key == 'PIDE' else
               '1756-RM006Q-EN-P' if '1756-rm006_' in url else
               '1756-PM007M-EN-P' if '1756-pm007_' in url else
               'Logix Designer ' + url.split('/studio-5000-logix-designer/')[1].split('/')[0].replace('-', '.'))
    return dict(instruction=key, summary=SUMMARIES[key], members=dict(FIELDS.get(key, {})),
                source_url=url, source_version=edition)


def merge_references(rows, key):
    key = canonical(key)
    entries = {r['instruction'].upper():r for r in rows}
    for name in SUMMARIES:
        if not key or name == key:
            entries.setdefault(name, reference(name))
    return [entries[name] for name in sorted(entries) if not key or name == key]


KNOWN = set(SUMMARIES) | set(ALIASES) | set('CTU TON TOF RTO CPT MUL NE NEQ COUNTER TIMER'.split())
LOOKUP = re.compile(r'\b('+'|'.join(sorted(KNOWN))+r')\b(?:\.([A-Z_]\w*))?',re.I)


COMMON = set('AND OR NOT IF FOR ADD MOVE LIMIT MID SUB DIV LOWER INSERT DELETE SIZE NE'.split())


def mentions(text):
    # Avoid routing English conjunctions, prepositions and ordinary verbs as instructions.
    for m in LOOKUP.finditer(text):
        if m[1].upper() in COMMON and not (
                m[1].isupper() or LOOKUP.fullmatch(text.strip().rstrip('?'))
                or re.match(r'\s*(?:\(|instruction\b|opcode\b|construct\b)',text[m.end():],re.I)
                or re.search(r'\b(?:instruction|opcode|construct|define|explain|what does|how does|what is|compare|vs|versus)\s+(?:the\s+)?$',text[:m.start()],re.I)
                or re.match(r'\s+(?:and|vs|versus)\s+',text[m.end():],re.I)):
            continue
        yield m


def reference_request(question):
    """Route explicit reference requests without consuming application questions."""
    q = question.strip()
    if re.search(r'\b(?:remember|archive[d]?|recall|where|online|running|my|our|now|latest|last|history|trend|live|revision|testbed|trace|used|configured|tune|tuning)\b',q,re.I):
        return None
    if re.fullmatch(r'(?:list|show)(?: all)?(?: the)? (?:supported )?(?:instruction library|instructions|instruction references)[?.]?',q,re.I):
        return []
    found = list(mentions(q))
    explicit = re.fullmatch(r'get_instruction_semantics\b\s*\(?\s*(?:instruction\s*=\s*)?["\x27]?([a-zA-Z_][a-zA-Z_0-9]*)?["\x27]?\s*\)?',q,re.I)
    if explicit:
        return [(explicit[1].upper(),None)] if explicit[1] else []
    if not found:
        return None
    # A mnemonic inside a longer tag path is not an explicit instruction query.
    if any(m.start() and q[m.start()-1] in './:' for m in found):
        return None
    if not (LOOKUP.fullmatch(q.rstrip('?')) or re.search(r'\b(explain|meaning|mean|what|how|define|compare|difference|versus|vs|describe|reference|tell me about|look up|show me)\b',q,re.I)):
        return None
    if all(m[1].upper() in ('INSERT','DELETE','LOWER','SIZE','NE') for m in found) and not re.search(r'\binstruction\b',q,re.I) and not LOOKUP.fullmatch(q):
        return None
    return list(dict.fromkeys((m[1].upper(),m[2].upper() if m[2] else None) for m in found))
