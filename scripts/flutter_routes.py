"""Flutter named routes: the code that opens a route and the screen registered for it.

`Navigator.pushNamed(context, '/x')`, `.pushNamed<T>(Screen.routeName)` or a helper fed `Screen.routeName`
open a route; `routes: {Screen.routeName: (_) => const Screen()}` or `GoRoute(path: '/x', builder: ...)`
registers the widget that answers it. Extraction stores `route.const` / `route.screen` / `route.open`
observations per Dart file; linking adds a medium edge from the function that opens a route to the screen
(its constructor when declared, else its class). A route name built at run time is not followed."""
import bisect
import re

LITERAL = r'''(?:'(?P<sq>/[^'\\\n]{0,200})'|"(?P<dq>/[^"\\\n]{0,200})")'''
ROUTE_CONST = re.compile(r'''static\s+const\s+(?:String\s+)?(?P<field>[A-Za-z_$][\w$]*)\s*=\s*''' + LITERAL + r'\s*;')
CLASS = re.compile(r'(?:^|\n)\s*(?:(?:abstract|sealed|final|base|interface)\s+)*class\s+(?P<name>[A-Za-z_$][\w$]*)')
# Class.routeName, Class.termsRoute, Class.path: route constants are conventionally named so.
REFERENCE = re.compile(r'(?<![\w$.])(?P<cls>[A-Z][\w$]*)\s*\.\s*(?P<field>[A-Za-z_$]*(?:[Rr]oute|[Pp]ath)[\w$]*)\b(?!\s*\()')
OPEN_CALL = re.compile(r'''\b(?P<verb>pushNamed|pushReplacementNamed|popAndPushNamed|pushNamedAndRemoveUntil|restorablePushNamed|restorablePushReplacementNamed|restorablePopAndPushNamed|go|push|replace|pushReplacement)\s*(?:<[^<>()]{0,80}>)?\(\s*(?:context\s*,\s*)?''' + LITERAL)
ROUTES_MAP = re.compile(r'\broutes\s*[:=]\s*(?:<[^{]{0,80}>)?\s*\{')
GO_ROUTE = re.compile(r'\bGoRoute\s*\(')
SCREEN = re.compile(r'(?<![\w$.])(?:const\s+|new\s+)?(?P<name>[A-Z][\w$]*)\s*(?:\.\s*[a-z][\w$]*\s*)?(?:<[^<>()]{0,80}>)?\(')
NOT_SCREENS = {'MaterialPageRoute', 'CupertinoPageRoute', 'PageRouteBuilder', 'RouteSettings', 'Builder', 'Consumer',
               'ProviderScope', 'Scaffold', 'Text', 'SizedBox', 'Center', 'Container', 'Padding', 'Column', 'Row',
               'MaterialPage', 'CupertinoPage', 'NoTransitionPage', 'CustomTransitionPage', 'Key', 'ValueKey'}


def _literal(match):
    return match.group('sq') if match.group('sq') is not None else match.group('dq')


def _owner(syms, line):
    best = 0
    for index, sym in enumerate(syms):
        if sym['line'] <= line <= sym['end_line'] and sym['line'] >= syms[best]['line']:
            best = index
    return best


def _block(text, open_at):
    """End offset of the bracketed block that opens at open_at ('{' or '('), skipping strings."""
    pairs = {'{': '}', '(': ')', '[': ']'}
    stack, i, quote = [], open_at, None
    while i < len(text):
        c = text[i]
        if quote:
            if c == '\\':
                i += 2
                continue
            if c == quote:
                quote = None
        elif c in '"\'':
            quote = c
        elif c in pairs:
            stack.append(pairs[c])
        elif stack and c == stack[-1]:
            stack.pop()
            if not stack:
                return i + 1
        i += 1
    return len(text)


