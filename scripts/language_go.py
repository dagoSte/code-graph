"""Go package facts and conservative local resolution; no compiler or project execution."""
from collections import defaultdict
import ast
import json
import posixpath
import re
import unicodedata

EXTENSIONS = {'.go': 'go'}
DEFINITIONS = {'function_declaration': 'function', 'method_declaration': 'method',
               'type_spec': 'class', 'type_alias': 'class'}
CALL_TYPES = ('call_expression', 'type_conversion_expression')
PLATFORMS = set('aix android darwin dragonfly freebsd hurd illumos ios js linux netbsd openbsd plan9 solaris wasip1 windows '
                '386 amd64 amd64p32 arm arm64 loong64 mips mipsle mips64 mips64le ppc64 ppc64le riscv64 s390x sparc64 wasm'.split())



def build_holds(expression):
    """A `//go:build` expression under the standard toolchain with no extra tags: True or False when that is
    fixed, None when it depends on the platform (GOOS, GOARCH, unix, cgo) or cannot be read."""
    tokens = re.findall(r'!|&&|\|\||\(|\)|[A-Za-z0-9_.]+|\S', expression)
    position = 0
    def atom():
        nonlocal position
        if position >= len(tokens):
            raise ValueError
        token = tokens[position]; position += 1
        if token == '!':
            value = atom()
            return None if value is None else not value
        if token == '(':
            value = either()
            if position >= len(tokens) or tokens[position] != ')':
                raise ValueError
            position += 1
            return value
        if not re.fullmatch(r'[A-Za-z0-9_.]+', token):
            raise ValueError
        if token in PLATFORMS or token in ('unix', 'cgo', 'gc', 'gccgo'):
            return None
        return bool(re.fullmatch(r'go1(\.\d+)?', token))   # release tags hold; custom tags are off
    def both():
        nonlocal position
        values = [atom()]
        while position < len(tokens) and tokens[position] == '&&':
            position += 1; values.append(atom())
        return False if False in values else (None if None in values else True)
    def either():
        nonlocal position
        values = [both()]
        while position < len(tokens) and tokens[position] == '||':
            position += 1; values.append(both())
        return True if True in values else (None if None in values else False)
    try:
        value = either()
    except ValueError:
        return None
    return value if position == len(tokens) else None


def nodes(root):
    pending = [root] if root is not None else []
    while pending:
        node = pending.pop()
        yield node
        pending.extend(reversed(node.named_children))


def exported(name):
    return bool(name) and unicodedata.category(name[0]) == 'Lu'


def parameters(node):
    minimum, maximum = 0, 0
    for parameter in node.named_children if node is not None else ():
        if parameter.type not in ('parameter_declaration', 'variadic_parameter_declaration'):
            continue
        count = max(1, len(parameter.children_by_field_name('name')))
        maximum += count
        if parameter.type != 'variadic_parameter_declaration':
            minimum += count
        else:
            return minimum, None
    return minimum, maximum


def literal(node):
    text = txt(node)
    if node is not None and node.type == 'raw_string_literal':
        return text[1:-1].replace('\r', '')
    if node is not None and node.type == 'interpreted_string_literal':
        try:
            return ast.literal_eval(text)
        except (SyntaxError, ValueError):
            pass
    return None


def type_name(node):
    if node is None:
        return ''
    if node.type == 'type_identifier':
        return txt(node)
    if node.type == 'qualified_type':
        return txt(node.child_by_field_name('package'))+'.'+txt(node.child_by_field_name('name'))
    if node.type == 'generic_type':
        return type_name(node.child_by_field_name('type'))+'[]'
    if node.type in ('slice_type', 'array_type'):
        return '[]' + type_name(node.child_by_field_name('element'))
    if node.type in ('pointer_type', 'parenthesized_type'):
        child = next((child for child in node.named_children if child.type != 'comment'), None)
        return ('*' if node.type == 'pointer_type' else '')+type_name(child)
    return ''


def results(node):
    """Declared result types of a function: `(T, error)` -> ['T', 'error'], `*Mux` -> ['*Mux']."""
    result = node.child_by_field_name('result')
    if result is None:
        return []
    if result.type != 'parameter_list':
        return [type_name(result)]
    out = []
    for parameter in result.named_children:
        if parameter.type == 'parameter_declaration':
            out.extend([type_name(parameter.child_by_field_name('type'))] * max(1, len(parameter.children_by_field_name('name'))))
    return out


