"""HTTP links: server routes and client requests, matched by method and path.

Extraction runs per file at index time and stores `http.route` / `http.request` observations, so an
incremental index keeps them with their file. Matching runs after call resolution and adds graph edges
from the function that sends a request to the handler that answers it. These are the only edges allowed
between languages: the evidence is a matching method and path, never a resolved call, so their confidence
is at most medium. No model, no network, the analysed code is never executed."""
import bisect
import re

METHODS = ('GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS')
JS_LANGS = ('javascript', 'typescript', 'tsx')
JS_SERVER = re.compile(r'''(?:require\(\s*|from\s+)['"](?:express|fastify|koa-router|@koa/router|hono|restify)(?:/[^'"]*)?['"]''')
STRING = r'''(?P<q>['"`])(?P<url>(?:(?!(?P=q)).){0,300})(?P=q)'''
JS_ROUTE = re.compile(r'\b(?P<recv>[A-Za-z_$][\w$]*)\.(?P<verb>get|post|put|patch|delete|all|head|options)\(\s*' + STRING + r'\s*,(?P<rest>[^\n]*)')
JS_FETCH = re.compile(r'(?<![\w$.])(?P<name>fetch|\$fetch|ofetch|useSWR|useFetch)\(\s*' + STRING)
JS_CLIENT = re.compile(r'(?<![\w$])(?P<recv>axios|ky|api|apiClient|client|http|httpClient|instance|request|\$http)\.(?P<verb>get|post|put|patch|delete|head)\(\s*' + STRING)
NEXT_APP = re.compile(r'(^|/)app/(?P<dir>(?:[^/]+/)*)route\.(?:js|mjs|ts|tsx|jsx)$')
NEXT_PAGES = re.compile(r'(^|/)pages/(?P<path>api(?:/[^/]+)*?)(?:/index)?\.(?:js|mjs|ts|tsx|jsx)$')
NEXT_EXPORT = re.compile(r'export\s+(?:async\s+)?(?:function\s+|const\s+)(?P<verb>GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\b')
PY_SERVER = re.compile(r'^\s*(?:from|import)\s+(?:flask|fastapi)\b', re.M)
PY_ROUTE = re.compile(r'^[ \t]*@(?P<recv>[A-Za-z_]\w*(?:\.\w+)*)\.(?P<verb>route|get|post|put|patch|delete|api_route)\(\s*' + STRING + r'(?P<rest>[^\n]*)', re.M)
PY_DJANGO = re.compile(r'\b(?:re_)?path\(\s*r?' + STRING + r'\s*,\s*(?P<handler>[A-Za-z_][\w.]*)')
PY_CLIENT = re.compile(r'(?<![\w.])(?P<recv>requests|httpx)\.(?P<verb>get|post|put|patch|delete|head)\(\s*[rbf]?' + STRING)
PHP_ROUTE = re.compile(r'Route::(?P<verb>get|post|put|patch|delete|any|options)\(\s*' + STRING + r'\s*,\s*(?P<rest>[^\n]*)')
GO_HANDLE = re.compile(r'\.(?:HandleFunc|Handle)\(\s*"(?P<url>(?:[A-Z]+ +)?/[^"]*)"\s*,\s*(?P<rest>[^\n]*)')
GO_ROUTE = re.compile(r'\b(?P<recv>[A-Za-z_]\w*)\.(?P<verb>GET|POST|PUT|PATCH|DELETE|Get|Post|Put|Patch|Delete)\(\s*"(?P<url>/[^"]*)"\s*,\s*(?P<rest>[^\n]*)')
# Bounded pieces only: an unbounded lazy run before an optional group backtracks quadratically on hostile files.
GO_CLIENT = re.compile(r'\bhttp\.(?:(?P<verb>Get|Post|Head)\(\s*|NewRequest(?:WithContext)?\((?:[^,"\n]{0,80},\s*)?(?:"(?P<verb3>[A-Z]{1,10})"|http\.Method(?P<verb2>[A-Z][a-z]{1,10}))\s*,\s*)"(?P<url>[^"\n]{0,300})"')
JAVA_MAPPING = re.compile(r'@(?P<verb>Get|Post|Put|Patch|Delete|Request)Mapping\b(?:\(\s*(?:(?:value|path)\s*=\s*)?\{?\s*"(?P<url>[^"]*)")?(?P<rest>[^\n]*)')
DART_CLIENT = re.compile(r'(?<![\w.])(?P<recv>http|dio|_dio|client|_client)\.(?P<verb>get|post|put|patch|delete|head)\(\s*(?:Uri\.parse\(\s*)?' + STRING)
IDENT = re.compile(r'[A-Za-z_$][\w$]*(?:(?:\.|::)[A-Za-z_$][\w$]*)*')


