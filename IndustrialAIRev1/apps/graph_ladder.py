"""Track candidate condition sources in neutral-text ladder branches."""


def link_guards(code, spans, effects, edge, warnings):
    active = set()
    stack = []
    end = 0
    links = set()
    try:
        for (start, stop), (guards, writers) in zip(spans+[(len(code),len(code))],
                                                      effects+[([],[])], strict=True):
            for token in code[end:start]:
                if token.isspace() or token == ';':
                    continue
                if token == '[':
                    stack.append((active.copy(), set()))
                elif token == ',' and stack:
                    incoming, merged = stack[-1]
                    merged.update(active)
                    active = incoming.copy()
                elif token == ']' and stack:
                    _, merged = stack.pop()
                    active.update(merged)
                else:
                    raise ValueError('unsupported branch syntax')
            links.update((source,dest) for source in active for dest in writers)
            if len(links)>150000:
                raise OverflowError('Too many guard links')
            active.update(guards)
            end = stop
        if stack:
            raise ValueError('unclosed branch')
    except ValueError:
        warnings['guard_same_rung_fallback'] += 1
        sources = {g for guards,_ in effects for g in guards}
        targets = {w for _,writers in effects for w in writers}
        links = ((g,w) for g in sources for w in targets)
    for source, dest in links:
        edge(source, dest, 'possible_rung_guard')