def call_hint(node):
    """A value produced by a call whose head is a name or a selector chain: `NewRouter()`, `chi.NewRouter()`, `r.With()`."""
    while node is not None and node.type == 'parenthesized_expression':
        node = next((c for c in node.named_children if c.type != 'comment'), None)
    if node is None or node.type != 'call_expression':
        return ''
    head = node.child_by_field_name('function')
    text = txt(head) if head is not None else ''
    return 'call:' + text if re.fullmatch(r'[A-Za-z_]\w*(?:\.[A-Za-z_]\w*){0,3}', text) else ''


def literal_type(node):
    pointer = ''
    while node is not None:
        if node.type == 'parenthesized_expression':
            node = next((child for child in node.named_children if child.type != 'comment'), None)
        elif node.type == 'unary_expression' and txt(node.child_by_field_name('operator')) == '&' and not pointer:
            pointer, node = '*', node.child_by_field_name('operand')
        else:
            break
    return pointer + type_name(node.child_by_field_name('type')) if node is not None and node.type == 'composite_literal' else ''


def direct_local(node, body):
    parent = node.parent
    while parent is not None and parent.type in ('var_spec_list', 'var_declaration', 'statement_list'):
        parent = parent.parent
    return parent == body


def bindings(function):
    """Whole-function shadowing; outer parameters/locals supply conservative receiver types."""
    found, seen = defaultdict(list), set()
    def declare(node, typed):
        names = node.children_by_field_name('name')
        declared_type = node.child_by_field_name('type')
        value = node.child_by_field_name('value')
        values = [child for child in value.named_children if child.type != 'comment'] if value is not None else []
        reads = {txt(child) for child in nodes(value) if child.type == 'identifier'} if typed and node.type == 'var_spec' else set()
        for index, name in enumerate(names):
            if txt(name) != '_':
                hint = type_name(declared_type) if typed else ''
                if typed and declared_type is None and node.type == 'var_spec' and len(names) == len(values):
                    hint = literal_type(values[index])
                if node.type == 'var_spec' and (txt(name) in seen or txt(name) in reads): hint = ''
                found[txt(name)].append(hint)
    for field in ('receiver', 'parameters', 'result'):
        group = function.child_by_field_name(field)
        for parameter in group.named_children if group is not None and group.type == 'parameter_list' else ():
            declare(parameter, True)
    for parameter in nodes(function.child_by_field_name('type_parameters')):
        if parameter.type == 'type_parameter_declaration':
            declare(parameter, False)
    for node in nodes(function.child_by_field_name('receiver')):
        if node.type == 'generic_type':
            arguments = node.child_by_field_name('type_arguments')
            for argument in arguments.named_children if arguments is not None else ():
                name = txt(argument)
                if name.isidentifier() and name != '_':
                    found[name].append('')
    body = function.child_by_field_name('body')
    for node in nodes(body):
        if node.type == 'identifier': seen.add(txt(node))
        if node.type in ('var_spec', 'const_spec', 'type_spec', 'type_alias'):
            declare(node, node.type == 'var_spec' and direct_local(node, body))
        elif node.type in ('short_var_declaration', 'range_clause', 'receive_statement') and ':=' in txt(node):
            left = node.child_by_field_name('left')
            names = [child for child in left.named_children if child.type != 'comment'] if left is not None else []
            right = node.child_by_field_name('right') if node.type == 'short_var_declaration' and direct_local(node, body) else None
            values = [child for child in right.named_children if child.type != 'comment'] if right is not None else []
            reads = {txt(child) for child in nodes(right) if child.type == 'identifier'}
            for index, name in enumerate(names):
                if name.type == 'identifier' and txt(name) != '_':
                    hint = ''
                    if right is not None and len(names) == len(values):
                        hint = literal_type(values[index]) or call_hint(values[index])
                    elif right is not None and len(values) == 1 and call_hint(values[0]):
                        hint = call_hint(values[0]) + '#' + str(index)   # r, err := New()
                    found[txt(name)].append(hint if txt(name) not in seen and txt(name) not in reads else '')
        elif node.type == 'type_switch_statement':
            alias = node.child_by_field_name('alias')
            for name in alias.named_children if alias is not None else ():
                found[txt(name)].append('')
        elif node.type == 'func_literal':
            for field in ('parameters', 'result'):
                group = node.child_by_field_name(field)
                for parameter in group.named_children if group is not None and group.type == 'parameter_list' else ():
                    declare(parameter, False)
    return dict(blocked=sorted(found), scoped=scoped(function), types={name: values[0] for name, values in found.items()
                                            if len(values) == 1 and re.fullmatch(r'\*?[\w]+(?:\.[\w]+)?|call:[\w.]+(?:#\d+)?', values[0])})