LONG_LINE = 5000  # longer lines are generated or minified code: no routes or requests are read from them
_LINES = [None, []]  # one-entry cache: the text being extracted and its line starts


def _starts(text):
    if _LINES[0] is not text:
        _LINES[0], _LINES[1] = text, [0] + [m.end() for m in re.finditer('\n', text)]
    return _LINES[1]


def _line(text, offset):
    return bisect.bisect_right(_starts(text), offset)


def _quoted_spans(line):
    """(start, end) of the quoted strings on one line, in a single pass."""
    spans, quote, opened, index = [], None, 0, 0
    while index < len(line):
        char = line[index]
        if char == '\\':
            index += 2
            continue
        if quote:
            if char == quote:
                spans.append((opened, index))
                quote = None
        elif char in '\'"`':
            quote, opened = char, index
        index += 1
    if quote:
        spans.append((opened, len(line)))
    return spans


def _code(pattern, text):
    """Matches of `pattern` that are code: not text quoted on the same line, not on a generated long line."""
    starts, spans = _starts(text), {}
    for m in pattern.finditer(text):
        number = bisect.bisect_right(starts, m.start())
        begin = starts[number - 1]
        end = starts[number] - 1 if number < len(starts) else len(text)
        if end - begin > LONG_LINE:
            continue
        if number not in spans:
            spans[number] = _quoted_spans(text[begin:end])
        at = m.start() - begin
        if not any(a < at <= b for a, b in spans[number]):
            yield m


def _owner(syms, line, kinds=None):
    """Index of the innermost symbol that contains `line` (the module at worst)."""
    best = None
    for index, sym in enumerate(syms):
        if sym['line'] <= line <= sym['end_line'] and (kinds is None or sym['kind'] in kinds or sym['kind'] == 'module'):
            if best is None or sym['line'] >= syms[best]['line']:
                best = index
    return best if best is not None else 0


def _arguments(text, start):
    """Text of the call's arguments: from the `(` at or after `start` to its balanced `)` (at most 2,000 characters)."""
    open_at = text.find('(', start)
    depth, quote = 0, None
    for index in range(open_at, min(len(text), open_at + 2000)):
        char = text[index]
        if quote:
            if char == quote and text[index - 1] != '\\':
                quote = None
        elif char in '\'"`':
            quote = char
        elif char in '([{':
            depth += 1
        elif char in ')]}':
            depth -= 1
            if depth == 0:
                return text[open_at + 1:index]
    return text[open_at + 1:open_at + 2000]


def _url(match):
    """The literal text of a URL argument: template expressions become `{}`, a concatenation ends in `{}`."""
    url = match.group('url')
    if match.groupdict().get('q') == '`':
        url = re.sub(r'\$\{[^}]*\}', '{}', url)
    tail = match.string[match.end():match.end() + 3].lstrip()
    if tail.startswith('+'):
        url += '{}'
    return url


def _handler(rest):
    """The last plain name passed after the path, or '' for an inline function."""
    rest = rest.split('//', 1)[0]
    depth = 0
    for index, char in enumerate(rest):  # stop at the `)` that closes the registration call
        depth += char in '([{'
        if char in ')]}':
            if depth == 0:
                rest = rest[:index]
                break
            depth -= 1
    if '=>' in rest or re.search(r'\bfunction\b|\bfunc\s*\(|\bfn\s*\(|\blambda\b', rest):
        return ''
    names = [part.strip().rstrip(');').strip() for part in rest.split(',')]
    names = [name for name in names if IDENT.fullmatch(name)]
    return names[-1] if names else ''


