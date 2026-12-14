"""Resolve indexed declarations without reading PLC exports or live values."""
import re
from graph_process import PINS
from collections import defaultdict

IDENT = r'[A-Za-z_][A-Za-z_0-9]*'
PREFIX = rf'(?:(?:Program:{IDENT}[./]|Controller/))?'
PATH = IDENT + rf'(?:\.(?:{IDENT}|\d+)|\[[0-9, ]+\])*'
SIMPLE = re.compile(PREFIX + PATH, re.I)
REF = re.compile(r'(?<![\w.:\]])' + SIMPLE.pattern + r'(?![\w.:\[])', re.I)
PART = re.compile(rf'\.({IDENT}|\d+)|\[([0-9, ]+)\]')
WIDTH = dict(SINT=8, INT=16, DINT=32, LINT=64, USINT=8, UINT=16, UDINT=32, ULINT=64)
ATOMIC = set(WIDTH) | {'REAL', 'LREAL', 'BOOL'}
BUILTIN = {
    'PID_ENHANCED': PINS,
    'PID': dict(MO='BOOL', SWM='BOOL', **dict.fromkeys(
        'SP KP KI KD BIAS SO MAXO MINO UPD PV ERR OUT DB MAXS MINS'.split(),'REAL')),
    'COUNTER': dict(PRE='DINT', ACC='DINT', **dict.fromkeys('DN CU CD OV UN'.split(), 'BOOL')),
    'TIMER': dict(PRE='DINT', ACC='DINT', **dict.fromkeys('DN EN TT'.split(), 'BOOL')),
    # Studio 5000 MSG (37.02) and FSC (38.03). Only verified members.
    'MESSAGE': {
        'PATH':'STRING', 'REMOTEELEMENT':'STRING', 'TIMEOUTMULTIPLIER':'SINT',
        **dict.fromkeys('EW ER DN ST EN TO EN_CC'.split(), 'BOOL'),
        **dict.fromkeys('FLAGS ERR EXERR REQ_LEN DN_LEN DESTINATIONLINK DESTINATIONNODE SOURCELINK CLASS ATTRIBUTE'.split(), 'INT'),
        **dict.fromkeys('ERR_SRC CHANNEL RACK GROUP SLOT'.split(), 'SINT'),
        **dict.fromkeys('INSTANCE LOCALINDEX REMOTEINDEX UNCONNECTEDTIMEOUT CONNECTIONRATE'.split(), 'DINT'),
    },
    'CONTROL': dict(LEN='DINT', POS='DINT', **dict.fromkeys('EN DN ER IN FD EU EM'.split(), 'BOOL')),
    'STRING': dict(LEN='DINT', DATA='SINT'),
}


def attributes(row):
    # The importer serializes attributes in the first line only. Never parse descriptions.
    head = row['body'].partition('\n')[0]
    return dict(re.findall(r'(?:^|\s)(\w+)=(.*?)(?=\s+\w+=|$)', head))


def dimensions(attrs):
    value = attrs.get('Dimensions', attrs.get('Dimension', '0')).strip()
    if value in ('', '0'):
        return ()
    if not re.fullmatch(r'\d{1,9}(?:[ ,]+\d{1,9})*', value):
        return None
    return tuple(map(int, re.split('[ ,]+', value)))


