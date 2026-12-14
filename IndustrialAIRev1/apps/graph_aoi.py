"""Instance-specific candidates for unambiguous ladder AOI calls (1756-PM010)."""
from collections import defaultdict
import re
from graph_symbols import attributes, IDENT, SIMPLE


def prepare_instances(rows, symbols, invocations, edge, warnings):
    definitions = defaultdict(list)
    declarations = defaultdict(list)
    logic = defaultdict(list)
    for row in sorted(rows, key=lambda r: r['entry_id']):
        scope = row['location'].partition('/')[0]
        if row['kind'] == 'aoi':
            definitions[row['name'].upper()].append(scope)
        if not scope.startswith('AOI:'):
            continue
        if row['kind'] in ('aoi_parameter', 'aoi_local_tag'):
            declarations[scope].append(row)
        if row['kind'] in ('rung','st_line'):
            if row['section'].casefold() == scope.casefold()+'/logic':
                logic[scope].append(row)
            else:
                warnings['aoi_special_routine_unexpanded'] += 1

    # Child declarations exist independently of call sites. Template scopes are
    # never reused by a concrete instance, even for uncalled or shared children.
    signatures = {}
    for op, scopes in definitions.items():
        if len(scopes) != 1:
            continue
        definition = scopes[0]
        formals, names = [], set()
        for decl in declarations[definition]:
            name = decl['name'].casefold()
            if name in names:
                break
            names.add(name)
            if decl['kind'] != 'aoi_parameter' or name in ('enablein','enableout'):
                continue
            attrs = attributes(decl)
            usage = attrs.get('Usage','').lower()
            required = attrs.get('Required','').lower()
            if usage not in ('input','output','inout') or required not in ('true','false','1','0'):
                break
            if required in ('true','1') or usage == 'inout':
                formals.append((decl,usage))
        else:
            signatures[op] = formals

    def create_scope(instance, op, local, ancestry):
        if op in ancestry or len(ancestry) >= 12 or len(local) > 220:
            warnings['aoi_recursive_or_depth_limit'] += 1
            return
        definition = definitions[op][0]
        symbols.instances[instance] = local
        for decl in declarations[definition]:
            symbols.declare(local, decl)
            key = symbols.names[local.casefold(),decl['name'].casefold()]
            edge(instance,key,'instance_member')
        children(definition, local, ancestry + (op,))

    def children(definition, local, ancestry):
        for decl in declarations[definition]:
            if decl['kind'] != 'aoi_local_tag':
                continue
            key = symbols.names.get((local.casefold(),decl['name'].casefold()))
            if not key:
                continue
            meta = symbols.nodes[key]['meta']
            op = meta['datatype']
            if op in signatures and meta['dimensions'] == () and not meta['alias']:
                prefix = 'Template:' if local.startswith('AOI:') else ''
                create_scope(key, op, prefix+local+'.'+decl['name'], ancestry)

    for op in sorted(signatures):
        definition = definitions[op][0]
        children(definition, definition, (op,))

    # Only expand single-call scalar instances in executable Logic. Gather
    # siblings first so two sites cannot bind the same child by accident.
    expanded = []
    bindings = {}
    pending = [rows]
    serial = 0
    while pending:
        block = pending.pop()
        calls = defaultdict(list)
        for row in block:
            if row['kind'] != 'rung':
                continue
            scope = row['location'].partition('/')[0]
            if scope.startswith('AOI:'):
                continue
            ops, valid = invocations(row['body'].partition('\n')[0])
            if not valid:
                continue
            for pos, (op,args) in enumerate(ops):
                if op not in definitions:
                    continue
                key = symbols.resolve(scope,args[0]) if args else None
                if not key or op not in signatures:
                    warnings['aoi_unknown_instance'] += 1
                    continue
                meta = symbols.nodes[key]['meta']
                if meta['datatype'] != op or meta['dimensions'] != () or meta.get('base'):
                    warnings['aoi_instance_type_or_path'] += 1
                    continue
                if scope.startswith('Instance:') and (meta['scope'] != scope or key not in symbols.instances):
                    warnings['aoi_unsupported_nested_target'] += 1
                    continue
                calls[key].append((op,scope,args[1:],row['entry_id'],pos))

        for instance, sites in sorted(calls.items()):
            if len(sites) != 1:
                warnings['aoi_shared_instance'] += 1
                continue
            op, scope, actuals, entry, pos = sites[0]
            definition = definitions[op][0]
            formals = signatures[op]
            if len(formals) != len(actuals) or not logic[definition]:
                warnings['aoi_unknown_signature_or_logic'] += 1
                continue
            if instance not in symbols.instances:
                location = symbols.nodes[instance]['location']
                create_scope(instance,op,'Instance:'+location.replace('/', '.'),())
            local = symbols.instances.get(instance)
            if not local:
                continue
            if len(expanded)+len(logic[definition]) > 20000:
                raise ValueError('AOI expansion exceeds statement limit')
            serial += 1
            batch = [dict(row,entry_id=f"inst{serial}:{row['entry_id']}",
                          location=local+row['location'][len(definition):],
                          section=local+row['section'][len(definition):])
                     for row in logic[definition]]
            expanded.extend(batch)
            pending.append(batch)
            bindings[f'op:{entry}:{pos}'] = (instance,local,scope,list(zip(formals,actuals)))

    # Instantiate all scopes before resolving references. Never merge definition nodes with state.
    resolved = {}
    for opkey,(instance,local,scope,pairs) in bindings.items():
        links = []
        for (decl,usage),actual in pairs:
            name = decl['name']
            formal = symbols.resolve(local,name)
            if not formal:
                warnings['aoi_unresolved_formal'] += 1
                continue
            if usage == 'input' and re.fullmatch(r'[-+]?\d+(?:\.\d+)?|TRUE|FALSE',actual,re.I):
                continue
            target = symbols.resolve(scope,actual) if SIMPLE.fullmatch(actual) else None
            if not target:
                warnings['aoi_unresolved_actual'] += 1
                continue
            a, b = (symbols.nodes[k]['meta'] for k in (formal,target))
            if not a['datatype'] or a['datatype'] != b['datatype'] or a['dimensions'] != b['dimensions'] or a['dimensions'] is None:
                warnings['aoi_type_mismatch'] += 1
                continue
            if usage == 'inout':
                if not re.fullmatch(IDENT,actual) or a['alias'] or formal == target:
                    warnings['aoi_unsupported_inout'] += 1
                    continue
                symbols.bindings[formal] = (scope,actual)
                a['canonical'] = target
                edge(formal,target,'inout_reference')
            elif usage == 'input':
                links.append((target,formal,'aoi_input'))
            else:
                links.append((formal,target,'aoi_output'))
        resolved[opkey] = instance, links
    return definitions, expanded, resolved