def _fact(kind, method, url, line, owner, framework, handler=''):
    return dict(owner=owner, kind=kind, callee=(framework + (':' + handler if handler else ''))[:160], line=line,
                value=f'{method} {url}'[:400], value_kind='route' if kind == 'http.route' else 'request')


def extract(path, lang, text, syms):
    """Route and request facts of one file, as observation dicts with a symbol index as owner."""
    facts = []
    if lang in JS_LANGS:
        server = bool(JS_SERVER.search(text))
        route_at = set()
        if server:
            for m in _code(JS_ROUTE, text):
                route_at.add(m.start())
                if not m.group('url').startswith('/'):
                    continue
                verb = 'ANY' if m.group('verb') == 'all' else m.group('verb').upper()
                line = _line(text, m.start())
                facts.append(_fact('http.route', verb, m.group('url'), line, _owner(syms, line), 'js.router', _handler(m.group('rest'))))
        app = NEXT_APP.search(path)
        if app:
            segments = [s for s in app.group('dir').split('/') if s and not (s.startswith('(') and s.endswith(')')) and not s.startswith('@')]
            for m in _code(NEXT_EXPORT, text):
                line = _line(text, m.start())
                name = m.group('verb')
                owner = next((i for i, s in enumerate(syms) if s['name'] == name and s['kind'] != 'module'), _owner(syms, line))
                facts.append(_fact('http.route', name, '/' + '/'.join(segments), line, owner, 'next.app'))
        pages = NEXT_PAGES.search(path)
        if pages and re.search(r'export\s+default\b', text):
            line = _line(text, re.search(r'export\s+default\b', text).start())
            facts.append(_fact('http.route', 'ANY', '/' + pages.group('path'), line, _owner(syms, line), 'next.pages'))
        for m in _code(JS_FETCH, text):
            window = _arguments(text, m.start())
            verb = re.search(r'''method\s*:\s*['"](\w+)['"]''', window)
            line = _line(text, m.start())
            facts.append(_fact('http.request', verb.group(1).upper() if verb else 'GET', _url(m), line, _owner(syms, line), m.group('name')))
        for m in _code(JS_CLIENT, text):
            if m.start() in route_at:
                continue
            line = _line(text, m.start())
            facts.append(_fact('http.request', m.group('verb').upper(), _url(m), line, _owner(syms, line), m.group('recv')))
    elif lang == 'python':
        if PY_SERVER.search(text):
            for m in _code(PY_ROUTE, text):
                verb = m.group('verb').upper()
                methods = [verb]
                if verb in ('ROUTE', 'API_ROUTE'):
                    listed = re.search(r'methods\s*=\s*[\[(]([^\])]*)', m.group('rest'))
                    methods = [x.upper() for x in re.findall(r'''['"](\w+)['"]''', listed.group(1))] if listed else ['GET']
                line = _line(text, m.start())
                # The handler is the function the decorator sits on: the first definition after it.
                owner = next((i for i, s in sorted(enumerate(syms), key=lambda item: item[1]['line'])
                              if s['kind'] != 'module' and s['line'] >= line), _owner(syms, line))
                for method in methods:
                    facts.append(_fact('http.route', method, m.group('url'), line, owner, 'python.' + m.group('recv').split('.')[-1]))
        if re.search(r'(^|/)urls\.py$', path):
            for m in _code(PY_DJANGO, text):
                handler = m.group('handler')
                if handler == 'include':
                    continue
                url = '/' + re.sub(r'<[^>]*>', '{}', m.group('url')).lstrip('^').rstrip('$')
                line = _line(text, m.start())
                facts.append(_fact('http.route', 'ANY', url, line, _owner(syms, line), 'django', handler))
        for m in _code(PY_CLIENT, text):
            line = _line(text, m.start())
            facts.append(_fact('http.request', m.group('verb').upper(), _url(m), line, _owner(syms, line), m.group('recv')))
    elif lang == 'php':
        for m in _code(PHP_ROUTE, text):
            rest = m.group('rest')
            pair = re.match(r'''\[\s*\\?([\w\\]+)::class\s*,\s*['"](\w+)['"]''', rest) or re.match(r'''['"]([\w\\]+)@(\w+)['"]''', rest)
            handler = pair.group(1).split('\\')[-1] + '.' + pair.group(2) if pair else ''
            verb = 'ANY' if m.group('verb') == 'any' else m.group('verb').upper()
            line = _line(text, m.start())
            facts.append(_fact('http.route', verb, '/' + m.group('url').lstrip('/'), line, _owner(syms, line), 'laravel', handler))
    elif lang == 'go':
        for m in _code(GO_HANDLE, text):
            verb, _, url = m.group('url').rpartition(' ')
            line = _line(text, m.start())
            facts.append(_fact('http.route', verb.strip() or 'ANY', url, line, _owner(syms, line), 'go.http', _handler(m.group('rest'))))
        for m in _code(GO_ROUTE, text):
            line = _line(text, m.start())
            facts.append(_fact('http.route', m.group('verb').upper(), m.group('url'), line, _owner(syms, line), 'go.router', _handler(m.group('rest'))))
        for m in _code(GO_CLIENT, text):
            verb = (m.group('verb') or m.group('verb3') or m.group('verb2') or 'GET').upper()
            line = _line(text, m.start())
            facts.append(_fact('http.request', verb, m.group('url'), line, _owner(syms, line), 'go.http'))
    elif lang == 'java':
        prefix = ''
        for m in _code(JAVA_MAPPING, text):
            line = _line(text, m.start())
            following = text[m.end():m.end() + 400]
            is_class = re.match(r'(?:\s*@[^\n]*\n)*\s*(?:public\s+|final\s+|abstract\s+)*(?:class|interface)\b', following)
            url = m.group('url') or ''
            if is_class:
                prefix = url.rstrip('/')
                continue
            verb = m.group('verb').upper()
            if verb == 'REQUEST':
                listed = re.findall(r'RequestMethod\.(\w+)', m.group('rest'))
                methods = [x.upper() for x in listed] or ['ANY']
            else:
                methods = [verb]
            owner = next((i for i, s in sorted(enumerate(syms), key=lambda item: item[1]['line'])
                          if s['kind'] in ('method', 'function') and s['line'] >= line), _owner(syms, line))
            full = prefix + ('/' + url.lstrip('/') if url else '')
            for method in methods:
                facts.append(_fact('http.route', method, full or '/', line, owner, 'spring'))
    elif lang == 'dart':
        for m in _code(DART_CLIENT, text):
            line = _line(text, m.start())
            facts.append(_fact('http.request', m.group('verb').upper(), _url(m), line, _owner(syms, line), m.group('recv')))
    return facts