class Symbols:
    def __init__(self, rows, nodes, node, edge, warnings):
        self.nodes, self.node, self.edge, self.warn = nodes, node, edge, warnings
        self.names = {}
        self.attrs = {}
        self.types = defaultdict(dict)
        self.instances = {}
        self.bindings = {}
        for row in rows:
            if row['kind'] == 'udt':
                self.types[row['name'].upper()]
            elif row['kind'] == 'udt_member':
                dtype = row['location'].split('/')[0].partition(':')[2].upper()
                fields = self.types[dtype]
                field = row['name'].upper()
                fields[field] = attributes(row) if field not in fields else None

    def declare(self, scope, row):
        name = row['name']
        pair = scope.casefold(), name.casefold()
        if pair in self.names:
            self.warn['duplicate_declaration'] += 1
            if self.names[pair]:
                self.nodes[self.names[pair]]['meta']['ambiguous'] = True
            self.names[pair] = None
            return
        attrs = attributes(row)
        alias = attrs.get('TagType', '').lower() == 'alias' or 'AliasFor' in attrs
        key = 'tag:' + '/'.join(pair)
        self.names[pair] = key
        self.attrs[key] = attrs
        self.node(key, 'tag', name, scope+'/'+name, row['body'].partition('\n')[0],
                  scope=scope, datatype=attrs.get('DataType','').upper() or None,
                  dimensions=dimensions(attrs), alias=alias, declared=True)

    def resolve_aliases(self, scope=None):
        for key, attrs in list(self.attrs.items()):
            n = self.nodes[key]
            meta = n['meta']
            if not meta['alias'] or (scope and scope != meta['scope']):
                continue
            try:
                target = self.lookup(meta['scope'], n['name'])
                meta.update(resolution='resolved', canonical=target)
                self.edge(key, target, 'alias_of')
            except ValueError as exc:
                meta.update(resolution=str(exc))
                self.warn['alias_' + str(exc)] += 1

    def resolve(self, scope, ref):
        try:
            return self.lookup(scope, ref)
        except ValueError as exc:
            self.warn['reference_' + str(exc)] += 1
            return None

    def lookup(self, scope, ref, seen=()):
        if len(seen) >= 64 or len(ref) > 512:
            raise ValueError('limit')
        if not SIMPLE.fullmatch(ref):
            raise ValueError('module_or_qualified' if ':' in ref else 'unsupported')
        qualified = re.match(rf'(Program:{IDENT})[./]|(Controller)/', ref, re.I)
        if qualified:
            scope = qualified[1] or qualified[2]
            ref = ref[qualified.end():]
        name = re.match(IDENT, ref)[0]
        suffix = ref[len(name):]
        pair = scope.casefold(), name.casefold()
        if not qualified and pair not in self.names and pair[0].startswith('program:'):
            pair = 'controller', pair[1]
        if pair not in self.names:
            raise ValueError('missing')
        key = self.names[pair]
        if not key:
            raise ValueError('ambiguous')
        if key in seen:
            raise ValueError('cycle')
        root = self.nodes[key]
        meta = root['meta']
        if key in self.bindings:
            dest_scope, actual = self.bindings[key]
            return self.lookup(dest_scope, actual + suffix, seen+(key,))
        if meta['alias']:
            target = self.attrs[key].get('AliasFor')
            if not target:
                raise ValueError('missing_target')
            return self.lookup(meta['scope'], target + suffix, seen+(key,))
        if not suffix:
            return key
        if key in self.instances and suffix.startswith('.'):
            local = self.instances[key]
            field = suffix[1:].split('.')[0].split('[')[0].casefold()
            member = self.names.get((local.casefold(), field))
            if not member or self.attrs[member].get('Usage','').lower() not in ('input','output'):
                raise ValueError('private_instance_member')
            return self.lookup(local, suffix[1:], seen+(key,))
        dtype, dims = meta['datatype'], meta['dimensions']
        for part in PART.finditer(suffix):
            field, indices = part.groups()
            if indices is not None:
                if not re.fullmatch(r' *\d{1,9} *(?:, *\d{1,9} *)*', indices):
                    raise ValueError('invalid_index')
                coords = list(map(int, indices.split(',')))
                if not dims or len(coords) != len(dims) or any(i >= d for i,d in zip(coords,dims)):
                    raise ValueError('invalid_index')
                dims = ()
                continue
            if dims != ():
                raise ValueError('missing_index')
            field = field.upper()
            if field.isdigit() and int(field) < WIDTH.get(dtype, 0):
                dtype = 'BOOL'
            elif dtype in BUILTIN and field in BUILTIN[dtype]:
                if dtype == 'STRING' and field == 'DATA':
                    dims = (82,)
                dtype = BUILTIN[dtype][field]
            elif dtype in self.types:
                member = self.types[dtype].get(field)
                if not member or member.get('Hidden','').lower() == 'true':
                    raise ValueError('invalid_member')
                dtype = member.get('DataType','').upper()
                dims = dimensions(member)
            else:
                raise ValueError('invalid_member' if dtype in ATOMIC or dtype in BUILTIN else 'unknown_type')
        suffix = re.sub(r'(?<=[\[,])0+(?=\d)', '', suffix.replace(' ', ''))
        member_key = key + suffix.casefold()
        self.node(member_key, 'tag_member', root['name']+suffix, root['location']+suffix,
                  scope=meta['scope'], datatype=dtype, dimensions=dims, alias=False,
                  declared=False, base=key)
        self.edge(key, member_key, 'member_candidate')
        return member_key