def enclosing_range(node):
    """(first byte, last byte) where a local declared at node is visible: its block, for statement or function literal."""
    current = node.parent
    while current is not None and current.type not in ('block', 'for_statement', 'func_literal', 'if_statement', 'switch_statement',
                                                         'type_switch_statement', 'expression_case', 'type_case', 'communication_case',
                                                         'default_case', 'expression_switch_statement', 'select_statement'):
        current = current.parent
    current = current or node
    # A local is in scope after its declaration: `r := Repo{p: r.Save}` still reads the outer r.
    return node.end_byte, current.end_byte


def scoped(function):
    """[name, hint, first byte, last byte] for every local of a body: a declared or built type, `call:F#i`,
    `var:other` (p := c), `range:expr` (the element of a slice), or '' when unknown."""
    out = []
    first_line, last_line = function.start_byte, function.end_byte
    for field in ('receiver', 'parameters', 'result'):
        group = function.child_by_field_name(field)
        for parameter in group.named_children if group is not None and group.type == 'parameter_list' else ():
            for name in parameter.children_by_field_name('name'):
                out.append([txt(name), type_name(parameter.child_by_field_name('type')), first_line, last_line])
    body = function.child_by_field_name('body')
    for node in nodes(body):
        if node.type == 'short_var_declaration' or (node.type == 'range_clause' and ':=' in txt(node)):
            left = node.child_by_field_name('left')
            names = [c for c in left.named_children if c.type != 'comment'] if left is not None else []
            right = node.child_by_field_name('right')
            values = [c for c in right.named_children if c.type != 'comment'] if right is not None and right.type == 'expression_list' else ([right] if right is not None else [])
            first, last = enclosing_range(node)
            for index, name in enumerate(names):
                if name.type != 'identifier' or txt(name) == '_':
                    continue
                hint = ''
                if node.type == 'range_clause':
                    if index == 1 and right is not None and re.fullmatch(r'[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*', txt(right)):
                        hint = 'range:' + txt(right)
                elif len(names) == len(values):
                    value = values[index]
                    hint = literal_type(value) or call_hint(value)
                    if not hint and value.type in ('identifier', 'selector_expression') and re.fullmatch(r'[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*', txt(value)):
                        hint = 'var:' + txt(value)
                elif len(values) == 1 and call_hint(values[0]):
                    hint = call_hint(values[0]) + '#' + str(index)
                out.append([txt(name), hint, first, last])
        elif node.type == 'var_spec':
            declared = node.child_by_field_name('type')
            value = node.child_by_field_name('value')
            values = [c for c in value.named_children if c.type != 'comment'] if value is not None else []
            names = node.children_by_field_name('name')
            first, last = enclosing_range(node)
            for index, name in enumerate(names):
                hint = type_name(declared) if declared is not None else ''
                if declared is None and len(values) == len(names):
                    hint = literal_type(values[index]) or call_hint(values[index])
                out.append([txt(name), hint, first, last])
        elif node.type == 'func_literal':
            group = node.child_by_field_name('parameters')
            for parameter in group.named_children if group is not None else ():
                if parameter.type in ('parameter_declaration', 'variadic_parameter_declaration'):
                    for name in parameter.children_by_field_name('name'):
                        out.append([txt(name), type_name(parameter.child_by_field_name('type')), node.start_byte, node.end_byte])
        elif node.type in ('type_switch_statement',):
            alias = node.child_by_field_name('alias')
            for name in alias.named_children if alias is not None else ():
                out.append([txt(name), '', node.start_byte, node.end_byte])
    return out


def call_head(node):
    head = node.child_by_field_name('function') or node.child_by_field_name('type')
    generic = False
    while head is not None and head.type in ('parenthesized_expression', 'parenthesized_type', 'index_expression', 'generic_type'):
        generic |= head.type in ('index_expression', 'generic_type')
        head = (head.child_by_field_name('operand') or head.child_by_field_name('type')
                or (head.named_children[0] if head.named_children else None))
    return head, generic