PARAM = re.compile(r'^(?::\w+\??|\{[^}]*\}|<[^>]*>|\[[^\]]*\]|\*\w*|\(.*\)|\$\w+)$')


def segments(url):
    """Normalized path segments and whether the request starts with an unknown base (`${API}/orders`)."""
    host = re.match(r'^[a-z][a-z0-9+.-]*://([^/:]*)', url.strip(), flags=re.I)
    url = re.sub(r'^[a-z][a-z0-9+.-]*://[^/]*', '', url.strip(), flags=re.I)
    url = re.split(r'[?#]', url, 1)[0]
    parts = [p for p in url.split('/') if p]
    # Another host may be another service: only a suffix match (low), never an exact one. Local hosts are this project.
    remote = bool(host) and host.group(1).lower() not in ('localhost', '127.0.0.1', '0.0.0.0', '[::1]', '')
    base = remote or bool(parts) and not url.startswith('/') or bool(parts and parts[0] == '{}')
    if parts and parts[0] == '{}':
        parts = parts[1:]
    return ['{}' if PARAM.match(p) or '{}' in p else p for p in parts], base


def _same(a, b):
    return a == b or a == '{}' or b == '{}'


def match(request_url, route_url):
    """('exact'|'suffix'|None, literal segments in common)."""
    req, base = segments(request_url)
    return _match(req, base, segments(route_url)[0])