def _entries(body):
    """Top-level `key: value` entries of a map body: (key text, value text, offset of the value)."""
    out, depth, start, i, quote = [], 0, 0, 0, None
    pairs = {'{': '}', '(': ')', '[': ']'}
    closing = set(pairs.values())
    while i <= len(body):
        c = body[i] if i < len(body) else ','
        if quote:
            if c == '\\':
                i += 2
                continue
            if c == quote:
                quote = None
        elif c in '"\'':
            quote = c
        elif c in pairs:
            depth += 1
        elif c in closing:
            depth -= 1
        elif c == ',' and depth == 0:
            piece = body[start:i]
            nested = re.match(r'\s*(?:if\s*\([^()]*(?:\([^()]*\)[^()]*)*\)\s*)*\.\.\.\s*\{', piece)
            if nested:
                # if (cond) ...{ a: b, c: d }: a spread map inside a collection-if, read entry by entry.
                inner_open = start + nested.end() - 1
                inner_end = _block(body, inner_open)
                out.extend((key, value, inner_open + 1 + offset) for key, value, offset in _entries(body[inner_open + 1:inner_end - 1]))
            else:
                key, sep, value = _split_key(piece)
                if sep:
                    out.append((key.strip(), value, start + len(key) + 1))
            start = i + 1
        i += 1
    return out


def _split_key(piece):
    """`X.routeName: (_) => const X()` -> key, ':', value; skips `if (...)` and spreads in collection maps."""
    piece = re.sub(r'^\s*(?:if\s*\([^()]*(?:\([^()]*\)[^()]*)*\)\s*)+(?:\.\.\.\s*\{)?', '', piece)
    piece = re.sub(r'^\s*\.\.\.\s*\{', '', piece)
    depth, quote = 0, None
    for i, c in enumerate(piece):
        if quote:
            if c == quote:
                quote = None
        elif c in '"\'':
            quote = c
        elif c in '({[':
            depth += 1
        elif c in ')}]':
            depth -= 1
        elif c == ':' and depth == 0 and piece[i + 1:i + 2] != ':':
            return piece[:i], ':', piece[i + 1:]
    return piece, '', ''


def _screen(value):
    """The widget a builder returns: the first constructor call that is not a route or layout wrapper."""
    for m in SCREEN.finditer(value):
        if m.group('name') not in NOT_SCREENS:
            return m.group('name')
    return ''


def _key(text):
    """A route key: a literal '/x' or Class.field."""
    m = re.fullmatch(r'''\s*(?:'(/[^']*)'|"(/[^"]*)")\s*''', text)
    if m:
        return 'literal:' + (m.group(1) if m.group(1) is not None else m.group(2))
    m = re.fullmatch(r'\s*([A-Z][\w$]*)\s*\.\s*([A-Za-z_$][\w$]*)\s*', text)
    return f'field:{m.group(1)}.{m.group(2)}' if m else ''


def _fact(kind, owner, line, value, callee=''):
    return dict(owner=owner, kind=kind, callee=callee[:160], line=line, value=value[:400], value_kind=kind.split('.')[1])


def extract(path, lang, text, syms):
    if lang != 'dart' or ('Named' not in text and 'routes' not in text and 'GoRoute' not in text and 'static const' not in text):
        return []
    starts = [0] + [m.end() for m in re.finditer('\n', text)]
    line_of = lambda offset: bisect.bisect_right(starts, offset)
    out = []
    classes = [(m.start('name'), m.group('name')) for m in CLASS.finditer(text)]
    for m in ROUTE_CONST.finditer(text):
        enclosing = [name for start, name in classes if start < m.start()]
        if enclosing:
            line = line_of(m.start())
            out.append(_fact('route.const', _owner(syms, line), line, f'{enclosing[-1]}.{m.group("field")} {_literal(m)}'))
    registered = []
    for m in ROUTES_MAP.finditer(text):
        open_at = m.end() - 1
        end = _block(text, open_at)
        registered.append((open_at, end))
        body = text[open_at + 1:end - 1]
        for key, value, offset in _entries(body):
            route, screen = _key(key), _screen(value)
            if route.startswith('field:') and not screen:
                screen = route[6:].split('.')[0]   # PilotPanel.routeName: (c) => _pilotPanel(c): the constant's class
            if route and screen:
                line = line_of(open_at + 1 + offset)
                out.append(_fact('route.screen', _owner(syms, line), line, route, screen))
    for m in GO_ROUTE.finditer(text):
        end = _block(text, m.end() - 1)
        args = text[m.end():end - 1]
        path_match = re.search(r'\bpath\s*:\s*' + LITERAL, args)
        builder = re.search(r'\b(?:builder|pageBuilder)\s*:', args)
        if path_match and builder:
            screen = _screen(args[builder.end():])
            if screen:
                line = line_of(m.start())
                out.append(_fact('route.screen', _owner(syms, line), line, 'literal:' + _literal(path_match), screen))
    inside_registration = lambda offset: any(start <= offset < end for start, end in registered)
    for m in OPEN_CALL.finditer(text):
        if m.group('verb') in ('go', 'push', 'replace', 'pushReplacement') and not _literal(m).startswith('/'):
            continue
        line = line_of(m.start('verb'))
        out.append(_fact('route.open', _owner(syms, line), line, 'literal:' + _literal(m), m.group('verb')))
    for m in REFERENCE.finditer(text):
        if inside_registration(m.start()) or m.group('cls') in ('Navigator', 'Icons', 'Colors'):
            continue
        line = line_of(m.start())
        # Kept when the field is a route constant somewhere in the project: checked at link time.
        out.append(_fact('route.open', _owner(syms, line), line, f'field:{m.group("cls")}.{m.group("field")}', 'reference'))
    return out


