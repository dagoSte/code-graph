"""Flutter platform channels: a Dart `invokeMethod('m')` on `MethodChannel('name')` and the native handler that
answers `m` on the same channel name (Swift `FlutterMethodChannel`, Kotlin or Java `MethodChannel`).

Extraction runs per file at index time and stores `channel.call` / `channel.handler` observations; linking runs
after call resolution and adds an edge from the Dart function to the native function that handles the method,
across languages. The evidence is two equal string literals, never a resolved call, so the edges are medium.
A channel or method name built at run time is not followed. The analysed code is never executed."""
import bisect
import re

STRING = r'''(?:"(?P<dq>[^"\\\n]{1,200})"|'(?P<sq>[^'\\\n]{1,200})')'''
DART_CHANNEL = re.compile(r'(?P<var>[A-Za-z_$][\w$]*)\s*=\s*(?:const\s+)?(?:MethodChannel|OptionalMethodChannel)\(\s*' + STRING)
DART_INLINE = re.compile(r'(?:const\s+)?(?:MethodChannel|OptionalMethodChannel)\(\s*' + STRING + r'\s*(?:,[^)]*)?\)\s*\.\s*invoke(?:List|Map)?Method\s*(?:<[^>()]{0,80}>)?\(\s*' + STRING.replace('dq', 'dq2').replace('sq', 'sq2'))
DART_INVOKE = re.compile(r'(?<![\w$])(?P<var>[A-Za-z_$][\w$]*)\s*\.\s*invoke(?:List|Map)?Method\s*(?:<[^>()]{0,80}>)?\(\s*' + STRING)
NATIVE_CHANNEL = {
    'swift': re.compile(r'(?:(?:let|var)\s+(?P<var>[A-Za-z_]\w*)\s*(?::[^=\n]{1,80})?=\s*|(?P<assign>[A-Za-z_][\w.]*)\s*=\s*)?FlutterMethodChannel\(\s*name:\s*"(?P<name>[^"\\\n]{1,200})"'),
    'kotlin': re.compile(r'(?:(?:val|var)\s+(?P<var>[A-Za-z_]\w*)\s*(?::[^=\n]{1,80})?=\s*|(?P<assign>[A-Za-z_][\w.]*)\s*=\s*)?MethodChannel\(\s*[^,()]*(?:\([^()]*\))?[^,()]*,\s*"(?P<name>[^"\\\n]{1,200})"'),
    'java': re.compile(r'(?:(?P<var>[A-Za-z_]\w*)\s*=\s*)?new\s+MethodChannel\(\s*[^,()]*(?:\([^()]*\))?[^,()]*,\s*"(?P<name>[^"\\\n]{1,200})"'),
}
HANDLER = re.compile(r'(?P<recv>[A-Za-z_][\w.]*)?(?:\?|!)?\s*\.?\s*setMethodCallHandler\s*(?:\(\s*)?(?:\{|new\b|\(|[A-Za-z_])')
METHOD_CASE = {
    'swift': re.compile(r'\bcase\s+"(?P<m>[^"\\\n]{1,120})"(?:\s*,\s*"[^"\n]*")*\s*:|\.method\s*==\s*"(?P<m2>[^"\\\n]{1,120})"'),
    'kotlin': re.compile(r'^\s*"(?P<m>[^"\\\n]{1,120})"(?:\s*,\s*"[^"\n]*")*\s*->|\.method\s*[!=]=\s*"(?P<m2>[^"\\\n]{1,120})"', re.M),
    'java': re.compile(r'\bcase\s+"(?P<m>[^"\\\n]{1,120})"\s*:|\.method\.equals\(\s*"(?P<m2>[^"\\\n]{1,120})"\s*\)|"(?P<m3>[^"\\\n]{1,120})"\.equals\(\s*call\.method\s*\)'),
}
EXTRA_LABELS = re.compile(r'"([^"\\\n]{1,120})"')
CALLED = re.compile(r'(?<![\w.$])(?:self\.|this\.)?(?P<name>[A-Za-z_]\w*)\s*\(')
NOT_CALLS = {'if', 'guard', 'switch', 'when', 'return', 'result', 'success', 'error', 'notImplemented', 'catch', 'for',
             'while', 'try', 'super', 'print', 'println', 'let', 'val', 'var', 'Result', 'FlutterError', 'Intent', 'Uri'}