def _match(req, base, route):
    literal = lambda pairs: sum(1 for a, b in pairs if a == b and a != '{}')
    if len(req) == len(route) and all(_same(a, b) for a, b in zip(req, route)):
        common = literal(zip(req, route))
        if common:
            return ('suffix' if base else 'exact'), common
    if route and len(route) < len(req):
        tail = req[len(req) - len(route):]
        if all(_same(a, b) for a, b in zip(tail, route)):
            common = literal(zip(tail, route))
            if common:
                return 'suffix', common
    return None, 0


def _family(lang):
    return 'js' if lang in JS_LANGS else lang


def _routes(db, langs, symbols):
    names = {}
    for sid, (name, fid, parent) in symbols.items():
        names.setdefault(name, []).append(sid)
    routes = []
    for fid, owner, callee, value in db.execute("SELECT file_id,owner_id,callee,value FROM observations WHERE kind='http.route' ORDER BY id"):
        method, _, url = value.partition(' ')
        handler = callee.partition(':')[2]
        target = owner
        if handler:
            parts = re.split(r'\.|::', handler)
            container = parts[-2] if len(parts) > 1 else None
            candidates = [sid for sid in names.get(parts[-1], []) if _family(langs[symbols[sid][1]]) == _family(langs[fid])]
            if container:
                candidates = [sid for sid in candidates if symbols.get(symbols[sid][2], ('',))[0] == container] or candidates
            local = [sid for sid in candidates if symbols[sid][1] == fid]
            chosen = local or candidates
            if len(chosen) == 1:
                target = chosen[0]
        routes.append((method, url, target, segments(url)[0]))
    return routes


def matches(db):
    """Every request with the handlers it reaches: (request row, targets, confidence, call id or None)."""
    langs = dict(db.execute('SELECT id,lang FROM files'))
    symbols = {row[0]: row[1:] for row in db.execute('SELECT id,name,file_id,parent_id FROM symbols')}
    routes = _routes(db, langs, symbols)
    result = []
    for oid, call_fid, owner, callee, value, line in db.execute(
            "SELECT id,file_id,owner_id,callee,value,line FROM observations WHERE kind='http.request' ORDER BY file_id,line,id").fetchall():
        method, _, url = value.partition(' ')
        found = []
        req, base = segments(url)
        for route_method, route_url, target, route_segments in routes:
            if route_method not in ('ANY', method) and method != 'ANY':
                continue
            tier, common = _match(req, base, route_segments)
            if tier:
                found.append((tier == 'exact', common, target))
        targets, conf, call = [], None, None
        if found:
            best = max((exact, common) for exact, common, _ in found)
            targets = sorted({target for exact, common, target in found if (exact, common) == best} - {owner})
            if len(targets) > 3:
                targets = []
            conf = 'medium' if best[0] and len(targets) == 1 else 'low'
            # The call row of the request itself: fetch('/x') is named fetch, axios.get('/x') is named get, never .then().
            client = callee.split(':')[0].rsplit('.', 1)[-1]
            row = db.execute("""SELECT id FROM calls WHERE file_id=? AND line=? AND caller_id=?
                ORDER BY name=? DESC, lower(name) IN (?, 'newrequest', 'newrequestwithcontext') DESC, id LIMIT 1""",
                             (call_fid, line, owner, client, method.lower())).fetchone()
            call = row[0] if row else None
        result.append((dict(id=oid, file_id=call_fid, owner=owner, method=method, path=url, line=line, client=callee), targets, conf, call))
    return result