def _routes(db):
    consts = {}
    for value, in db.execute("SELECT value FROM observations WHERE kind='route.const'"):
        field, _, route = value.partition(' ')
        consts[field] = route
    def normal(key):
        if key.startswith('field:'):
            return consts.get(key[6:])
        return key[8:] if key.startswith('literal:') else None
    return consts, normal


def _targets(db):
    """Screen class name -> its constructor symbols, or the class itself when none is declared."""
    out = {}
    for sid, name, qname, kind in db.execute("""SELECT s.id,s.name,s.qname,s.kind FROM symbols s JOIN files f ON f.id=s.file_id
                                               WHERE f.lang='dart' AND s.kind IN ('class','method','function')"""):
        if kind == 'class':
            out.setdefault(name, {'class': [], 'ctor': []})['class'].append(sid)
        elif qname == f'{name}.{name}':   # the unnamed constructor of class name
            out.setdefault(name, {'class': [], 'ctor': []})['ctor'].append(sid)
    return out


def matches(db):
    """Every place that opens a route, with the screens registered for it."""
    consts, normal = _routes(db)
    screens = {}
    for value, callee in db.execute("SELECT value,callee FROM observations WHERE kind='route.screen'"):
        route = normal(value)
        if route:
            screens.setdefault(route, set()).add(callee)
    owners = {route: field.split('.')[0] for field, route in consts.items()}
    symbols = _targets(db)
    out = []
    for oid, fid, owner, value, line, verb in db.execute(
            "SELECT id,file_id,owner_id,value,line,callee FROM observations WHERE kind='route.open' ORDER BY file_id,line,id").fetchall():
        if value.startswith('field:') and value[6:] not in consts:
            continue   # Class.field that is not a route constant
        route = normal(value)
        if not route:
            continue
        names = screens.get(route) or ({owners[route]} if route in owners else set())
        targets = []
        for name in sorted(names):
            found = symbols.get(name)
            if not found:
                continue
            chosen = found['ctor'] if len(found['ctor']) == 1 else found['class'] if len(found['class']) == 1 else []
            targets.extend(chosen)
        out.append((dict(id=oid, file_id=fid, owner=owner, route=route, line=line, verb=verb, screens=sorted(names)), targets))
    return out


def link(db):
    out = []
    for site, targets in matches(db):
        row = db.execute("""SELECT id FROM calls WHERE file_id=? AND line=? AND caller_id=?
            ORDER BY name LIKE '%Named%' DESC, id LIMIT 1""", (site['file_id'], site['line'], site['owner'])).fetchone()
        if row is None:
            continue
        out.extend((site['owner'], target, row[0], 'medium') for target in targets if target != site['owner'])
    db.executemany('INSERT INTO edges VALUES(?,?,?,?)', sorted(set(out)))
    return len(out)


def report(db):
    def place(sid):
        row = db.execute('SELECT f.path,s.line,s.qname FROM symbols s JOIN files f ON f.id=s.file_id WHERE s.id=?', (sid,)).fetchone()
        return dict(file=row[0], line=row[1], symbol=row[2]) if row else None
    consts, normal = _routes(db)
    registered = {}
    for value, callee in db.execute("SELECT value,callee FROM observations WHERE kind='route.screen'"):
        route = normal(value)
        if route:
            registered.setdefault(route, set()).add(callee)
    opened = {}
    for site, targets in matches(db):
        opened.setdefault(site['route'], []).append(dict(caller=place(site['owner']), line=site['line'],
                                                         screens=site['screens'], linked=bool(targets)))
    routes = sorted(set(registered) | set(opened) | set(consts.values()))
    return dict(routes=[dict(route=r, screens=sorted(registered.get(r, ())), opened_by=opened.get(r, [])) for r in routes])