def _value(match, dq='dq', sq='sq'):
    return match.group(dq) if match.group(dq) is not None else match.group(sq)


def _owner(syms, line):
    best = 0
    for index, sym in enumerate(syms):
        if sym['line'] <= line <= sym['end_line'] and sym['line'] >= syms[best]['line']:
            best = index
    return best


def _block_end(text, start):
    """Offset just after the `{...}` block that begins at or after start; strings are skipped."""
    open_at = text.find('{', start)
    if open_at < 0:
        return len(text)
    depth, i, quote = 0, open_at, None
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
        elif c == '{':
            depth += 1
        elif c == '}':
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return len(text)


def _fact(kind, owner, line, channel, method, target=''):
    return dict(owner=owner, kind=kind, callee=target[:160], line=line, value=f'{channel} {method}'[:400], value_kind=kind.split('.')[1])


def extract(path, lang, text, syms):
    """channel.call facts for Dart, channel.handler facts for Swift, Kotlin and Java."""
    if 'MethodChannel' not in text and 'setMethodCallHandler' not in text:
        return []
    starts = [0] + [m.end() for m in re.finditer('\n', text)]
    line_of = lambda offset: bisect.bisect_right(starts, offset)
    out = []
    if lang == 'dart':
        channels = {m.group('var'): _value(m) for m in DART_CHANNEL.finditer(text)}
        for m in DART_INVOKE.finditer(text):
            channel = channels.get(m.group('var'))
            if channel:
                line = line_of(m.start() + m.group(0).index('invoke'))   # the call sits on its method name
                out.append(_fact('channel.call', _owner(syms, line), line, channel, _value(m)))
        for m in DART_INLINE.finditer(text):
            line = line_of(m.start() + m.group(0).index('invoke'))
            out.append(_fact('channel.call', _owner(syms, line), line, _value(m), _value(m, 'dq2', 'sq2')))
        return out
    pattern = NATIVE_CHANNEL.get(lang)
    if pattern is None:
        return []
    channels, inline = {}, []
    for m in pattern.finditer(text):
        name = m.group('name')
        variable = m.group('var') or (m.groupdict().get('assign') or '').rpartition('.')[2]
        if variable:
            channels[variable] = name
        inline.append((m.start(), m.end(), name))
    for m in HANDLER.finditer(text):
        receiver = (m.group('recv') or '').rstrip('?!').rpartition('.')[2]
        channel = channels.get(receiver)
        if channel is None:
            # MethodChannel(messenger, "x").setMethodCallHandler { ... }: the closest channel created just before.
            before = [name for start, end, name in inline if start < m.start() and text[end:m.start()].count(';') == 0
                      and m.start() - end < 400 and ')' in text[end:m.start()]]
            channel = before[-1] if before and not receiver else None
        if channel is None:
            continue
        after = text[m.end() - 1:m.end() + 12].lstrip('( \t\n')
        if after.startswith(('null', 'nil', 'None')):
            continue   # setMethodCallHandler(null): the handler is removed
        start = m.start()
        if re.match(r'\(\s*(?:this|self)\s*\)', text[text.index('setMethodCallHandler', m.start()) + 20:][:20]):
            # setMethodCallHandler(this): the class's own onMethodCall / handle(_:result:) answers.
            declared = re.search(r'(?:fun|void|func)\s+(?:onMethodCall|handle)\s*\(', text)
            if declared is None:
                continue
            start = declared.start()
        end = _block_end(text, start)
        body = text[start:end]
        m_start = start
        cases = [(c.start(), next(g for g in c.groups() if g is not None)) for c in METHOD_CASE[lang].finditer(body)]
        for index, (offset, method) in enumerate(cases):
            following = cases[index + 1][0] if index + 1 < len(cases) else len(body)
            segment = body[offset:following]
            first_line = segment.split('\n', 1)
            several = (lang == 'swift' and first_line[0].lstrip().startswith('case')) or (lang == 'kotlin' and '->' in first_line[0])
            head = first_line[0].split('->')[0] if lang == 'kotlin' else first_line[0].split(':')[0]
            labels = [method] + (EXTRA_LABELS.findall(head)[1:] if several else [])
            # The function the branch calls, when the file declares it: `case "capture": capture(result)`.
            called = ''
            separator = '->' if lang == 'kotlin' else ':'
            label_end = segment.find(separator, segment.find('"' + method + '"') + len(method) + 2) if first_line[0].lstrip().startswith(('"', 'case')) else -1
            if label_end >= 0:
                branch = segment[label_end + len(separator):]
            else:   # call.method == "x" / .equals("x"): the branch follows the test
                branch = segment[segment.find('"' + method + '"') + len(method) + 2:]
            for call in CALLED.finditer(branch):
                if call.group('name') in NOT_CALLS:
                    continue
                if any(sym['name'] == call.group('name') and sym['kind'] in ('function', 'method') for sym in syms):
                    called = call.group('name')
                    break
            line = line_of(m_start + offset)
            for label in dict.fromkeys(labels):
                out.append(_fact('channel.handler', _owner(syms, line), line, channel, label, called))
    return out