def link(db):
    """Add request -> handler edges from the stored observations. Returns the edges added."""
    out = [(request['owner'], target, call, conf) for request, targets, conf, call in matches(db) if call for target in targets]
    db.executemany('INSERT INTO edges VALUES(?,?,?,?)', out)
    return len(out)


def _for_prompt(value, kind='path'):
    _load_security()
    return _SECURITY['for_prompt'](value, kind)


_SECURITY = {}


def _load_security():
    if not _SECURITY:
        import runpy
        from pathlib import Path
        _SECURITY.update(runpy.run_path(str(Path(__file__).with_name('security_checks.py'))))


def report(db):
    _load_security()
    """Routes, requests and the links between them, for `cg routes`."""
    def place(sid):
        row = db.execute('SELECT s.qname,s.kind,f.path,s.line FROM symbols s JOIN files f ON f.id=s.file_id WHERE s.id=?', (sid,)).fetchone()
        return dict(symbol=None if row[1] == 'module' else row[0], file=row[2], line=row[3])
    paths = dict(db.execute('SELECT id,path FROM files'))
    langs = dict(db.execute('SELECT id,lang FROM files'))
    symbols = {row[0]: row[1:] for row in db.execute('SELECT id,name,file_id,parent_id FROM symbols')}
    routes = []
    for (method, url, target, _), (fid, line, callee) in zip(_routes(db, langs, symbols), db.execute(
            "SELECT file_id,line,callee FROM observations WHERE kind='http.route' ORDER BY id").fetchall()):
        routes.append(dict(method=method, path=url, file=paths[fid], line=line, framework=callee.partition(':')[0],
                           handler=place(target)))
    requests = []
    for request, targets, conf, call in matches(db):
        requests.append(dict(method=request['method'], path=request['path'], file=paths[request['file_id']], line=request['line'],
                             client=request['client'], links=[dict(place(t), confidence=conf) for t in targets],
                             in_graph=bool(call and targets),
                             prompt=None if targets else (
                                 f"The request {request['method']} {_for_prompt(request['path'], 'url')} at {_for_prompt(paths[request['file_id']])}:{request['line']} has no matching "
                                 'route in this project. Use code-graph search on the path to find out whether the endpoint is missing, '
                                 'answers another path or method, is registered in a way code-graph does not recognise, or lives in another '
                                 'service, and tell me which with file and line references. Do not edit yet.')))
    routes.sort(key=lambda r: (r['file'], r['line'], r['method']))
    return dict(format='codegraph-routes/1', routes=routes, requests=requests,
                linked=sum(1 for r in requests if r['links']), unlinked=sum(1 for r in requests if not r['links']))


def findings(project, add):
    """`check` candidates: requests to this project's own paths that no route answers.

    Only when the project declares routes and the URL is a plain path (no host, no unknown base): a request to
    another service is not a defect here. `review` compares these with the base, so renaming a route shows the
    client it left behind."""
    db = project.db
    if not db.execute("SELECT 1 FROM observations WHERE kind='http.route' LIMIT 1").fetchone():
        return
    paths = dict(db.execute('SELECT id,path FROM files'))
    for request, targets, conf, call in matches(db):
        url = request['path']
        if targets or not url.startswith('/') or url.startswith('//'):
            continue
        path = paths[request['file_id']]
        add('http_request_unlinked', 'possible_defect', path, request['line'],
            f"{request['method']} {url}: no route in this project answers this method and path",
            assumptions=['The request is meant for this project, not for another service.'],
            uncertainties=['Routes registered in ways code-graph does not recognise are not seen.'],
            reason='no_matching_route', severity='info', identity_message=f"http_request_unlinked:{request['method']} {url}",
            prompt=(f"The request {request['method']} {_for_prompt(url, 'url')} at {_for_prompt(path)}:{request['line']} matches no "
                    'route in this project. Use code-graph search on the path to find out whether the endpoint was renamed, '
                    'answers another method, is registered in a way code-graph does not recognise, or lives in another '
                    'service, and tell me which with file and line references. Do not edit yet.'))
