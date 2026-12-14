"""Offline PID_ENHANCED member subset and sheet-local L5X wire candidates."""
from collections import Counter, defaultdict
import xml.etree.ElementTree as ET

INPUTS = {
    **dict.fromkeys(('PV PVEUMin PVEUMax SPProg SPOper SPCascade SPHLimit SPLLimit '
                     'CVProg CVOper CVOverride CVInitValue CVEUMax CVEUMin CVHLimit CVLLimit '
                     'PGain IGain DGain OversampleDT').split(), 'REAL'),
    **dict.fromkeys(('PVFault CVFault CVInitReq ControlAction DependIndepend ProgAutoReq OperAutoReq '
                     'ProgManualReq OperManualReq ProgProgReq ProgOperReq OperProgReq OperOperReq '
                     'ProgCasRatReq OperCasRatReq ProgHandReq ProgOverrideReq').split(), 'BOOL'),
    'TimingMode':'DINT', 'RTSTime':'DINT', 'RTSTimeStamp':'DINT',
}
OUTPUTS = {
    **dict.fromkeys('CV CVEU SP E DeltaT EPercent PVPercent SPPercent'.split(), 'REAL'),
    **dict.fromkeys('ProgOper Auto Manual Hand CasRat Override CVInitializing CVHAlarm'.split(), 'BOOL'),
}
PINS = {name.upper():dtype for name,dtype in {**INPUTS,**OUTPUTS}.items()}


def pide(scope, operand, opkey, symbols, edge, warnings):
    root = symbols.resolve(scope,operand)
    if not root or symbols.nodes[root]['meta']['datatype'] != 'PID_ENHANCED' or symbols.nodes[root]['meta']['dimensions'] != ():
        warnings['pide_unresolved_structure'] += 1
        return False
    edge(opkey,root,'uses_structure')
    def member(name):
        return symbols.resolve(scope,operand+'.'+name)

    # Separate SP selection and CV scaling from main output calculation.
    # No claim that a particular owner/mode or input is active.
    def derived(sources, dest):
        target = member(dest)
        if target:
            edge(opkey,target,'derived_member')
            for name in sources.split():
                src = member(name)
                if src:
                    edge(src,target,'pide_candidate')

    derived('SPProg SPOper SPCascade SPHLimit SPLLimit ProgOper CasRat','SP')
    derived('PV SP ControlAction','E')
    derived('TimingMode OversampleDT RTSTime RTSTimeStamp','DeltaT')
    derived('CV CVEUMax CVEUMin','CVEU')
    for name in ('PV PVFault PVEUMin PVEUMax SP E CVProg CVOper CVOverride CVFault CVInitReq '
                 'CVInitValue CVHLimit CVLLimit PGain IGain DGain DependIndepend DeltaT '
                 'ControlAction ProgOper Auto Manual Hand CasRat Override').split():
        src = member(name)
        if src:
            edge(src,opkey,'read_candidate')
    if (out := member('CV')):
        edge(opkey,out,'write_candidate')
    return True


def fbd(rows, symbols, node, edge, warnings):
    """Scope IDs to a sheet. No cross-sheet inference or synthetic pins."""
    sheets = defaultdict(list)
    for row in rows:
        if row['kind']=='fbd_element':
            sheets[row['location'].rsplit('/',1)[0]].append(row)
    for sheet, elements in sheets.items():
        scope = sheet.partition('/')[0]
        ids, wires, blocks = {}, [], {}
        for row in elements:
            text = row['body']
            if len(text)>200000 or '<!' in text:
                warnings['unsupported_fbd_element'] += 1
                continue
            try:
                part = ET.fromstring(text)
            except ET.ParseError:
                warnings['malformed_fbd_element'] += 1
                continue
            if part.tag == 'Wire':
                wires.append(part.attrib)
                continue
            ident = part.get('ID','')
            if not ident.isdecimal():
                warnings['unsupported_fbd_element'] += 1
                continue
            if ident in ids:
                ids[ident] = None
                warnings['duplicate_fbd_id'] += 1
                continue
            ids[ident] = (part,row)
        for ident, item in ids.items():
            if not item:
                continue
            part,row = item
            if part.tag in ('IRef','ORef'):
                continue
            if part.tag != 'Block' or part.get('Type','').upper()!='PIDE' or not part.get('Operand'):
                warnings['unsupported_fbd_element'] += 1
                continue
            opkey = node('op:'+str(row['entry_id'])+':0','instruction','PIDE',
                         row['location'],'PIDE('+part.get('Operand')+')',language='FBD')
            edge(opkey,'sem:PIDE','instruction_semantics')
            if pide(scope,part.get('Operand'),opkey,symbols,edge,warnings):
                blocks[ident] = part.get('Operand')

        def endpoint(ident, pin, source):
            item = ids.get(ident)
            if not item:
                return
            part,_ = item
            if ident in blocks:
                choices = OUTPUTS if source else INPUTS
                if pin.upper() in {name.upper() for name in choices}:
                    return symbols.resolve(scope,blocks[ident]+'.'+pin)
            elif part.tag == ('IRef' if source else 'ORef') and pin.upper() in ('', 'IN' if source else 'OUT'):
                return symbols.resolve(scope,part.get('Operand',''))

        destinations = Counter((w.get('ToID'),w.get('ToParam','').upper()) for w in wires)
        for wire in wires:
            tid, pin = wire.get('ToID'),wire.get('ToParam','')
            if destinations[tid,pin.upper()] != 1:
                warnings['ambiguous_fbd_destination'] += 1
                continue
            src = endpoint(wire.get('FromID'),wire.get('FromParam',''),True)
            dst = endpoint(tid,pin,False)
            if src and dst:
                edge(src,dst,'fbd_wire_candidate')
            else:
                warnings['unresolved_fbd_wire'] += 1