def matches(db):
    """Every Dart channel call with its native handlers: (call fact, [(target symbol, language)])."""
    handlers = {}
    symbols_by_name = {}
    for sid, name, fid in db.execute("SELECT id,name,file_id FROM symbols WHERE kind IN ('function','method')"):
        symbols_by_name.setdefault((fid, name), []).append(sid)
    langs = dict(db.execute('SELECT id,lang FROM files'))
    for fid, owner, callee, value in db.execute("SELECT file_id,owner_id,callee,value FROM observations WHERE kind='channel.handler' ORDER BY id"):
        target = owner
        if callee:
            found = symbols_by_name.get((fid, callee), [])
            if len(found) == 1:
                target = found[0]
        handlers.setdefault(value, set()).add((target, langs.get(fid, '')))
    out = []
    for oid, fid, owner, value, line in db.execute(
            "SELECT id,file_id,owner_id,value,line FROM observations WHERE kind='channel.call' ORDER BY file_id,line,id").fetchall():
        channel, _, method = value.partition(' ')
        out.append((dict(id=oid, file_id=fid, owner=owner, channel=channel, method=method, line=line),
                    sorted(handlers.get(value, ()))))
    return out


def link(db):
    """Add Dart caller -> native handler edges. Returns the edges added."""
    out = []
    for call, targets in matches(db):
        if not targets:
            continue
        row = db.execute("""SELECT id FROM calls WHERE file_id=? AND line=? AND caller_id=?
            ORDER BY name LIKE 'invoke%Method' DESC, id LIMIT 1""", (call['file_id'], call['line'], call['owner'])).fetchone()
        if row is None:
            continue
        out.extend((call['owner'], target, row[0], 'medium') for target, _ in targets if target != call['owner'])
    db.executemany('INSERT INTO edges VALUES(?,?,?,?)', out)
    return len(out)


def report(db):
    """Channel methods with their handlers, and the ones nobody answers on either side."""
    def place(sid):
        row = db.execute('SELECT f.path,s.line,s.qname FROM symbols s JOIN files f ON f.id=s.file_id WHERE s.id=?', (sid,)).fetchone()
        return dict(file=row[0], line=row[1], symbol=row[2]) if row else None
    calls = []
    answered = set()
    for call, targets in matches(db):
        answered.add(f"{call['channel']} {call['method']}")
        calls.append(dict(channel=call['channel'], method=call['method'], caller=place(call['owner']),
                          line=call['line'], handlers=[dict(language=lang, **(place(t) or {})) for t, lang in targets]))
    unused = []
    for fid, owner, value, line in db.execute("SELECT file_id,owner_id,value,line FROM observations WHERE kind='channel.handler' ORDER BY file_id,line"):
        if value not in answered:
            channel, _, method = value.partition(' ')
            unused.append(dict(channel=channel, method=method, handler=place(owner), line=line))
    return dict(calls=calls, handlers_without_dart_call=unused)