def handle_call(ex, node, function_id, class_id=None):
    head, generic = call_head(node)
    name, receiver, kind, dynamic = txt(head), '', 'go_dynamic', 1
    if head is not None and head.type in ('identifier', 'type_identifier'):
        kind, dynamic = 'go_function', 0
    elif head is not None and head.type in ('selector_expression', 'qualified_type'):
        name = txt(head.child_by_field_name('field') or head.child_by_field_name('name'))
        receiver = txt(head.child_by_field_name('operand') or head.child_by_field_name('package'))
        kind, dynamic = 'go_selector', 0
    arguments = node.child_by_field_name('arguments')
    children = [child for child in arguments.named_children if child.type != 'comment'] if arguments is not None else []
    if len(name) > 160 or len(receiver) > 160:
        kind, dynamic = 'go_dynamic', 1
    ex.calls.append(dict(caller=function_id, name=name[:160], recv=kind + ('_generic' if generic else '') + '@' + str(node.start_byte),
                         recv_name=receiver[:160], line=node.start_point[0]+1, column_bytes=node.start_point[1],
                         nargs=len(children) if arguments is not None else 1,
                         splat=int(any(child.type == 'variadic_argument' for child in children)), dynamic=dynamic,
                         end=(node.end_point[0]+1, node.end_point[1])))


def collect(ex, body, owner):
    heads = set()
    for child in nodes(body):
        if child.type in CALL_TYPES:
            handle_call(ex, child, owner)
            head, _ = call_head(child)
            if head is not None and head.type in ('identifier', 'type_identifier', 'selector_expression', 'qualified_type'):
                heads.add((head.start_byte, head.end_byte, head.type))
    for child in nodes(body):
        if child.type not in ('identifier', 'selector_expression') or (child.start_byte, child.end_byte, child.type) in heads:
            continue
        if child.parent is not None and child.parent.type in ('selector_expression', 'parameter_declaration'):
            continue
        ancestor = child
        while ancestor.parent is not None and ancestor.parent.type == 'literal_element':
            ancestor = ancestor.parent
        if ancestor.parent is not None and ancestor.parent.type == 'keyed_element' and ancestor.parent.child_by_field_name('key') == ancestor:
            continue
        name, receiver = txt(child), ''
        if child.type == 'selector_expression':
            name, receiver = txt(child.child_by_field_name('field')), txt(child.child_by_field_name('operand'))
        ex.references.append(dict(owner=owner, name=name, receiver=receiver,
                                  kind='go.function_value', line=child.start_point[0]+1))


