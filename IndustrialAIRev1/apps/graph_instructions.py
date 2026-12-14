"""Ladder operand positions from Rockwell 1756-RM014, pp. 212-222.
Positions describe candidate accesses only. No instruction is executed.
"""
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Layout:
    count: int
    dest: int
    length: int | None = None
    bits: bool = False


LAYOUTS = {
    **dict.fromkeys(('DTOS','STOD','LOWER'), Layout(2,1)),
    **dict.fromkeys(('DELETE','INSERT'), Layout(4,3)),
    'SWPB': Layout(3,2),
    **dict.fromkeys(('ABS','NEG','NOT'), Layout(2,1)),
    **dict.fromkeys(('AND','OR','XOR','CONCAT'), Layout(3,2)),
    'MID': Layout(4,3),
    **dict.fromkeys(('COP','CPS','FLL'), Layout(3,1,2)),
    'BTD': Layout(5,2,4,True),
}
RESET = {
    'COUNTER': ('ACC','CU','CD','DN','OV','UN'),
    'TIMER': ('ACC','EN','TT','DN'),
}


def describe(layout, args, meta, warnings):
    if len(args) != layout.count or not all(args):
        warnings['bad_operand_count'] += 1
        return False
    if layout.length is None:
        return True
    length = args[layout.length]
    if length.isdecimal() and not length.strip('0'):
        warnings['zero_length'] += 1
        return False
    meta['length_operand'] = length
    if layout.bits:
        meta.update(source_bit=args[1], destination_bit=args[3], extent='partial_word')
        warnings['bit_range_unexpanded'] += 1
    else:
        meta['extent'] = 'start_operands_only'
        warnings['range_unexpanded'] += 1
    return True

def fixed_range(op, args, scope, symbols):
    """Return pairwise static element operands only for proven compatible spans."""
    if op not in ('COP','CPS','FLL') or len(args)!=3 or not re.fullmatch(r'[1-9][0-9]?',args[2]):
        return
    count = int(args[2])
    if count > 64:
        return

    def span(arg):
        m = re.fullmatch(r'([a-zA-Z_]\w*(?:\.[a-zA-Z_]\w*)*)\[(\d{1,9})\]',arg)
        if not m:
            return
        try:
            base = symbols.lookup(scope,m[1])
        except ValueError:
            return
        meta = symbols.nodes[base]['meta']
        dims = meta['dimensions']
        start = int(m[2])
        if not dims or len(dims)!=1 or start+count>dims[0] or meta['datatype'] not in (
                'SINT','INT','DINT','LINT','USINT','UINT','UDINT','ULINT','REAL','LREAL'):
            return
        return base,meta['datatype'],[f'{m[1]}[{start+i}]' for i in range(count)]

    dest = span(args[1])
    if not dest:
        return
    if op == 'FLL':
        sources = [args[0]]*count
    else:
        source = span(args[0])
        if not source or source[1]!=dest[1] or source[0]==dest[0]:
            return
        sources = source[2]
    return list(zip(sources,dest[2]))