def extract(ex, root):
    module = ex.add_sym('<module>', 'module', None, root, sig='')
    def observe(owner, kind, node, value):
        ex.observations.append(dict(owner=owner, kind='go.'+kind, callee='', line=node.start_point[0]+1,
                                    value=json.dumps(value, sort_keys=True), value_kind='json'))
    package = next((txt(n.named_children[0]) for n in root.named_children if n.type == 'package_clause' and n.named_children), '')
    imports = []
    for node in nodes(root):
        if node.type == 'import_spec':
            path, alias = literal(node.child_by_field_name('path')), txt(node.child_by_field_name('name'))
            imports.append((path, alias))
            ex.imports.append((path or txt(node.child_by_field_name('path')), alias, node.start_point[0]+1))
    filename = posixpath.basename(ex.source_path or '')[:-3].removesuffix('_test')
    parts = filename.split('_')
    # A `//go:build` line that holds whatever the platform (`!tinygo`, `!purego`, `go1.21`) keeps the file;
    # one that depends on the platform, an old `// +build` line or a go:linkname excludes it.
    directives = [txt(n) for n in root.named_children if n.type == 'comment'
                  and re.match(r'//\s*(?:go:build|\+build|go:linkname)\b', txt(n))]
    if any(re.match(r'//go:build\s', d) for d in directives):   # go:build wins over the old `// +build` lines
        directives = [d for d in directives if not re.match(r'//\s*\+build\b', d)]
    constrained = any(not re.match(r'//go:build\s', d) or build_holds(d.split(None, 1)[1] if ' ' in d else '') is not True
                      for d in directives)
    conditional = ((len(parts) > 1 and parts[-1] in PLATFORMS) or filename.startswith(('_', '.'))
                   or any(path == 'C' for path, _ in imports) or constrained)
    observe(module, 'file', root, dict(package=package, imports=imports,
                                     excluded=bool(conditional or root.has_error or not package)))
    module_blocked = set()
    for declaration in root.named_children:
        if declaration.type not in ('var_declaration', 'const_declaration'):
            continue
        pending = [declaration]
        while pending:
            spec = pending.pop()
            if spec.type in ('var_spec', 'const_spec'):
                value = spec.child_by_field_name('value')
                collect(ex, value, module)
                for node in nodes(value):
                    if node.type == 'func_literal':
                        module_blocked.update(bindings(node)['blocked'])
            else:
                pending.extend(spec.named_children)
    observe(module, 'locals', root, dict(blocked=sorted(module_blocked), types={}))
    types, declarations = {}, []
    for declaration in root.named_children:
        if declaration.type == 'type_declaration':
            for node in declaration.named_children:
                if node.type not in ('type_spec', 'type_alias'):
                    continue
                name = txt(node.child_by_field_name('name'))
                value = node.child_by_field_name('type')
                kind = 'interface' if value is not None and value.type == 'interface_type' else 'class'
                sid = ex.add_sym(name, kind, module, node, exported=int(exported(name)))
                types.setdefault(name, []).append(sid)
                fields, embedded = {}, []
                if value is not None and value.type == 'struct_type':
                    for field in (n for n in nodes(value) if n.type == 'field_declaration' and n.parent is not None and n.parent.parent == value):
                        written = type_name(field.child_by_field_name('type'))
                        names = field.children_by_field_name('name')
                        if not names:
                            if written: embedded.append(written)
                        for field_name in names:
                            fields[txt(field_name)] = written
                elif value is not None and value.type == 'interface_type':
                    embedded = [type_name(n) for n in value.named_children if n.type in ('type_elem', 'constraint_elem') and type_name(next(iter(n.named_children), None))]
                observe(sid, 'symbol', node, dict(role='type', name=name, alias=node.type == 'type_alias',
                                                generic=node.child_by_field_name('type_parameters') is not None,
                                                fields=fields, embedded=embedded,
                                                underlying=type_name(value) if value is not None and value.type not in ('struct_type', 'interface_type') else ''))
                if kind == 'interface':
                    for method in value.named_children:
                        if method.type != 'method_elem':
                            continue
                        method_name = txt(method.child_by_field_name('name'))
                        minimum, maximum = parameters(method.child_by_field_name('parameters'))
                        member = ex.add_sym(method_name, 'method', sid, method, pmin=minimum, pmax=maximum,
                                            exported=int(exported(method_name)))
                        observe(member, 'symbol', method, dict(role='method', name=method_name, receiver=name,
                                                               generic=False, body=False, results=results(method),
                                                               arity=[minimum, maximum]))
        elif declaration.type in ('function_declaration', 'method_declaration'):
            declarations.append(declaration)
    for node in declarations:
        name = txt(node.child_by_field_name('name'))
        receiver = node.child_by_field_name('receiver')
        parameter = next((child for child in receiver.named_children if child.type == 'parameter_declaration'), None) if receiver is not None else None
        receiver_type = type_name(parameter.child_by_field_name('type')) if parameter is not None else ''
        base = receiver_type.lstrip('*').split('[', 1)[0]
        parent = types[base][0] if len(types.get(base, [])) == 1 else module
        kind = 'method' if receiver is not None else 'function'
        minimum, maximum = parameters(node.child_by_field_name('parameters'))
        sid = ex.add_sym(name, kind, parent if kind == 'method' else module, node,
                        pmin=minimum, pmax=maximum, exported=int(exported(name)))
        if kind == 'method':
            ex.syms[sid]['qname'] = base + '.' + name
        observe(sid, 'symbol', node, dict(role=kind, name=name, receiver=base,
                                         generic=node.child_by_field_name('type_parameters') is not None or '[' in receiver_type,
                                         body=node.child_by_field_name('body') is not None, results=results(node),
                                         arity=[minimum, maximum]))
        observe(sid, 'locals', node, bindings(node))
        collect(ex, node.child_by_field_name('body'), sid)
    return ex


def store_config(db, contents, paths):
    modules = {}
    for path in paths:
        if posixpath.basename(path) != 'go.mod':
            continue
        raw = contents.get(path, b'').decode('utf-8', 'replace')
        lines = re.findall(r'(?m)^\s*module\s+(?:"([^"\\\s]+)"|([^\s"`]+))\s*(?://[^\n]*)?$', raw)
        modules[posixpath.dirname(path)] = (lines[0][0] or lines[0][1]) if len(lines) == 1 and '/*' not in raw else None
    value = json.dumps(dict(modules=modules, workspace=any(posixpath.basename(p) == 'go.work' for p in paths)), sort_keys=True)
    previous = db.execute("SELECT v FROM meta WHERE k='go_config'").fetchone()
    db.execute("INSERT OR REPLACE INTO meta VALUES('go_config',?)", (value,))
    return previous is None or previous[0] != value


class GoPackages:
    def __init__(self, db):
        self.paths = dict(db.execute("SELECT id,path FROM files WHERE lang='go'"))
        row = db.execute("SELECT v FROM meta WHERE k='go_config'").fetchone()
        self.config = json.loads(row[0]) if row else dict(modules={}, workspace=False)
        self.files, self.locals, self.facts = {}, {}, {}
        for fid, owner, kind, value in db.execute("SELECT file_id,owner_id,kind,value FROM observations WHERE kind IN ('go.file','go.symbol','go.locals')"):
            if kind == 'go.file': self.files[fid] = json.loads(value)
            elif kind == 'go.locals': self.locals[owner] = json.loads(value)
            else: self.facts[owner] = json.loads(value)
        self.symbols = {sid: (fid, name, kind, public) for sid, fid, name, kind, public in db.execute(
            "SELECT s.id,s.file_id,s.name,s.kind,s.exported FROM symbols s JOIN files f ON f.id=s.file_id WHERE f.lang='go'")}
        self.packages = defaultdict(set)
        self.package_files = defaultdict(list)
        self.definitions = defaultdict(list)
        for fid, info in self.files.items():
            key = (posixpath.dirname(self.paths[fid]), info['package'])
            self.packages[key[0]].add(key)
            self.package_files[key].append(fid)
        for sid, fact in self.facts.items():
            fid, name, kind, public = self.symbols[sid]
            key = (posixpath.dirname(self.paths[fid]), self.files[fid]['package'])
            self.definitions[key, fact['role'], fact.get('receiver', ''), name].append(sid)

    def bind_owners(self, db):
        modules = {fid: sid for sid, (fid, _, kind, _) in self.symbols.items() if kind == 'module'}
        owners = []
        for sid, fact in self.facts.items():
            if fact['role'] != 'method':
                continue
            fid = self.symbols[sid][0]
            candidates = [target for target in self.definitions[self.package(fid), 'type', '', fact['receiver']]
                          if self.visible(target, fid)]
            owners.append((candidates[0] if len(candidates) == 1 else modules[fid], sid))
        db.executemany('UPDATE symbols SET parent_id=? WHERE id=?', owners)

    def module(self, fid):
        cache = self.__dict__.setdefault('cache_modules', {})
        if fid not in cache:
            cache[fid] = self._module(fid)
        return cache[fid]

    def _module(self, fid):
        directory = posixpath.dirname(self.paths[fid])
        while True:
            if directory in self.config['modules']:
                return directory, self.config['modules'][directory]
            if not directory: return None, None
            directory = posixpath.dirname(directory)

    def visible(self, sid, fid):
        target = self.symbols[sid][0]
        return (not self.files[target]['excluded'] and
                (self.paths[fid].endswith('_test.go') or not self.paths[target].endswith('_test.go')))

    def package(self, fid):
        return posixpath.dirname(self.paths[fid]), self.files[fid]['package']

    def imported(self, fid, alias, owner):
        if self.config['workspace'] or alias in self.locals.get(owner, {}).get('blocked', []):
            return None
        cache = self.__dict__.setdefault('cache_imported', {})
        if (fid, alias) not in cache:
            cache[fid, alias] = self._imported(fid, alias)
        return cache[fid, alias]

    def _imported(self, fid, alias):
        root, module = self.module(fid)
        if module is None: return None
        matches = set()
        for path, local in self.files[fid]['imports']:
            if path is None or local in ('_', '.') or not (path == module or path.startswith(module + '/')):
                continue
            directory = posixpath.normpath(posixpath.join(root, path[len(module):].lstrip('/'))).removeprefix('./')
            if directory == '.': directory = ''
            for key in self.packages.get(directory, ()):
                if (local or key[1]) != alias: continue
                if any(not self.files[other]['excluded'] and not self.paths[other].endswith('_test.go')
                       and self.module(other) == (root, module) for other in self.package_files[key]):
                    matches.add(key)
        return next(iter(matches)) if len(matches) == 1 else None

    def targets(self, fid, owner, name, receiver='', generic=False):
        if fid not in self.files or self.files[fid]['excluded']:
            return []
        scope = self.locals.get(owner, {})
        package = self.package(fid)
        if not receiver:
            if name in scope.get('blocked', []) or name == 'init' or any(local == '.' for _, local in self.files[fid]['imports']):
                return []
            candidates = self.definitions[package, 'function', '', name]
        elif receiver in scope.get('types', {}):
            raw = scope['types'][receiver].lstrip('*')
            alias, dot, type_name = raw.partition('.')
            if alias in scope.get('blocked', []): return []
            type_package = self.imported(fid, alias, owner) if dot else package
            type_name = type_name if dot else alias
            types = [sid for sid in self.definitions[type_package, 'type', '', type_name] if self.visible(sid, fid)
                     and (type_package == self.package(fid) or self.symbols[sid][3])]
            if len(types) != 1 or self.symbols[types[0]][2] == 'interface' or self.facts[types[0]]['alias'] or self.facts[types[0]]['generic']:
                return []
            package = type_package
            candidates = self.definitions[package, 'method', type_name, name]
        else:
            package = self.imported(fid, receiver, owner)
            candidates = self.definitions[package, 'function', '', name]
        candidates = [sid for sid in candidates if self.visible(sid, fid) and self.facts[sid].get('body')
                      and (not generic or self.facts[sid]['generic'])
                      and (package == self.package(fid) or self.symbols[sid][3])]
        return candidates if len(candidates) == 1 else []

    # ------------------------------------------------------------ typed receivers
    def type_ref(self, fid, text):
        """The project type symbol a written type names in file fid: 'Mux', '*Mux', 'chi.Router'."""
        raw = text.lstrip('*').split('[', 1)[0]
        if not raw:
            return None
        alias, dot, name = raw.partition('.')
        package = self.imported(fid, alias, None) if dot else self.package(fid)
        if package is None:
            return None
        found = [sid for sid in self.definitions[package, 'type', '', name if dot else alias] if self.visible(sid, fid)]
        if len(found) != 1:
            return None
        fact = self.facts[found[0]]
        if fact.get('alias') or fact.get('underlying'):
            underlying = fact.get('underlying', '')
            return self.type_ref(self.symbols[found[0]][0], underlying) if underlying and fact.get('alias') else found[0]
        return found[0]

    def type_package(self, sid):
        return self.package(self.symbols[sid][0])

    def field_type(self, type_sid, name, seen=None):
        seen = seen or set()
        if type_sid in seen:
            return None
        seen.add(type_sid)
        fact = self.facts[type_sid]
        fid = self.symbols[type_sid][0]
        if name in fact.get('fields', {}):
            return self.type_ref(fid, fact['fields'][name])
        for embedded in fact.get('embedded', []):
            inner = self.type_ref(fid, embedded)
            if inner is not None:
                found = self.field_type(inner, name, seen)
                if found is not None:
                    return found
        return None

    def methods(self, type_sid, name, seen=None):
        """Methods named name of a project type, promoted through embedded fields."""
        seen = seen or set()
        if type_sid in seen:
            return []
        seen.add(type_sid)
        fact = self.facts[type_sid]
        own = [sid for sid in self.definitions[self.type_package(type_sid), 'method', fact['name'], name]]
        if own:
            return own
        fid = self.symbols[type_sid][0]
        found = []
        for embedded in fact.get('embedded', []):
            inner = self.type_ref(fid, embedded)
            if inner is not None:
                found.extend(self.methods(inner, name, seen))
        return found

    def implementations(self, interface_sid, name):
        """Methods named name of project types that have every method of the interface (Go needs no declaration)."""
        cache = self.__dict__.setdefault('cache_implementations', {})
        if (interface_sid, name) not in cache:
            cache[interface_sid, name] = self._implementations(interface_sid, name)
        return list(cache[interface_sid, name])

    def _implementations(self, interface_sid, name):
        if 'implementers' not in self.__dict__:
            self.implementers, self.declared_methods = defaultdict(set), defaultdict(set)
            for key, sids in self.definitions.items():
                if key[1] == 'method':
                    self.declared_methods[key[0], key[2]].update(self.symbols[sid][1] for sid in sids)
                    if any(self.facts[sid].get('body') for sid in sids):
                        self.implementers[key[0], key[2]].add(key[3])
        required = self.declared_methods.get((self.type_package(interface_sid), self.facts[interface_sid]['name']), set())
        out = []
        for (package_key, type_name), names in self.implementers.items():
            if required and required <= names:
                out.extend(sid for sid in self.definitions[package_key, 'method', type_name, name] if self.facts[sid].get('body'))
        return out

    def scoped_hint(self, owner, name, line):
        """The declaration of name visible at line: the innermost block that declares it before the line."""
        hits = [e for e in self.locals.get(owner, {}).get('scoped', []) if e[0] == name and e[2] <= line <= e[3]]
        if not hits:
            return None
        return min(hits, key=lambda e: (e[3] - e[2], -e[2]))[1]

    def element_text(self, fid, owner, expression, line, depth):
        """The element type text of the slice an expression names: `cmds` declared `[]*Command`, or `c.commands`."""
        parts = expression.split('.')
        if len(parts) == 1:
            text = self.scoped_hint(owner, parts[0], line) or ''
            return (fid, text[2:]) if text.startswith('[]') else (None, '')
        holder = self.value_type(fid, owner, '.'.join(parts[:-1]), depth + 1, line)
        if holder is None:
            return None, ''
        text = self.facts[holder].get('fields', {}).get(parts[-1], '')
        return (self.symbols[holder][0], text[2:]) if text.startswith('[]') else (None, '')

    def name_type(self, fid, owner, name, depth, line=0):
        hint = self.scoped_hint(owner, name, line) if line else None
        if hint is None:
            hint = self.locals.get(owner, {}).get('types', {}).get(name)
        if not hint:
            return None
        base = hint.lstrip('*').split('.')[0].split('[')[0]
        if ':' not in hint and base in self.locals.get(owner, {}).get('blocked', []):
            return None   # a local type or a type parameter with that name hides the package type
        if hint.startswith('call:'):
            head, _, index = hint[5:].partition('#')
            return self.call_result(fid, owner, head, int(index or 0), depth + 1, line)
        if hint.startswith('var:'):
            return self.value_type(fid, owner, hint[4:], depth + 1, line)
        if hint.startswith('range:'):
            context, element = self.element_text(fid, owner, hint[6:], line, depth)
            return self.type_ref(context, element) if element else None
        return self.type_ref(fid, hint)

    def value_type(self, fid, owner, text, depth=0, line=0):
        """The project type of a receiver expression: a local, a call, a field chain; None when not followed."""
        if depth > 12:
            return None
        text = ' '.join(text.split())
        call = re.fullmatch(r'([A-Za-z_]\w*(?:\.[A-Za-z_]\w*){0,3})\((.*)\)', text)
        if call and call.group(2).count('(') == call.group(2).count(')'):
            return self.call_result(fid, owner, call.group(1), 0, depth + 1, line)
        if not re.fullmatch(r'[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*', text):
            return None
        parts = text.split('.')
        current = self.name_type(fid, owner, parts[0], depth, line)
        for part in parts[1:]:
            if current is None:
                return None
            current = self.field_type(current, part)
        return current

    def resolve_call(self, fid, owner, head, depth=0, line=0):
        """(targets, confidence) of a call by its head text: F, pkg.F, value.M, value.field.M."""
        if '.' not in head:
            return self.targets(fid, owner, head, ''), 'high'
        receiver, _, name = head.rpartition('.')
        direct = self.targets(fid, owner, name, receiver)
        if direct:
            return direct, 'high'
        first = receiver.split('.')[0]
        if first not in self.locals.get(owner, {}).get('types', {}) and self.scoped_hint(owner, first, line) is None:
            return [], None
        kind = self.value_type(fid, owner, receiver, depth, line)
        if kind is None:
            return [], None
        if self.symbols[kind][2] == 'interface':
            declared = self.definitions[self.type_package(kind), 'method', self.facts[kind]['name'], name]
            return declared + [sid for sid in self.implementations(kind, name) if sid not in declared], 'medium'
        found = [sid for sid in self.methods(kind, name) if self.visible(sid, fid)]
        return found, 'high' if len(found) == 1 else 'medium'

    def call_result(self, fid, owner, head, index, depth, line=0):
        found, confidence = self.resolve_call(fid, owner, head, depth, line)
        if len(found) != 1 and not (found and confidence == 'medium' and self.symbols[found[0]][2] == 'method'):
            return None
        sid = found[0]
        produced = self.facts[sid].get('results', [])
        if index >= len(produced) or not produced[index]:
            return None
        return self.type_ref(self.symbols[sid][0], produced[index])

    def call_targets(self, fid, owner, name, receiver='', generic=False, line=0):
        """[(symbol, confidence)]: the declared bindings first, then receivers typed from calls, fields and interfaces."""
        found = self.targets(fid, owner, name, receiver, generic)
        if found or not receiver or fid not in self.files or self.files[fid]['excluded']:
            return [(sid, 'high') for sid in found]
        first = receiver.split('.')[0].split('(')[0]
        if (first in self.locals.get(owner, {}).get('blocked', []) and first not in self.locals.get(owner, {}).get('types', {})
                and self.scoped_hint(owner, first, line) is None):
            return []
        targets, confidence = self.resolve_call(fid, owner, receiver + '.' + name, 0, line) if '(' not in receiver else ([], None)
        if '(' in receiver:
            kind = self.value_type(fid, owner, receiver, 0, line)
            if kind is None:
                return []
            if self.symbols[kind][2] == 'interface':
                declared = self.definitions[self.type_package(kind), 'method', self.facts[kind]['name'], name]
                targets, confidence = declared + [sid for sid in self.implementations(kind, name) if sid not in declared], 'medium'
            else:
                targets = [sid for sid in self.methods(kind, name) if self.visible(sid, fid)]
                confidence = 'high' if len(targets) == 1 else 'medium'
        return [(sid, confidence) for sid in targets]
