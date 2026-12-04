"""Dart libraries, static calls and calls on objects whose class is declared or constructed in the source; never run project code."""
from collections import defaultdict
import json
import hashlib
from pathlib import Path
import posixpath
import re
from urllib.parse import unquote, urljoin, urlsplit

EXTENSIONS = {'.dart': 'dart'}
DEFINITIONS = {'function_signature': 'function', 'class_definition': 'class'}
CALL_TYPES = ('argument_part',)


def within(path,directory):
    return (directory=='.' and not path.startswith(('../','/'))) or path==directory or path.startswith(directory.rstrip('/')+'/')


def file_uri_path(uri):
    if not isinstance(uri,str) or any(ord(c)<32 for c in uri) or '?' in uri or '#' in uri:raise ValueError('unsupported URI')
    uri.encode('utf-8',errors='strict')
    parsed=urlsplit(uri)
    if parsed.scheme!='file' or parsed.netloc or not parsed.path.startswith('/') or parsed.path.startswith('//'):raise ValueError('file URI required')
    if re.search(r'%(?![0-9a-fA-F]{2})|%(?:2f|5c|00)',parsed.path,re.I):raise ValueError('unsupported escape')
    path=unquote(parsed.path,encoding='utf-8',errors='strict')
    if '\\' in path or any(ord(c)<32 for c in path):raise ValueError('unsupported path')
    return posixpath.normpath(path)


def invalid_constant(value):
    raise ValueError('invalid JSON constant')


def package_config(raw,root):
    """None means opaque; mappings are source-relative directories or external None."""
    try:
        data=json.loads(raw.decode('utf-8'),parse_constant=invalid_constant)
        if not isinstance(data,dict) or type(data.get('configVersion')) is not int or data['configVersion']!=2:return None
        packages=data.get('packages')
        if not isinstance(packages,list) or len(packages)>500:return None
        project=Path(root).resolve();anchor=project.as_posix();base=(project/'.dart_tool/package_config.json').as_uri()
        entries=[];names=set();roots=set()
        for package in packages:
            if not isinstance(package,dict):return None
            name=package.get('name');rawroot=package.get('rootUri');rawpackage=package.get('packageUri','')
            if not isinstance(name,str) or not re.fullmatch(r"[A-Za-z0-9._~!$&'()*+,;=@-]+",name) or not name.strip('.') or name in names:return None
            if not isinstance(rawroot,str) or not isinstance(rawpackage,str):return None
            # Validate originals: urlsplit/urljoin can discard leading spaces or empty delimiters.
            if any(ord(c)<=32 or c in '\\?#' for c in rawroot+rawpackage):return None
            if 'languageVersion' in package and (not isinstance(package['languageVersion'],str) or not re.fullmatch(r'(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)',package['languageVersion'])):return None
            part=urlsplit(rawpackage)
            if part.scheme or part.netloc or rawpackage.startswith('/'):return None
            directory=file_uri_path(urljoin(base,rawroot))
            exported=file_uri_path(urljoin(Path(directory).as_uri().rstrip('/')+'/',rawpackage))
            if not within(exported,directory) or directory in roots:return None
            # External packages may be inspected lexically, never read or followed.
            if not within(directory,anchor) and (within(anchor,exported) or within(exported,anchor)):return None
            entries.append((name,directory,exported));names.add(name);roots.add(directory)
        for i,(_,directory,exported) in enumerate(entries):
            for j,(_,other,_) in enumerate(entries):
                if i!=j and within(other,directory) and (within(other,exported) or within(exported,other)):return None
        return {name:posixpath.relpath(exported,anchor) if within(directory,anchor) else None
                for name,directory,exported in entries}
    except (ValueError,TypeError,UnicodeError):
        return None


def nodes(root, prune=False):
    """Every named node under root; with prune, local function declarations below root are not entered."""
    pending = [root] if root is not None else []
    while pending:
        node = pending.pop()
        yield node
        if prune and node is not root and node.type == 'local_function_declaration': continue
        pending.extend(reversed(node.named_children))


def children(node):
    return [child for child in node.named_children if child.type not in ('comment', 'documentation_comment')]


def names(node):
    return [txt(child) for child in node.named_children if child.type == 'identifier']


def declared_type(items):
    """The class name of an explicit declared type among sibling nodes: `Repo`, `Repo?`; generics keep the outer name."""
    found = [txt(n) for n in items if n.type == 'type_identifier']
    return found[0] if found else ''


def awaited(lead):
    """T in a declared `Future<T>` or `FutureOr<T>` return type."""
    for i, node in enumerate(lead):
        if node.type == 'type_identifier' and txt(node) in ('Future','FutureOr') and i+1 < len(lead) and lead[i+1].type == 'type_arguments':
            inner = lead[i+1].named_children
            return txt(inner[0]) if len(inner) == 1 and inner[0].type == 'type_identifier' else ''
    return ''


COLLECTIONS = ('List','Iterable','Set')


def element_type(lead):
    """T in a declared `List<T>`, `Iterable<T>` or `Set<T>`."""
    for i, node in enumerate(lead):
        if node.type == 'type_identifier' and txt(node) in COLLECTIONS and i+1 < len(lead) and lead[i+1].type == 'type_arguments':
            inner = lead[i+1].named_children
            return txt(inner[0]) if len(inner) == 1 and inner[0].type == 'type_identifier' else ''
    return ''


def parameter_facts(signature):
    """Declared parameters in order: name, named or positional, type, and for a function-typed parameter the
    types of its own parameters (what a closure passed there receives)."""
    group = next((n for n in signature.named_children if n.type == 'formal_parameter_list'), None)
    out = []
    for node in nodes(group):
        if node.type != 'formal_parameter': continue
        parent = node.parent
        while parent is not None and parent != group and parent.type != 'formal_parameter': parent = parent.parent
        if parent != group: continue
        name = node.child_by_field_name('name')
        own = next((n for n in node.named_children if n.type == 'constructor_param'), None)
        label = txt(name) if name is not None else (names(own)[-1] if own is not None and names(own) else '')
        if not label: continue
        named = node.parent.type == 'optional_formal_parameters' and txt(node.parent).startswith('{')
        lead = [n for n in node.named_children if name is None or n.start_byte < name.start_byte]
        fact = dict(name=label, named=named, type=declared_type(lead))
        function = next((n for n in lead if n.type == 'function_type'), None)
        if function is not None:
            listed = next((n for n in function.named_children if n.type == 'parameter_type_list'), None)
            fact['fn'] = [declared_type(n.named_children[0].named_children if n.named_children and n.named_children[0].type == 'typed_identifier' else n.named_children)
                          for n in (listed.named_children if listed is not None else []) if n.type.endswith('parameter_type')]
        out.append(fact)
    return out


def callee(selector):
    """(name, receiver) of the call a `(...)` selector makes, encoded like calls; ('', '') when unknown."""
    parent = selector.parent
    if parent is None: return '', ''
    siblings = [c for c in parent.children if c.type not in ('comment','documentation_comment')]
    before = siblings[:siblings.index(selector)]
    if before and before[-1].type == 'identifier' and (len(before) == 1 or before[-2].type not in ('selector',)):
        return txt(before[-1]), ''
    if before and member_name(before[-1]):
        for start in range(len(before)-2, -1, -1):
            if before[start].type not in ('identifier','this','super'): continue
            encoded = chain(before[start:-1])
            if encoded and (start == 0 or before[start-1].type != 'selector'): return member_name(before[-1]), encoded
    return '', ''


def closure_slot(parameter):
    """For an untyped parameter of a closure passed as an argument: 'callee~receiver~slot~index', else ''.
    slot is the argument position, or the label of a named argument."""
    group = parameter.parent
    function = group.parent if group is not None else None
    if function is None or function.type != 'function_expression' or group.type != 'formal_parameter_list': return ''
    holder = function.parent
    if holder is None or holder.type not in ('argument','named_argument'): return ''
    arguments = holder.parent
    if arguments is None or arguments.type != 'arguments': return ''
    selector = arguments.parent.parent if arguments.parent is not None and arguments.parent.type == 'argument_part' else None
    if selector is None or selector.type != 'selector': return ''
    name, receiver = callee(selector)
    if not name: return ''
    if holder.type == 'named_argument':
        label = names(next((c for c in holder.named_children if c.type == 'label'), holder))
        slot = 'n:'+(label[0] if label else '')
    else:
        slot = 'p:'+str([c for c in arguments.named_children if c.type == 'argument'].index(holder))
    index = [c for c in group.named_children if c.type == 'formal_parameter'].index(parameter)
    return '~'.join((name, receiver, slot, str(index)))


def is_call(node):
    return node.type == 'selector' and any(c.type == 'argument_part' for c in node.named_children)


def chain(items):
    """Encode `a.b(x).c` as segments `a`, `b()`, `c` (a call keeps `()`); `ref.read(P)` becomes `@read:P`.
    '' when the expression is not a plain chain from an identifier, this or super."""
    if not items or items[0].type not in ('identifier','this','super'): return ''
    segments, i = [txt(items[0])], 1
    while i < len(items):
        node = items[i]
        if node.type == 'selector' and txt(node) == '!': i += 1; continue  # x! keeps x's class
        name = member_name(node)
        if name:
            if i+1 < len(items) and is_call(items[i+1]):
                if name in READS and provider_argument(items[i+1]) and len(segments) == 1:
                    segments = ['@read:'+provider_argument(items[i+1])]
                else:
                    segments.append(name+'()')
                i += 2
                continue
            segments.append(name); i += 1
        elif is_call(node) and len(segments) == 1 and not segments[0].endswith('()') and items[0].type == 'identifier':
            segments[0] += '()'; i += 1
        else:
            return ''
    return '.'.join(segments)


def created_type(items):
    """`Repo(...)`, `Repo.named(...)`, `make(...)`, `Repo.of(...)`: a constructor or a call whose declared return
    type gives the value's class; `ref.read(provider)`: the provider's value. Checked at resolution."""
    items = [n for n in items if n.type not in ('const_builtin',)]
    # A cascade evaluates to its receiver: `Log()..record(e)` is a Log.
    while items and items[-1].type == 'cascade_section': items = items[:-1]
    if len(items) == 1 and items[0].type == 'if_null_expression':
        # a ?? b: both sides must name the same class.
        first = [n for n in items[0].named_children if items[0].field_name_for_named_child(list(items[0].named_children).index(n)) == 'first']
        second = [n for n in items[0].named_children if n not in first]
        sides = [created_type(first) or (chain(first) and 'expr:'+chain(first)), created_type(second) or (chain(second) and 'expr:'+chain(second))]
        return '|'.join(sorted(set(sides))) if all(sides) else ''
    if len(items) == 1 and items[0].type in ('new_expression','const_object_expression'):
        kids = children(items[0])
        typename = next((n for n in kids if n.type == 'type_identifier'), None)
        named = [txt(n) for n in kids if n.type == 'identifier']
        return 'new:'+txt(typename)+('.'+named[0] if named else '') if typename is not None and len(named) <= 1 else ''
    if len(items) == 1 and items[0].type == 'unary_expression':
        inner = children(items[0])
        if len(inner) == 1 and inner[0].type == 'await_expression':
            encoded = chain(children(inner[0]))
            return 'await:'+encoded if encoded.endswith('()') else ''
    encoded = chain(items)
    if encoded.startswith('@read:') and '.' not in encoded: return 'read:'+encoded[6:]
    return 'expr:'+encoded if encoded and (encoded.endswith('()') or '.' in encoded) else ''


READS = ('read','watch')


def provider_argument(selector):
    """The provider a `.read(P)` / `.watch(P.notifier)` argument names, encoded as `P` or `P!notifier`; '' otherwise."""
    part = next((c for c in selector.named_children if c.type == 'argument_part'), None)
    arguments = next((c for c in part.named_children if c.type == 'arguments'), None) if part is not None else None
    items = children(arguments) if arguments is not None else []
    if len(items) != 1 or items[0].type != 'argument': return ''
    inner = children(items[0])
    if len(inner) == 1 and inner[0].type == 'identifier': return txt(inner[0])
    if len(inner) == 2 and inner[0].type == 'identifier' and selector_name(inner[1]) == 'notifier': return txt(inner[0])+'!notifier'
    return ''


def provider_fact(values):
    """Riverpod: `Provider<T>(...)` gives T on read; `XNotifierProvider<N, S>(...)` gives N on read(p.notifier)."""
    if len(values) == 1 and values[0].type == 'relational_expression':
        # The grammar reads `Provider<T>(build)` as (Provider < T) > (build).
        left = children(values[0])
        inner = children(left[0]) if left and left[0].type == 'relational_expression' else []
        if len(inner) == 3 and inner[0].type == 'identifier' and txt(inner[0]) in ('Provider','ChangeNotifierProvider') and inner[2].type == 'identifier':
            return dict(provides=txt(inner[2]))
        return {}
    if not values or values[0].type != 'identifier' or not txt(values[0]).endswith('Provider'): return {}
    kind = txt(values[0])
    for selector in values[1:]:
        part = next((c for c in selector.named_children if c.type == 'argument_part'), None)
        if part is None:
            if selector_name(selector) in ('autoDispose',): continue
            return {}
        arguments = next((c for c in part.named_children if c.type == 'type_arguments'), None)
        listed = arguments.named_children if arguments is not None else []
        if not listed or listed[0].type != 'type_identifier': return {}
        # Count type arguments, not their nested generics: `<C, List<T>>` has two.
        types = [txt(n) for n in listed if n.type == 'type_identifier']
        if any(n.type not in ('type_identifier','type_arguments','nullable_type') for n in listed): return {}
        if kind in ('Provider','ChangeNotifierProvider') and len(types) == 1: return dict(provides=types[0])
        if kind.endswith('NotifierProvider') and kind != 'ChangeNotifierProvider' and len(types) == 2: return dict(notifier=types[0])
        return {}
    return {}


SCOPES = ('block','function_body','function_expression_body','function_expression','for_statement','switch_statement_case',
          'switch_expression_case','catch_clause','lambda_expression','local_function_declaration')


def scope(*roots):
    blocked, opaque, types, fields, scoped = set(), False, {}, set(), defaultdict(list)
    def typed(name, value, node=None):
        """Several declarations of one name keep every spec: they must all name the same class. Each also keeps
        the lines where it is in scope, so a call inside one block uses that block's declaration."""
        if not name: return
        if node is not None:
            holder = node.parent
            while holder is not None and holder.type not in SCOPES: holder = holder.parent
            if holder is not None: scoped[name].append([value, node.start_point[0]+1, holder.end_point[0]+1])
        previous = types.get(name)
        if previous is None or previous == value: types[name] = value
        elif '?' in (previous, value): types[name] = '?'
        else: types[name] = '|'.join(sorted(set(previous.split('|')) | {value}))
    promoted = set()
    for root in roots:
        for node in nodes(root):
            if node.type in ('type_test_expression','type_cast_expression','switch_statement','switch_expression'):
                # `x is T`, `x as T` and `switch (x) { case T(): }` can promote x to a subtype: its static type
                # is then not the declared one.
                subject = next((c for c in node.named_children if c.type in ('identifier','parenthesized_expression')), None)
                if subject is not None and subject.type == 'parenthesized_expression':
                    subject = next((c for c in subject.named_children if c.type == 'identifier'), None)
                if subject is not None: promoted.add(txt(subject))
            if node.type.endswith('pattern'):
                # Names a pattern binds shadow everything else in the function: block every identifier inside it.
                for inner in nodes(node):
                    if inner.type == 'identifier':
                        blocked.add(txt(inner)); typed(txt(inner), '?')
            if node.type in ('formal_parameter', 'initialized_variable_definition') or (node.type == 'function_signature' and node != root):
                name = node.child_by_field_name('name')
                if name is not None:
                    blocked.add(txt(name))
                    if node.type != 'function_signature':
                        items = [n for n in node.named_children if n != name]
                        values = [n for n in items if n.start_byte > name.start_byte]
                        lead = [n for n in items if n.start_byte < name.start_byte]
                        typed(txt(name), ('list:'+element_type(lead) if element_type(lead) else declared_type(lead)) or
                              (created_type(values) if node.type == 'initialized_variable_definition' else '') or '?', node)
                elif node.type == 'formal_parameter':
                    blocked.update(names(node))
                    own = next((n for n in node.named_children if n.type == 'constructor_param'), None)
                    if own is not None: fields.update(names(own))
                    else:
                        slot = closure_slot(node) if len(node.named_children) == 1 else ''
                        for value in names(node): typed(value, 'param:'+slot if slot else '?', node)
            elif node.type in ('initialized_identifier','static_final_declaration'):
                blocked.update(names(node)[:1])
                for value in names(node)[:1]: typed(value, '?')
            elif node.type == 'for_loop_parts':
                # for (final T x in items): only x is bound; items is an ordinary expression.
                name = node.child_by_field_name('name')
                if name is not None:
                    blocked.add(txt(name))
                    values = [n for n in node.named_children if n.start_byte > name.start_byte]
                    source = chain(values)
                    typed(txt(name), declared_type([n for n in node.named_children if n.start_byte < name.start_byte]) or
                          ('each:'+source if source and '(' not in source else '?'), node)
            elif node.type in ('catch_parameters', 'inferred_parameters'):
                blocked.update(names(node))
                for value in names(node): typed(value, '?')
            elif node.type == 'type_parameter':
                blocked.update(txt(child) for child in node.named_children if child.type == 'type_identifier')
    out = dict(blocked=sorted(blocked), opaque=opaque, types=dict(sorted(types.items())), fields=sorted(fields))
    if promoted: out['promoted'] = sorted(promoted)
    several = {name: entries for name, entries in scoped.items() if len({entry[0] for entry in entries}) > 1}
    if several: out['scoped'] = dict(sorted(several.items()))
    return out


def parameters(signature):
    group = next((n for n in signature.named_children if n.type == 'formal_parameter_list'), None)
    minimum, maximum = 0, 0
    for node in nodes(group):
        if node.type != 'formal_parameter': continue
        # Function-typed parameter signatures contain their own parameter list.
        parent = node.parent
        while parent is not None and parent != group and parent.type != 'formal_parameter':
            parent = parent.parent
        if parent != group: continue
        maximum += 1
        if node.parent.type != 'optional_formal_parameters': minimum += 1
    return minimum, maximum


def selector_name(node):
    if node.type != 'selector': return ''
    parts = children(node)
    if len(parts) == 1 and parts[0].type in ('unconditional_assignable_selector','conditional_assignable_selector'):
        ids = names(parts[0])
        if len(ids) == 1: return ids[0]
    return ''


def member_name(node):
    """`.name`, `?.name` (inside a selector) or a bare `.name` after super."""
    if node.type in ('unconditional_assignable_selector','conditional_assignable_selector'):
        ids = names(node)
        return ids[0] if len(ids) == 1 else ''
    return selector_name(node) if node.type == 'selector' else ''


def handle_call(ex, node, function_id, class_id=None):
    node = node.parent  # argument_part belongs to the invocation selector.
    siblings = [child for child in node.parent.children if child.type not in ('comment','documentation_comment')]
    position = siblings.index(node)
    before = siblings[:position]
    name, receiver, head = '', '', []
    if before and before[-1].type == 'identifier':
        head, name = before[-1:], txt(before[-1])
        if before[-1].start_byte in ex.shorthands:
            # `.circular(8)`: a static member of the type the context expects, which is not known here.
            ex.calls.append(dict(caller=function_id, name=name[1:], recv='dart_shorthand', recv_name='.',
                                 line=before[-1].start_point[0]+1, column_bytes=before[-1].start_point[1],
                                 nargs=None, splat=0, dynamic=0, end=(node.end_point[0]+1,node.end_point[1])))
            return head
    elif before and member_name(before[-1]):
        # The receiver is the chain before the method name: a.b, this.x, f(..), a.b(..).c, ref.read(provider).
        for start in range(len(before)-2, -1, -1):
            if before[start].type not in ('identifier','this','super'): continue
            encoded = chain(before[start:-1])
            if encoded and (start == 0 or before[start-1].type not in ('selector',)):
                head, name, receiver = before[start:], member_name(before[-1]), encoded
                break
    if head:
        start = position-len(head)
        if start and siblings[start-1].type == 'selector': name, receiver = '', ''
    arguments = next((n for n in nodes(node) if n.type == 'arguments'), None)
    # A call on a receiver is placed at its method name: a chain can span several lines.
    start = (before[-1] if receiver else head[0]) if name else node
    ex.calls.append(dict(caller=function_id, name=name or '<indirect>', recv='dart_selector' if receiver else 'dart_function',
                         recv_name=receiver, line=start.start_point[0]+1, column_bytes=start.start_point[1],
                         nargs=len(children(arguments)) if arguments is not None else 0,
                         splat=0, dynamic=int(not name), end=(node.end_point[0]+1,node.end_point[1])))
    return head if name else []


def created(ex, node, owner):
    """`new C()`, `const C.named()`: a constructor call, recorded like `C.named()` so it resolves to the constructor."""
    kids = children(node)
    typename = next((n for n in kids if n.type == 'type_identifier'), None)
    arguments = next((n for n in kids if n.type == 'arguments'), None)
    if typename is None or arguments is None: return False
    named = next((n for n in kids if n.type == 'identifier' and n.start_byte > typename.start_byte), None)
    if any(n.type not in ('type_identifier','identifier','arguments','type_arguments','const_builtin','new_builtin') for n in kids): return False
    name, receiver = (txt(named), txt(typename)) if named is not None else (txt(typename), '')
    if typename.start_byte in ex.shorthands:   # const .all(1)
        name, receiver = txt(typename)[1:], '.'
    ex.calls.append(dict(caller=owner, name=name, recv='dart_shorthand' if receiver == '.' else 'dart_selector' if receiver else 'dart_function', recv_name=receiver,
                         line=typename.start_point[0]+1, column_bytes=typename.start_point[1],
                         nargs=len(children(arguments)), splat=0, dynamic=0, end=(node.end_point[0]+1,node.end_point[1])))
    return True


def cascaded(ex, node, owner):
    """`x..m(a)`: a call of m on x, the expression before the first cascade."""
    selector = next((c for c in node.named_children if c.type == 'cascade_selector'), None)
    if selector is None or not any(c.type == 'argument_part' for c in node.named_children): return False
    ids = names(selector)
    parent = node.parent
    if len(ids) != 1 or parent is None: return False
    siblings = [c for c in parent.named_children if c.type not in ('comment','documentation_comment')]
    prefix = siblings[:next(i for i, c in enumerate(siblings) if c.type == 'cascade_section')]
    declared = parent.child_by_field_name('name')
    if declared is not None: prefix = [c for c in prefix if c.start_byte > declared.start_byte]  # final x = C()..m()
    elif parent.type in ('initialized_identifier','static_final_declaration') and prefix: prefix = prefix[1:]
    receiver = chain(prefix) or (created_type(prefix) if prefix and prefix[0].type in ('new_expression','const_object_expression') else '')
    if not receiver: return False
    if receiver.startswith('new:'): receiver = receiver[4:]+'()'  # const C.named()..m(): the constructor's result
    ex.calls.append(dict(caller=owner, name=ids[0], recv='dart_selector', recv_name=receiver, line=selector.start_point[0]+1,
                         column_bytes=selector.start_point[1], nargs=None, splat=0, dynamic=0, end=(node.end_point[0]+1,node.end_point[1])))
    return True


def generic_call(ex, node, owner):
    """`x.m<T>(a)` read by the grammar as `(x.m < T) > (a)`. Dart has no chained comparison (`a < b > c` does not
    compile), so this shape is always a generic call: record it like the grammar's own `x.m<T, U>(a)`."""
    parts = children(node)
    if len(parts) != 3 or parts[0].type != 'relational_expression' or txt(parts[1]) != '>' or parts[2].type != 'parenthesized_expression':
        return False
    inner = children(parts[0])
    if len(inner) < 3 or txt(inner[-2]) != '<' or inner[-1].type not in ('identifier','type_identifier'):
        return False
    items = inner[:-2]
    if len(items) == 1 and items[0].type in ('unary_expression','await_expression'):
        current = items[0]
        while current.type in ('unary_expression','await_expression') and len(children(current)) >= 1:
            items = children(current)
            if len(items) == 1 and items[0].type in ('unary_expression','await_expression'):
                current = items[0]
                continue
            break
    if not items or not member_name(items[-1]):
        return False
    receiver = chain(items[:-1]) if len(items) > 1 else ''
    name = member_name(items[-1])
    if len(items) > 1 and not receiver:
        return False
    if len(items) == 1:   # m<T>(a): a call of a function or a local
        name, receiver = txt(items[0]), ''
    ex.calls.append(dict(caller=owner, name=name, recv='dart_selector' if receiver else 'dart_function', recv_name=receiver,
                         line=items[-1].start_point[0]+1, column_bytes=items[-1].start_point[1], nargs=1, splat=0, dynamic=0,
                         end=(node.end_point[0]+1, node.end_point[1])))
    return True


def collect(ex, root, owner):
    heads = set()
    for node in nodes(root, prune=True):
        if node.type == 'relational_expression' and generic_call(ex, node, owner):
            continue
        if node.type == 'selector' and any(child.type == 'argument_part' for child in node.named_children):
            argument = next(child for child in node.named_children if child.type == 'argument_part')
            for head in handle_call(ex, argument, owner): heads.add((head.start_byte,head.end_byte))
        elif node.type in ('new_expression','const_object_expression') and created(ex, node, owner):
            continue
        elif node.type == 'cascade_section' and cascaded(ex, node, owner):
            continue
        elif node.type in ('new_expression','const_object_expression','cascade_section'):
            if any(child.type in ('arguments','argument_part') for child in node.named_children):
                ex.calls.append(dict(caller=owner,name='<indirect>',recv='dart_dynamic',recv_name='',
                    line=node.start_point[0]+1,column_bytes=node.start_point[1],nargs=None,splat=0,dynamic=1,
                    end=(node.end_point[0]+1,node.end_point[1])))
    expression_types = {'return_statement','expression_statement','argument','named_argument',
                        'function_body','function_expression_body','initialized_variable_definition',
                        'initialized_identifier','static_final_declaration','field_initializer','pair','record_field','record_literal','list_literal','set_or_map_literal',
                        'parenthesized_expression','conditional_expression'}
    for node in nodes(root, prune=True):
        if node.type in ('new_expression','const_object_expression'): continue
        if node.type not in expression_types and not node.type.endswith('_expression'): continue
        items = children(node)
        if node.type in ('initialized_identifier','static_final_declaration','initialized_variable_definition','field_initializer'):
            name = next((i for i,n in enumerate(items) if n.type == 'identifier'), len(items))
            items = items[name+1:]
        if node.type == 'named_argument': items = items[1:]
        for i, child in enumerate(items):
            if child.type != 'identifier' or (child.start_byte,child.end_byte) in heads or child.start_byte in ex.shorthands: continue
            receiver, name = '', txt(child)
            if i+1 < len(items) and items[i+1].type == 'selector':
                if (items[i+1].start_byte,items[i+1].end_byte) in heads: continue
                name = selector_name(items[i+1])
                if not name: continue
                receiver = txt(child)
            ex.references.append(dict(owner=owner, name=name, receiver=receiver, kind='dart.function_value',
                                      line=child.start_point[0]+1))


RIVERPOD_REF = {'watch','read','listen','listenSelf','invalidate','invalidateSelf','refresh','onDispose','onCancel','onResume',
                'onAddListener','onRemoveListener','keepAlive','exists','notifyListeners','state','container','mounted'}
SHORTHAND_BEFORE = (b'(', b',', b'[', b'{', b':', b'=', b'?', b'&', b'|', b'>', b'<')  # not '!': x!.y asserts non-null
SHORTHAND_WORDS = (b'return', b'case', b'when', b'await', b'yield', b'in', b'const', b'new', b'is', b'as', b'else', b'throw')


def shorthands(src, nullable=None):
    """Byte offsets of dot shorthands (`.circular(8)`, `.center`, Dart 3.10): a `.` that starts an expression
    outside strings and comments. The pinned grammar does not know them; `prepare` hides them from it."""
    out = []
    i, n = 0, len(src)
    stack = []          # open string interpolations: the brace depth to close each one
    depth = 0
    while i < n:
        c = src[i:i+1]
        if c == b'/' and src[i+1:i+2] == b'/':
            j = src.find(b'\n', i); i = n if j < 0 else j; continue
        if c == b'/' and src[i+1:i+2] == b'*':
            level, i = 1, i+2
            while i < n and level:
                if src[i:i+2] == b'/*': level, i = level+1, i+2
                elif src[i:i+2] == b'*/': level, i = level-1, i+2
                else: i += 1
            continue
        if c in (b'"', b"'"):
            raw = i > 0 and src[i-1:i] in (b'r', b'R') and not (i > 1 and (src[i-2:i-1].isalnum() or src[i-2:i-1] == b'_'))
            quote = src[i:i+3] if src[i:i+3] in (b'"""', b"'''") else c
            i += len(quote)
            while i < n and src[i:i+len(quote)] != quote:
                if not raw and src[i:i+1] == b'\\': i += 2; continue
                if not raw and src[i:i+2] == b'${':
                    # Code inside an interpolation: scan it recursively up to its closing brace.
                    level, j = 1, i+2
                    inner_start = j
                    while j < n and level:
                        ch = src[j:j+1]
                        if ch == b'{': level += 1
                        elif ch == b'}': level -= 1
                        elif ch in (b'"', b"'"):
                            k = src.find(ch, j+1); j = n if k < 0 else k
                        j += 1
                    inner = [] if nullable is not None else None
                    out.extend(inner_start + o for o in shorthands(src[inner_start:j-1], inner))
                    if inner: nullable.extend(inner_start + o for o in inner)
                    i = j; continue
                if len(quote) == 1 and src[i:i+1] == b'\n': break
                i += 1
            i += len(quote); continue
        if c == b'?' and src[i+1:i+2] not in (b'.', b'?', b'[') and nullable is not None:
            k = i-1
            while k >= 0 and src[k:k+1] in (b' ', b'\t', b'\n', b'\r'): k -= 1
            if src[k:k+1] in (b'[', b',', b'{', b':') and (src[i+1:i+2].isalnum() or src[i+1:i+2] in (b'_', b'$', b'(')):
                nullable.append(i)   # [a, ?b], {'k': ?v}: a null-aware element or map value (Dart 3.8)
        if c == b'.' and src[i+1:i+2] != b'.' and (i == 0 or src[i-1:i] != b'.'):
            following = src[i+1:i+2]
            if following.isalpha() or following == b'_':
                k = i-1
                while k >= 0 and src[k:k+1] in (b' ', b'\t', b'\n', b'\r'): k -= 1
                before = src[k:k+1]
                word_end = k+1
                while k >= 0 and (src[k:k+1].isalnum() or src[k:k+1] == b'_'): k -= 1
                word = src[k+1:word_end]
                null_aware = before == b'?' and word_end == i   # a?.b
                if (before in SHORTHAND_BEFORE and not null_aware) or word in SHORTHAND_WORDS or word_end == 0:
                    if not (before in (b'>', b'<') and src[word_end-2:word_end] not in (b'=>', b'>=', b'<=', b'==')) or src[word_end-2:word_end] == b'=>':
                        out.append(i)
        i += 1
    return out


def prepare(src):
    """The source the parser reads, with two forms the pinned grammar lacks hidden and every byte kept in place:
    a dot shorthand's `.` becomes `$`, an identifier character, so `.circular(8)` parses as a call; the `?` of a
    null-aware element (`[a, ?b]`) or map value (`{'k': ?v}`) becomes a space. Returns (source, shorthand offsets), or (None, ()) when
    there is nothing to change."""
    nullable = []
    found = shorthands(src, nullable)
    if not found and not nullable: return None, ()
    data = bytearray(src)
    for offset in found: data[offset] = ord('$')
    for offset in nullable: data[offset] = ord(' ')
    return bytes(data), frozenset(found)


def readable(root):
    """True when every parse error is one of the forms the grammar recovers exactly."""
    return all(benign(n) for n in errors(root))


def errors(root):
    pending = [root]
    while pending:
        node = pending.pop()
        if node.type == 'ERROR' or node.is_missing:
            yield node
        elif node.has_error:
            pending.extend(node.children)


def benign(node):
    """Forms the pinned grammar rejects while recovering the rest of the tree exactly: `library;`, an empty
    object pattern `case Ok():` and a null-aware list element `[?value]`. Dot shorthands (`.circular(8)`) are
    not among them: their recovery invents receivers, so those files stay excluded."""
    parent = node.parent
    if node.is_missing and node.type == 'identifier' and parent is not None and parent.type == 'dotted_identifier_list' \
            and parent.parent is not None and parent.parent.type == 'library_name' and parent.parent.parent is not None \
            and parent.parent.parent.type == 'program':
        return True  # `library;` (unnamed library, Dart 2.19)
    if node.is_missing and node.type == 'identifier' and parent is not None and parent.type == 'constant_pattern' \
            and parent.parent is not None and parent.parent.type == 'object_pattern':
        return True
    return node.type == 'ERROR' and txt(node) == '?' and parent is not None and parent.type in ('list_literal','set_or_map_literal')


CLASS_ROLES = {'class_definition':'class','mixin_declaration':'mixin','extension_declaration':'extension','enum_declaration':'enum'}


def heritage(node):
    """Declared supertypes by name: extends (with its type arguments), with, implements, on; and abstract."""
    out = dict(extends='', extends_args=[], mixins=[], implements=[], on=[],
               abstract=any(child.type in ('abstract','interface','sealed') or txt(child) in ('abstract','interface','sealed') for child in node.children))
    for child in node.named_children:
        if child.type == 'superclass':
            first = next((n for n in child.named_children if n.type == 'type_identifier'), None)
            out['extends'] = txt(first)
            arguments = next((n for n in child.named_children if n.type == 'type_arguments'), None)
            out['extends_args'] = [txt(n) for n in (arguments.named_children if arguments is not None else []) if n.type == 'type_identifier']
            for mixins in (n for n in child.named_children if n.type == 'mixins'):
                out['mixins'] += [txt(n) for n in mixins.named_children if n.type == 'type_identifier']
        elif child.type == 'mixins':
            out['mixins'] += [txt(n) for n in child.named_children if n.type == 'type_identifier']
        elif child.type == 'interfaces':
            out['implements'] = [txt(n) for n in child.named_children if n.type == 'type_identifier']
        elif child.type == 'type_identifier' and node.type in ('mixin_declaration','extension_declaration'):
            out['on'].append(txt(child))
    return out


def extract(ex, root):
    module = ex.add_sym('<module>', 'module', None, root, sig='')
    def observe(owner, kind, node, value):
        ex.observations.append(dict(owner=owner,kind='dart.'+kind,callee='',line=node.start_point[0]+1,
                                    value=json.dumps(value,sort_keys=True),value_kind='json'))
    directives, exported, exports, parts, part_of = [], False, [], [], None
    def plain_uri(node):
        uri = next((txt(n) for n in nodes(node) if n.type == 'uri'), '')
        plain = re.fullmatch(r"(['\"])([^'\"\\$%?#\s]+)\1",uri)
        return plain[2] if plain else None
    for node in root.named_children:
        if node.type == 'part_directive': parts.append(plain_uri(node))
        elif node.type == 'part_of_directive': part_of = plain_uri(node) or ''
    for node in nodes(root):
        if node.type == 'library_export':
            exported = True
            exports.append(dict(path=plain_uri(node),filters=[(txt(n).split()[0],names(n)) for n in node.named_children if n.type == 'combinator'],
                                opaque=any(n.type=='configuration_uri' for n in nodes(node))))
        if node.type != 'import_specification': continue
        uri = next((txt(n) for n in nodes(node) if n.type == 'uri'), '')
        plain = re.fullmatch(r"(['\"])([^'\"\\$%?#\s]+)\1",uri)
        path = plain[2] if plain else None
        prefix = names(node)
        filters = [(txt(n).split()[0],names(n)) for n in node.named_children if n.type == 'combinator']
        directives.append(dict(path=path,prefix=prefix[0] if prefix else '',filters=filters,
                               opaque=any(n.type=='configuration_uri' for n in nodes(node)) or any(txt(n)=='deferred' for n in node.children)))
        ex.imports.append((path or uri,prefix[0] if prefix else '',node.start_point[0]+1))
    excluded=root.has_error and not all(benign(n) for n in errors(root))
    # An unreadable file still declares its types: a call on one of them is not a call outside the project.
    declares=sorted({m.decode() for m in re.findall(rb'\b(?:class|mixin|enum|typedef|extension\s+type)\s+([A-Za-z_$][\w$]*)',ex.src)}) if excluded else []
    observe(module,'file',root,dict(imports=directives,exports=exported,export_list=exports,parts=parts,part_of=part_of,
            excluded=excluded,declares=declares))

    def local_functions(body, parent):
        """Functions declared inside a body: symbols under the enclosing function, each with its own calls."""
        for node in nodes(body, prune=True):
            if node.type != 'local_function_declaration' or node is body: continue
            lambda_ = next((n for n in node.named_children if n.type == 'lambda_expression'), None)
            signature = lambda_.child_by_field_name('parameters') if lambda_ is not None else None
            inner = lambda_.child_by_field_name('body') if lambda_ is not None else None
            if signature is None or inner is None or signature.type != 'function_signature' or signature.child_by_field_name('name') is None: continue
            name_node = signature.child_by_field_name('name')
            low, high = parameters(signature)
            sid = ex.add_sym(txt(name_node),'function',parent,node,pmin=low,pmax=high,exported=0)
            lead = [n for n in signature.named_children if n.start_byte < name_node.start_byte]
            holder = node.parent
            while holder is not None and holder.type not in SCOPES: holder = holder.parent
            span = [holder.start_point[0]+1, holder.end_point[0]+1] if holder is not None else [0, 0]
            observe(sid,'symbol',node,dict(role='function',name=txt(name_node),static=False,local=True,params=parameter_facts(signature),span=span,
                    type=declared_type(lead),**({'awaits':awaited(lead)} if awaited(lead) else {})))
            info = scope(signature,inner);info['class_context'] = False
            observe(sid,'scope',node,info)
            local_functions(inner,sid)
            collect(ex,inner,sid)

    def declarations(container, parent, class_context=False):
        items = children(container)
        for i, node in enumerate(items):
            if node.type in ('class_definition','mixin_declaration','extension_declaration','enum_declaration'):
                name = txt(node.child_by_field_name('name')) or (names(node) or ['<anonymous@'+str(node.start_point[0]+1)+'>'])[0]
                sid = ex.add_sym(name,'class',parent,node,exported=int(not name.startswith('_')))
                observe(sid,'symbol',node,dict(role=CLASS_ROLES[node.type],name=name,static=False,**heritage(node)))
                body = node.child_by_field_name('body') or next((n for n in node.named_children if n.type in ('class_body','extension_body','enum_body')),None)
                if body is not None: declarations(body,sid,True)
                continue
            signature = node if node.type in ('function_signature','getter_signature','setter_signature') else next((n for n in node.named_children if n.type.endswith('_signature')),None) if node.type in ('method_signature','declaration') else None
            body = items[i+1] if i+1<len(items) and items[i+1].type=='function_body' else None
            if signature is not None:
                name = txt(signature.child_by_field_name('name')) or (names(signature) or ['<unnamed>'])[-1]
                if signature.type in ('constructor_signature','factory_constructor_signature','constant_constructor_signature'):
                    name = names(signature)[-1]
                sid = ex.add_sym(name,'method' if class_context else 'function',parent,node,
                        pmin=parameters(signature)[0],pmax=parameters(signature)[1],exported=int(not name.startswith('_')))
                if body is not None:
                    ex.syms[sid].update(end_line=body.end_point[0]+1,end_byte=body.end_byte)
                callable_ = signature.type=='function_signature' and body is not None
                static = any(child.type=='static' or txt(child)=='static' for child in node.children)
                external = any(txt(child)=='external' for child in list(node.children)+list(signature.children))
                abstract = class_context and body is None and not external and signature.type in ('function_signature','getter_signature')
                if signature.type in ('constructor_signature','factory_constructor_signature','constant_constructor_signature','redirecting_factory_constructor_signature'):
                    role = 'constructor' if class_context else 'other'
                elif signature.type == 'getter_signature' and class_context and (body is not None or abstract):
                    role = 'getter'
                elif signature.type == 'function_signature' and (callable_ or abstract):
                    role = 'method' if class_context else 'function'
                else:
                    role = 'other'
                fact = dict(role=role,name=name,static=static and (callable_ or role=='getter'))
                if abstract: fact['abstract'] = True
                if role in ('method','function','constructor'): fact['params'] = parameter_facts(signature)
                if role in ('method','function') and signature.child_by_field_name('name') is not None:
                    lead = [n for n in signature.named_children if n.start_byte < signature.child_by_field_name('name').start_byte]
                    fact['type'] = declared_type(lead)
                    if awaited(lead): fact['awaits'] = awaited(lead)
                if role == 'getter': fact['type'] = declared_type([n for n in signature.named_children if n.start_byte < signature.child_by_field_name('name').start_byte]) if signature.child_by_field_name('name') is not None else ''
                observe(sid,'symbol',node,fact)
                initializers=next((n for n in node.named_children if n.type=='initializers'),None)
                info=scope(signature,initializers,body);info['class_context']=class_context
                observe(sid,'scope',node,info)
                collect(ex,initializers,sid)
                if body is not None:
                    local_functions(body,sid)
                    collect(ex,body,sid)
            elif node.type in ('initialized_identifier_list','static_final_declaration_list','type_alias','declaration'):
                if node.type=='type_alias':
                    bindings=[next((txt(n) for n in node.named_children if n.type=='type_identifier'),'')]
                    typing,riverpod={},{}
                else:
                    holders=[n for n in nodes(node) if n.type in ('initialized_identifier','static_final_declaration') and names(n)]
                    bindings=[names(n)[0] for n in holders]
                    # The declared type sits before the identifier list: inside the declaration, or as earlier program siblings.
                    if node.type=='declaration':
                        lead=[n for n in node.named_children if n.type not in ('initialized_identifier_list','static_final_declaration_list')]
                    else:
                        lead,j=[],i-1
                        while j>=0 and items[j].type in ('type_identifier','type_arguments','nullable_type','final_builtin','const_builtin','inferred_type'):
                            lead.insert(0,items[j]);j-=1
                    declared=declared_type(lead)
                    typing={}
                    riverpod={}
                    for holder in holders:
                        values=[n for n in holder.named_children][1:]
                        typing[names(holder)[0]]=('list:'+element_type(lead) if element_type(lead) else declared) or created_type(values)
                        riverpod[names(holder)[0]]=provider_fact(values)
                for name in bindings:
                    sid=ex.add_sym(name,'variable',parent,node,exported=int(not name.startswith('_')))
                    fact=dict(role='other',name=name,static=False)
                    if typing.get(name): fact['type']=typing[name]
                    if node.type!='type_alias': fact.update(riverpod.get(name,{}))
                    if node.type=='type_alias':
                        target=[n for n in node.named_children if n.type!='type_identifier' or txt(n)!=name]
                        fact['role']='typedef'
                        if target and target[0].type=='type_identifier':fact['type']=txt(target[0])
                        elif target and target[0].type=='record_type':
                            fact['record']={names(n.named_children[0])[-1] if n.named_children and names(n.named_children[0]) else '':
                                            declared_type(n.named_children[0].named_children) if n.named_children else ''
                                            for n in target[0].named_children if n.type=='record_type_named_field'}
                    observe(sid,'symbol',node,fact)
                observe(parent,'scope',node,dict(scope(node),class_context=class_context))
                collect(ex,node,parent)
    declarations(root,module)
    return ex


def config_inputs(contents):
    return {path:raw for path,raw in contents.items()
            if path=='.dart_tool/package_config.json' or path.endswith('/.dart_tool/package_config.json')}


def store_config(db,contents,root):
    inputs=config_inputs(contents)
    mapping=package_config(inputs['.dart_tool/package_config.json'],root) if list(inputs)==['.dart_tool/package_config.json'] else None
    mode='files' if not inputs else 'packages' if mapping is not None else 'opaque'
    value=json.dumps(dict(mode=mode,packages=mapping or {},root=Path(root).resolve().as_posix() if inputs else None),sort_keys=True)
    previous=db.execute("SELECT v FROM meta WHERE k='dart_config'").fetchone()
    db.execute("INSERT OR REPLACE INTO meta VALUES('dart_config',?)",(value,))
    return previous is None or previous[0]!=value


def fresh_package_config(db,root,contents):
    if not db.execute("SELECT 1 FROM files WHERE lang='dart' LIMIT 1").fetchone():return True
    inputs=config_inputs(contents)
    row=db.execute("SELECT v FROM meta WHERE k='config_hashes'").fetchone()
    expected=config_inputs(json.loads(row[0]) if row else {})
    if {path:hashlib.sha256(raw).hexdigest() for path,raw in inputs.items()}!=expected:return False
    row=db.execute("SELECT v FROM meta WHERE k='dart_config'").fetchone()
    if row is None:return not inputs
    previous=json.loads(row[0])
    return previous['root'] is None or previous['root']==Path(root).resolve().as_posix()


class DartLibraries:
    def __init__(self,db):
        row=db.execute("SELECT v FROM meta WHERE k='dart_config'").fetchone()
        self.config=json.loads(row[0]) if row else dict(mode='files',packages={})
        self.paths=dict(db.execute("SELECT id,path FROM files WHERE lang='dart'"))
        self.by_path={path:fid for fid,path in self.paths.items()}
        row=db.execute("SELECT v FROM meta WHERE k='large_files'").fetchone()
        self.large=set(json.loads(row[0])) if row and row[0] else set()   # too large to read: exist, contents unknown
        self.files,self.scopes,self.facts={},{},{}
        for fid,owner,kind,value in db.execute("SELECT file_id,owner_id,kind,value FROM observations WHERE kind IN ('dart.file','dart.scope','dart.symbol')"):
            fact=json.loads(value)
            if kind=='dart.file': self.files[fid]=fact
            elif kind=='dart.symbol': self.facts[owner]=fact
            else:
                previous=self.scopes.setdefault(owner,dict(blocked=[],opaque=False,class_context=False,types={},fields=[]))
                previous['blocked']=sorted(set(previous['blocked'])|set(fact['blocked']))
                previous['opaque']|=fact['opaque'];previous['class_context']|=fact['class_context']
                for name,value in fact.get('types',{}).items():
                    previous['types'][name]=value if previous['types'].get(name,value)==value else '?'
                previous['fields']=sorted(set(previous['fields'])|set(fact.get('fields',[])))
                for name,entries in fact.get('scoped',{}).items():previous.setdefault('scoped',{}).setdefault(name,[]).extend(entries)
                previous['promoted']=sorted(set(previous.get('promoted',[]))|set(fact.get('promoted',[])))
        self.symbols={sid:(fid,parent,kind) for sid,fid,parent,kind in db.execute("SELECT s.id,s.file_id,s.parent_id,s.kind FROM symbols s JOIN files f ON f.id=s.file_id WHERE f.lang='dart'")}
        self.definitions=defaultdict(list)
        for sid,fact in self.facts.items():
            fid,parent,kind=self.symbols[sid]
            self.definitions[parent,fact['name']].append(sid)
        self.modules={fid:sid for sid,(fid,_,kind) in self.symbols.items() if kind=='module'}
        self.memo,self._subtypes={},None

    def library(self,fid):
        """The library a file belongs to: itself, or the library that names it as a part. None when unknown or broken."""
        if 'libraries' not in self.memo:
            owners=defaultdict(set)
            for lib,fact in self.files.items():
                for path in fact.get('parts',[]):
                    target=self.uri_target(lib,path) if path else None
                    if isinstance(target,int):owners[target].add(lib)
            self.memo['libraries']=owners
        if self.files[fid].get('part_of') is None:return fid
        owners=self.memo['libraries'].get(fid,set())
        return next(iter(owners)) if len(owners)==1 else None

    def members(self,lib):
        """The library file and its parts, or None when a part is missing, broken or claimed by another library."""
        key=('members',lib)
        if key not in self.memo:
            out=[lib]
            for path in self.files[lib].get('parts',[]):
                target=self.uri_target(lib,path) if path else None
                if not isinstance(target,int) or self.library(target)!=lib:out=None;break
                out.append(target)
            if out is not None and any(self.files[f]['excluded'] for f in out):out=None
            self.memo[key]=out
        return self.memo[key]

    def namespace(self,fid,name):
        """Top-level declarations of the file's library (all its parts) with this name; None when unknown."""
        if self.files[fid]['excluded']:return None
        lib=self.library(fid)
        group=self.members(lib) if lib is not None else None
        if group is None:return None
        return [sid for member in group for sid in self.definitions[self.modules[member],name]]

    def exported(self,fid,name,seen=None):
        """What importing this library binds to the name: its own declarations, or those it re-exports."""
        if seen is None:
            key=('exported',fid,name)
            if key not in self.memo:self.memo[key]=self.exported(fid,name,set())
            return self.memo[key]
        own=self.namespace(fid,name)
        if own is None or own:return own
        lib=self.library(fid)
        if lib in seen:return []
        seen.add(lib)
        # Two exports binding one name are a compile error: a name found in a readable export is the answer even
        # when another exported library cannot be read. Nothing found and something unreadable: unknown.
        found,unknown=[],False
        for entry in self.files[lib].get('export_list',[]):
            if any((mode=='show' and name not in allowed) or (mode=='hide' and name in allowed) for mode,allowed in entry['filters']):continue
            target=None if entry['opaque'] or entry['path'] is None else self.uri_target(lib,entry['path'])
            if target=='external':continue
            more=self.exported(target,name,seen) if isinstance(target,int) else None
            if more is None:unknown=True
            else:found+=more
        if found:return sorted(set(found))
        return None if unknown else []

    def uri_target(self,fid,path):
        """File id a directive URI names; 'external' for SDK and outside packages; None when unknown."""
        key=('uri',fid,path)
        if key not in self.memo:self.memo[key]=self._uri_target(fid,path)
        return self.memo[key]

    def _uri_target(self,fid,path):
        if path is None or path.startswith('/') or '\\' in path:return None
        if path.startswith('package:'):
            package=path.removeprefix('package:').partition('/')[0]
            # A library outside the project cannot also bind a used name: in compiling code two imports
            # that bind one used name are an error, so an outside import never hides a project one.
            if package in self.config['packages'] and self.config['packages'][package] is None:return 'external'
            target=self.package_target(path)
        else:
            if path.startswith('dart:'):return 'external'
            if ':' in path:return None
            target=posixpath.normpath(posixpath.join(posixpath.dirname(self.paths[fid]),path))
            # The caller can be a file URI or a package URI. Both must bind
            # this relative import to the same source, not merely the same spelling.
            for package,directory in self.config['packages'].items():
                if directory is None or not within(self.paths[fid],directory):continue
                payload=self.paths[fid] if directory=='.' else self.paths[fid][len(directory)+1:]
                virtual=posixpath.normpath(posixpath.join('/'+posixpath.dirname(payload),path)).lstrip('/')
                if posixpath.normpath(posixpath.join(directory,virtual))!=target:return None
        if target is None or target.startswith('../'):return None
        if target not in self.by_path and target in self.large:return 'unread'
        return self.by_path.get(target)

    def imported(self,fid,name,prefix):
        key=('imported',fid,name,prefix)
        if key not in self.memo:self.memo[key]=self._imported(fid,name,prefix)
        return self.memo[key]

    def _imported(self,fid,name,prefix):
        if self.config['mode']=='opaque':return []
        lib=self.library(fid)
        if lib is None:return []
        # As for exports: two imports binding a used name are a compile error, so a name found in one readable
        # import is its target even when another imported library cannot be read. A missing file still abstains.
        candidates,unknown=set(),False
        for entry in self.files[lib]['imports']:
            if entry['prefix']!=prefix:continue
            if any((mode=='show' and name not in allowed) or (mode=='hide' and name in allowed) for mode,allowed in entry['filters']):continue
            if entry['opaque']:unknown=True;continue
            target=self.uri_target(lib,entry['path'])
            if target=='external':continue
            if target=='unread':unknown=True;continue   # like an unreadable library: a name found elsewhere wins
            if target is None:return []
            found=self.exported(target,name)
            if found is None:unknown=True;continue
            # One declaration re-exported by two package imports (material.dart and cupertino.dart both export
            # widgets' Text) is one binding; through a package URI and a file URI it is two distinct libraries.
            kind='package' if entry['path'].startswith('package:') else 'file'
            candidates.update(((kind,self.symbols[sid][0]),sid) for sid in found)
        if unknown and not candidates:return []
        # A package URI and a file URI can denote distinct libraries at one path.
        return [sid for _,sid in sorted(candidates)] if not name.startswith('_') else []

    def package_target(self,path):
        package,separator,payload=path.removeprefix('package:').partition('/')
        if not separator or not payload or any(part in ('','.','..') for part in payload.split('/')):return None
        if any(c in payload for c in '\\%?#:$\x00'):return None
        directory=self.config['packages'].get(package)
        return posixpath.normpath(posixpath.join(directory,payload)) if directory is not None else None

    TYPES=('class','mixin','enum')

    def type_named(self,fid,name):
        """A project class, mixin or enum visible by this simple name in a file, or None."""
        key=('type',fid,name)
        if key not in self.memo:
            found=None
            if name and not self.files[fid]['excluded']:
                local=self.namespace(fid,name)
                if local is not None:
                    candidates=local or self.imported(fid,name,'')
                    if len(candidates)==1 and self.facts[candidates[0]]['role'] in self.TYPES:found=candidates[0]
                    elif len(candidates)==1 and self.facts[candidates[0]]['role']=='typedef':
                        fact=self.facts[candidates[0]]
                        self.memo[key]=None  # a typedef naming itself stops here
                        found=candidates[0] if 'record' in fact else self.type_named(self.symbols[candidates[0]][0],fact.get('type',''))
            self.memo[key]=found
        return self.memo[key]

    def supertypes(self,cls):
        """(direct project supertypes in lookup order: mixins last-first then superclass; complete?).
        complete is False when a supertype is outside the project: members can then be inherited unseen."""
        key=('super',cls)
        if key not in self.memo:
            fact,fid=self.facts[cls],self.symbols[cls][0]
            order,complete=[],True
            for name in list(reversed(fact.get('mixins',[])))+([fact['extends']] if fact.get('extends') else [])+fact.get('on',[]):
                found=self.type_named(fid,name)
                if found is None:complete=False
                order.append(found)  # None keeps its place: what it declares is unknown, and it comes first
            self.memo[key]=(order,complete)
        return self.memo[key]

    def lookup(self,cls,name,seen=None):
        """(member, known): the member a name denotes on a class, following mixins and the superclass.
        known is False when the name could come from a supertype outside the project."""
        seen=seen or set()
        if cls in seen or len(seen)>32:return None,False
        seen.add(cls)
        own=self.definitions[cls,name]
        if own:return (own[0] if len(own)==1 else None),len(own)==1
        return self.inherited(cls,name,seen)

    def inherited(self,cls,name,seen=None):
        """(member, known) from the supertypes of cls, in Dart's order: applied mixins last to first, then the
        superclass. What `super.name` reaches."""
        seen=seen if seen is not None else {cls}
        order,complete=self.supertypes(cls)
        applied={self.type_named(self.symbols[cls][0],m) for m in self.facts[cls].get('mixins',[])}-{None}
        for parent in order:
            if parent is None:return None,False
            if parent in applied:
                # A mixin applied to a class adds only its own members; its `on` types are what the class's
                # superclass already provides, so they are not looked up through the mixin.
                own=self.definitions[parent,name]
                if own:return (own[0] if len(own)==1 else None),len(own)==1
                continue
            found,known=self.lookup(parent,name,seen)
            if found is not None or not known:return found,known
        return None,complete

    def subtypes(self,cls):
        """Every project type that extends, mixes in or implements cls, directly or not."""
        if self._subtypes is None:
            self._subtypes=defaultdict(set)
            for sid,fact in self.facts.items():
                if fact['role'] not in self.TYPES:continue
                fid=self.symbols[sid][0]
                for name in fact.get('mixins',[])+([fact['extends']] if fact.get('extends') else [])+fact.get('implements',[]):
                    found=self.type_named(fid,name)
                    if found is not None:self._subtypes[found].add(sid)
        out,pending=set(),[cls]
        while pending:
            for child in self._subtypes.get(pending.pop(),()):
                if child not in out:out.add(child);pending.append(child)
        return out

    def enclosing(self,owner):
        while owner is not None:
            if self.facts.get(owner,{}).get('role') in self.TYPES+('extension',):return owner
            owner=self.symbols[owner][1] if owner in self.symbols else None
        return None

    def closure_parameter(self,fid,owner,slot):
        """A closure parameter takes the type the called function declares for that callback's parameter."""
        if owner is None:return None
        name,receiver,place,index=slot.split('~')
        certain=[sid for sid,conf in self.call_targets(fid,owner,name,receiver) if conf=='high']
        if len(certain)!=1:return None
        params=self.facts[certain[0]].get('params',[])
        if place.startswith('n:'):found=[p for p in params if p['named'] and p['name']==place[2:]]
        else:found=[p for p in params if not p['named']][int(place[2:]):int(place[2:])+1]
        if len(found)!=1 or 'fn' not in found[0] or int(index)>=len(found[0]['fn']):return None
        return self.value_type(self.symbols[certain[0]][0],found[0]['fn'][int(index)])

    def element(self,fid,owner,source):
        """The element class of a `List<T>`, `Iterable<T>` or `Set<T>` a for-in loop walks."""
        if owner is None or '.' in source:return None
        spec=self.scopes.get(owner,{}).get('types',{}).get(source)
        home=fid
        if spec is None:
            cls=self.enclosing(owner)
            member,_=self.lookup(cls,source) if cls is not None else (None,False)
            if member is None:
                local=self.namespace(fid,source)
                local=local if local else self.imported(fid,source,'') if local is not None else []
                member=local[0] if len(local)==1 else None
            if member is None:return None
            spec,home=self.facts[member].get('type',''),self.symbols[member][0]
        return self.value_type(home,spec[5:]) if spec and spec.startswith('list:') else None

    def provided(self,fid,spec):
        """The class read(provider) or read(provider.notifier) returns, from the provider's declaration."""
        name,_,notifier=spec.partition('!')
        found=self.namespace(fid,name)
        if found is None:return None
        found=found or self.imported(fid,name,'')
        if len(found)!=1:return None
        fact=self.facts[found[0]]
        value=fact.get('notifier' if notifier else 'provides')
        return self.value_type(self.symbols[found[0]][0],value) if value else None

    def value_type(self,fid,spec,owner=None,line=None):
        """The class a declared type, a constructed value or an initializer expression names; None when unknown.
        owner is the symbol the initializer belongs to: a function, a class or the module."""
        if not spec or spec=='?' or spec.startswith('list:'):return None
        if '|' in spec:
            found={self.value_type(fid,part,owner,line) for part in spec.split('|')}
            return found.pop() if len(found)==1 else None
        if spec.startswith('read:'):return self.provided(fid,spec[5:])
        if spec.startswith('param:'):return self.closure_parameter(fid,owner,spec[6:])
        if spec.startswith('each:'):return self.element(fid,owner,spec[5:])
        if spec.startswith(('expr:','await:')):
            key=('value',fid,spec,owner,line)
            if key in self.memo:return self.memo[key]
            self.memo[key]=None
            kind,found=self.chain_type(fid,owner,spec.partition(':')[2].split('.'),spec.startswith('await:'),line) if owner is not None else (None,None)
            self.memo[key]=found if kind=='instance' else None
            return self.memo[key]
        if spec.startswith('new:'):
            key=('value',fid,spec)
            if key in self.memo:return self.memo[key]
            self.memo[key]=None
            head,_,ctor=spec[4:].partition('.')
            cls=self.type_named(fid,head)
            found=None
            if cls is not None and self.facts[cls]['role']=='class':
                if not ctor:found=cls
                else:
                    member=self.definitions[cls,ctor]
                    if len(member)==1:
                        fact=self.facts[member[0]]
                        if fact['role']=='constructor':found=cls
                        elif fact['role']=='method' and fact['static']:found=self.value_type(self.symbols[member[0]][0],fact.get('type',''))
            elif cls is None and not ctor:
                function=self.top_level(fid,head)
                if len(function)==1 and self.facts[function[0][0]]['role']=='function':
                    found=self.value_type(self.symbols[function[0][0]][0],self.facts[function[0][0]].get('type',''))
            self.memo[key]=found
            return found
        return self.type_named(fid,spec)

    def member_type(self,cls,name):
        """Type of a field or getter reached from an instance of cls, or of a named field of a record typedef."""
        record=self.facts[cls].get('record')
        if record is not None:
            return self.value_type(self.symbols[cls][0],record.get(name,'')) if self.facts[cls]['role']=='typedef' else None
        member,_=self.lookup(cls,name)
        if member is None:return None
        fact=self.facts[member]
        if fact['role'] not in ('other','getter'):return None
        return self.value_type(self.symbols[member][0],fact.get('type',''),self.symbols[member][1])

    def dispatch(self,cls,name,static):
        """Targets of a member call on a class: the member found by lookup, and overrides in project subtypes. With
        overrides every target is medium, because the object at run time can be any of them; without, the member is high."""
        member,known=self.lookup(cls,name)
        if member is None:
            if known and not static:return self.extension(cls,name)
            return []
        fact=self.facts[member]
        if static:
            if fact['role']=='constructor' or (fact['role']=='method' and fact['static']):return [(member,'high')]
            return []
        if fact['role'] not in ('method','getter') or fact['static']:return []
        overriding=[]
        for sub in sorted(self.subtypes(cls)):
            override=self.definitions[sub,name]
            if len(override)==1 and override[0]!=member and self.facts[override[0]]['role']=='method' and not self.facts[override[0]].get('abstract'):
                overriding.append((override[0],'medium'))
        # With overrides in the project the object decides at run time: the declared member is medium too.
        out=[(member,'medium' if overriding else 'high')] if fact['role']=='method' else []
        return out+overriding

    def extension(self,cls,name):
        """An extension method: one extension in scope declares the name on this class or a supertype."""
        key=('extension',cls,name)
        if key not in self.memo:
            found=set()
            for sid,fact in self.facts.items():
                if fact['role']!='extension' or len(self.definitions[sid,name])!=1:continue
                fid=self.symbols[sid][0]
                for on in fact.get('on',[]):
                    target=self.type_named(fid,on)
                    if target==cls or (target is not None and cls in self.subtypes(target)):found.add(self.definitions[sid,name][0])
            member=next(iter(found)) if len(found)==1 else None
            self.memo[key]=[(member,'high')] if member is not None and self.facts[member]['role']=='method' and not self.facts[member]['static'] else []
        return self.memo[key]

    def receiver_type(self,fid,owner,cls,info,first,line=None):
        """(kind, class) for the first segment of a receiver: kind is 'instance', 'static', or None."""
        if first=='this':return ('instance',cls) if cls is not None else (None,None)
        if first.startswith('@read:'):return 'instance',self.provided(fid,first[6:])
        if first in info.get('types',{}):
            value=info['types'][first]
            inside=[entry for entry in info.get('scoped',{}).get(first,[]) if line is not None and entry[1]<=line<=entry[2]]
            if inside:value=max(inside,key=lambda entry:(entry[1],-entry[2]))[0]
            return ('instance',self.value_type(fid,value,owner,line)) if value!='?' else (None,None)
        if first in info.get('fields',[]) and cls is not None:
            return 'instance',self.member_type(cls,first)
        if first in info.get('blocked',[]):return None,None
        if cls is not None:
            member,known=self.lookup(cls,first)
            if member is not None:
                return ('instance',self.member_type(cls,first)) if self.facts[member]['role'] in ('other','getter') else (None,None)
            if not known:
                fact=self.facts[cls]
                # State<W>.widget is the W the State belongs to (Flutter): the one inherited field read by name.
                if first=='widget' and fact.get('extends') in ('State','ConsumerState') and len(fact.get('extends_args',[]))==1:
                    return 'instance',self.type_named(self.symbols[cls][0],fact['extends_args'][0])
                if not first[:1].isupper():return None,None
        local=self.namespace(fid,first)
        if local is None:return None,None
        if not local:
            if any(entry['prefix']==first for entry in self.files[fid]['imports']):return 'prefix',None
            local=self.imported(fid,first,'')
        if len(local)!=1:return None,None
        fact=self.facts[local[0]]
        if fact['role'] in self.TYPES:return 'static',local[0]
        if fact['role']=='other' and fact.get('type'):return 'instance',self.value_type(self.symbols[local[0]][0],fact['type'],self.symbols[local[0]][1])
        return None,None

    def call_targets(self,fid,owner,name,receiver='',line=None):
        """[(symbol, confidence)] for a call or reference; empty when the target is not certain enough."""
        if self.files[fid]['excluded']:return []
        info=self.scopes.get(owner,{})
        if info.get('opaque'):return []
        cls=self.enclosing(owner)
        if cls is not None and self.facts[cls]['role']=='extension':cls=None
        if not receiver:
            local=self.local_function(owner,name,line)
            if local is not None:return local
            if name in info.get('types',{}):return []
            if name in info.get('blocked',[]) and not self.local_name(owner,name):return []
            if cls is not None:
                member,known=self.lookup(cls,name)
                if member is not None:
                    role=self.facts[member]['role']
                    if role=='method' and not self.facts[member]['static']:return self.dispatch(cls,name,False)
                    return [(member,'high')] if role in ('method','constructor') else []
                if not known and not name[:1].isupper():
                    return [(sid,'medium') for sid,_ in self.top_level(fid,name)]
            return self.top_level(fid,name)
        if receiver=='.' or receiver.startswith('$'):return []   # a dot shorthand: the context type is not known
        head=receiver.split('.')[0]
        if head not in info.get('types',{}) and head not in info.get('blocked',[]) and self.symbols.get(owner,(0,0,''))[2]=='function':
            # A local function reads a variable of the function around it: log.record() inside recordUnhandled.
            outer=self.enclosing_local(owner,head)
            if outer is not None and self.facts.get(owner,{}).get('local'):
                return self.call_targets(fid,outer,name,receiver,line)
        parts=receiver.split('.')
        if parts[0]=='super':
            if cls is None or len(parts)!=1:return []
            member,_=self.inherited(cls,name)
            if member is None:return []
            fact=self.facts[member]
            return [(member,'high')] if fact['role']=='method' and not fact['static'] and not fact.get('abstract') else []
        if not parts[0].endswith('()'):
            kind,current=self.receiver_type(fid,owner,cls,info,parts[0],line)
            if kind=='prefix':
                if len(parts)==1:
                    found=self.imported(fid,name,parts[0])
                    return [(found[0],'high')] if len(found)==1 and self.facts[found[0]]['role']=='function' else []
                head=parts[1].removesuffix('()')
                found=self.imported(fid,head,parts[0])
                if len(found)!=1:return []
                if parts[1].endswith('()'):
                    kind,current='instance',self.result_type([(found[0],'high')] if self.facts[found[0]]['role'] in ('function','class') else [])
                elif self.facts[found[0]]['role'] in self.TYPES:kind,current='static',found[0]
                else:return []
                kind,current=self.walk(kind,current,parts[2:],fid,owner)
            else:
                kind,current=self.walk(kind,current,parts[1:],fid,owner)
        else:
            kind,current=self.chain_type(fid,owner,parts,line=line)
        if current is None or kind is None:return []
        targets=self.dispatch(current,name,kind=='static')
        if parts[0] in info.get('promoted',[]):
            # The receiver is type-tested in this function: the declared member is no longer the certain target.
            return [(sid,'medium') for sid,_ in targets]
        return targets

    def external(self,fid,owner,name,receiver,line=None):
        """True when a call without targets leaves the project: its receiver is declared or built with a type no
        project library declares (List, BuildContext, ProviderContainer), is a member inherited from an external
        supertype (ref in a ConsumerState), or the call itself is such an inherited member (integer() in a Table)."""
        if self.files[fid]['excluded']:return False
        if 'project_types' not in self.memo:
            self.memo['project_types']={fact['name'] for fact in self.facts.values() if fact.get('role') in self.TYPES}|{
                name for info in self.files.values() for name in info.get('declares',[])}
        names=self.memo['project_types']
        def outside(type_name):
            base=type_name.split('<')[0].rstrip('?').strip().split('.')[-1]
            return bool(base) and base[:1].isupper() and base not in names and base not in ('Object','dynamic')
        info=self.scopes.get(owner,{})
        cls=self.enclosing(owner)
        if cls is not None and self.facts[cls]['role']=='extension':cls=None
        if not receiver:
            if cls is None or self.local_function(owner,name,line) is not None or name in info.get('types',{}):return False
            return self.unknown_outside(cls,name) and not self.top_level(fid,name)
        parts=receiver.split('.')
        first=parts[0]
        declared_ref=info.get('types',{}).get('ref','?')
        if first=='ref' and len(parts)==1 and name in RIVERPOD_REF and (declared_ref=='?' or declared_ref.startswith('param:')) \
                and any('riverpod' in entry['path'] for entry in self.files[fid]['imports']):
            return True   # Riverpod's Ref in a provider body: ref.watch, ref.read, ref.listen
        if first=='super' and len(parts)==1:
            if cls is None:return False
            member,known=self.inherited(cls,name)
            return member is None and not known and self.outside_supertypes(cls)   # super.initState() of a Flutter State
        if len(parts)!=1:
            # A chain of getters from a value of a non-generic outside type stays outside (theme.textTheme.labelSmall):
            # such a type cannot name project types. Calls and generic types may come back (list.first, read<T>()).
            if first.startswith('@'):return False
            if outside(first.removesuffix('()')) and not self.namespace(fid,first.removesuffix('()')) and first not in info.get('types',{}) \
                    and not any(entry['prefix']==first for entry in self.files[fid]['imports']):
                return True   # Directory.fromUri(uri).create(): a chain from an outside type (generic calls do not encode)
            # scheduler.scheduleCalls.clear(), repo.load().map(): the chain ends on a member the project declares
            # with an outside type.
            if self.outside_text(self.declared_text(fid,owner,parts,line)):return True
            if any(part.endswith('()') for part in parts):return False
            declared=info.get('types',{}).get(first)
            if declared is None and cls is not None and first not in info.get('blocked',[]):
                member,_=self.lookup(cls,first)
                declared=self.facts[member].get('type','') if member is not None else None
            if declared and declared.startswith(('expr:','await:')):
                # final theme = Theme.of(context): a static call on an outside type, then getters.
                head=declared.partition(':')[2].split('.')[0]
                return head.endswith('()') is False and outside(head) and not self.namespace(fid,head) \
                    and not any(entry['prefix']==head for entry in self.files[fid]['imports'])
            return bool(declared) and not any(mark in declared for mark in (':','|','<','?')) and outside(declared)
        if first.endswith('()'):
            return outside(first[:-2]) and not self.namespace(fid,first[:-2])
        if first.startswith('@') or first=='super':return False
        if first in info.get('types',{}):
            value=info['types'][first]
            inside=[entry for entry in info.get('scoped',{}).get(first,[]) if line is not None and entry[1]<=line<=entry[2]]
            if inside:value=max(inside,key=lambda entry:(entry[1],-entry[2]))[0]
            if not value or value=='?' or '|' in value:return False
            if value.startswith('list:'):return True   # List, Iterable or Set: the SDK's own methods
            if value.startswith('new:'):return outside(value[4:].partition('.')[0])
            if value.startswith('param:'):
                # A closure parameter handed in by an external API: Provider((ref) {...}), test((tester) {...}).
                callee,receiver_text=value[6:].split('~')[:2]
                return not receiver_text and outside(callee) and not self.namespace(fid,callee)
            if value.startswith(('expr:','await:')):
                chain=value.partition(':')[2].split('.')
                if self.outside_text(self.declared_text(fid,owner,chain,line,value.startswith('await:'))):return True
                head=chain[0].removesuffix('()')
                if outside(head) and not self.namespace(fid,head) and not any(e['prefix']==head for e in self.files[fid]['imports']):return True
                if len(chain)==1 and chain[0].endswith('()'):
                    # A project function whose declared result is an external type: _container() -> ProviderContainer.
                    found=self.top_level(fid,head)
                    if len(found)==1 and self.facts[found[0][0]]['role']=='function':
                        declared=self.facts[found[0][0]].get('type','') or ''
                        return bool(declared) and ':' not in declared and outside(declared.removeprefix('Future<').rstrip('>') if value.startswith('await:') else declared)
                return False
            if ':' in value:return False
            if not outside(value):
                kind,current=self.receiver_type(fid,owner,cls,info,first,line)
                return len(parts)==1 and kind=='instance' and current is not None and self.unknown_outside(current,name)
            return True
        if first in info.get('blocked',[]):return False
        kind,current=self.receiver_type(fid,owner,cls,info,first,line)
        if len(parts)==1 and kind in ('instance','static') and current is not None:
            return self.unknown_outside(current,name)
        if cls is not None and first!='this':
            member,known=self.lookup(cls,first)
            if member is not None:
                declared=self.facts[member].get('type','') or ''
                return ':' not in declared and outside(declared) if declared else False
            if not known and not first[:1].isupper() and first!='widget' and self.outside_supertypes(cls):
                return not self.namespace(fid,first) and not any(e['prefix']==first for e in self.files[fid]['imports'])
        if outside(first) and not self.namespace(fid,first):
            return not any(entry['prefix']==first for entry in self.files[fid]['imports'])
        if not first[:1].isupper() and first!='this' and not self.namespace(fid,first) and not self.top_level(fid,first) \
                and not any(entry['prefix']==first for entry in self.files[fid]['imports']) and not self.enclosing_local(owner,first) \
                and (cls is None or self.outside_supertypes(cls)):
            # A name no local, member or project library declares comes from an outside import (sqlite3.open).
            return kind is None
        return False

    def outside_supertypes(self,cls,seen=None):
        """True when every supertype of cls the analysis cannot read is declared by no project library: an unknown
        member then comes from outside (Flutter's State). False when an unread supertype is a project type."""
        seen=seen if seen is not None else set()
        if cls in seen:return True
        seen.add(cls)
        key=('outside_super',cls)
        if key in self.memo:return self.memo[key]
        fact,fid=self.facts[cls],self.symbols[cls][0]
        names=self.memo['project_types']
        result=True
        for name in fact.get('mixins',[])+([fact['extends']] if fact.get('extends') else [])+fact.get('on',[]):
            found=self.type_named(fid,name)
            base=name.split('<')[0].strip().split('.')[-1]
            if found is None:
                if base in names:result=False;break
            elif not self.outside_supertypes(found,seen):result=False;break
        self.memo[key]=result
        return result

    def unknown_outside(self,cls,name):
        """The member name is not in the project part of cls's hierarchy, and the rest of it is outside."""
        member,known=self.lookup(cls,name)
        return member is None and not known and self.outside_supertypes(cls)

    SDK_TYPES = {'List','Iterable','Set','Map','Stream','Future','String','int','double','num','bool','Uint8List','DateTime',
                 'Duration','Uri','RegExp','Match','StringBuffer','Completer','StreamController','StreamSubscription',
                 'Directory','File','Random','Timer','Stopwatch','BigInt','Symbol','Type','Function','Record','Pattern'}

    def declared_text(self,fid,owner,parts,line=None,awaited=False):
        """The type a project declaration gives the last segment of a chain (`scheduler.scheduleCalls`, `repo.load()`):
        its declared text, or '' when a segment cannot be followed."""
        if not parts:return ''
        last=parts[-1];name=last.removesuffix('()')
        if len(parts)==1:
            if not last.endswith('()'):return ''
            found=self.local_function(owner,name,line) or [(sid,c) for sid,c in self.top_level(fid,name)]
            members=[sid for sid,_ in found] if found else []
        else:
            kind,current=self.chain_type(fid,owner,parts[:-1],False,line)
            if current is None:return ''
            member,_=self.lookup(current,name)
            members=[member] if member is not None else []
        if len(members)!=1:return ''
        fact=self.facts[members[0]]
        if fact.get('role') not in ('method','function','getter','other'):return ''
        if last.endswith('()')!=(fact['role'] in ('method','function')):return ''
        return (fact.get('awaits') if awaited and last.endswith('()') else fact.get('type')) or ''

    def outside_text(self,text):
        """A declared type text no project library declares: an SDK or package type (List<Offer>, Stream<int>)."""
        if not text or ':' in text and not text.startswith('list:'):return False
        if text.startswith('list:'):return True
        base=text.split('<')[0].rstrip('?').strip().split('.')[-1]
        names=self.memo['project_types']
        if base in self.SDK_TYPES:return True
        return len(base)>2 and base[:1].isupper() and not base.isupper() and base not in names and base not in ('Object','dynamic')

    def enclosing_local(self,owner,name):
        """The function enclosing owner (a local function's parents) that declares name, or None."""
        scope=self.symbols.get(owner,(None,None,None))[1] if owner in self.symbols else None
        while scope is not None and scope in self.symbols:
            info=self.scopes.get(scope,{})
            if name in info.get('types',{}) or name in info.get('blocked',[]):return scope
            scope=self.symbols[scope][1]
        return None

    def walk(self,kind,current,parts,fid,owner,awaited=False):
        """Follow fields, getters and calls from a receiver's class; (kind, class) or (None, None)."""
        for index,part in enumerate(parts):
            if current is None or kind is None:return None,None
            last=index==len(parts)-1
            if part.endswith('()'):
                kind,current='instance',self.result_type(self.dispatch(current,part[:-2],kind=='static'),awaited and last)
            elif kind=='static':
                member=self.definitions[current,part]
                if len(member)!=1 or self.facts[member[0]]['role'] not in ('other','getter'):return None,None
                current,kind=self.value_type(self.symbols[member[0]][0],self.facts[member[0]].get('type',''),self.symbols[member[0]][1]),'instance'
            else:
                current=self.member_type(current,part)
        return kind,current

    def chain_type(self,fid,owner,parts,awaited=False,line=None):
        """The class an encoded chain evaluates to: a.b, f(), a.b().c, @read:P.x."""
        if not parts or not parts[0]:return None,None
        first=parts[0]
        if first.endswith('()'):
            targets=self.call_targets(fid,owner,first[:-2],'',line)
            kind,current='instance',self.result_type(targets,awaited and len(parts)==1)
            return self.walk(kind,current,parts[1:],fid,owner,awaited)
        cls=self.enclosing(owner)
        if cls is not None and self.facts[cls]['role']=='extension':cls=None
        kind,current=self.receiver_type(fid,owner,cls,self.scopes.get(owner,{}),first,line)
        if kind=='prefix':return None,None
        return self.walk(kind,current,parts[1:],fid,owner,awaited)

    def result_type(self,targets,awaited=False):
        """The class a call returns, from its certain target: a constructor's class or a declared return type."""
        certain=[sid for sid,conf in targets if conf=='high']
        if len(certain)!=1:return None
        sid=certain[0];fact=self.facts[sid]
        if fact['role']=='class':return None if awaited else sid
        if fact['role']=='constructor':return None if awaited else self.symbols[sid][1]
        if fact['role'] in ('method','function'):
            return self.value_type(self.symbols[sid][0],fact.get('awaits' if awaited else 'type',''),self.symbols[sid][1])
        return None

    def local_function(self,owner,name,line=None):
        """A function declared in a block around the call, inside the caller or an enclosing function; None when
        there is none. A local function in another block does not hide the outer name."""
        while owner is not None and self.facts.get(owner,{}).get('role') in ('function','method','constructor','getter'):
            found=[sid for sid in self.definitions[owner,name] if self.facts[sid].get('local')]
            if found and line is None:return []
            found=[sid for sid in found if self.facts[sid]['span'][0]<=line<=self.facts[sid]['span'][1]]
            if found:return [(max(found,key=lambda sid:self.facts[sid]['span'][0]),'high')]
            if self.scopes.get(owner,{}).get('types',{}).get(name) not in (None,):return []  # a variable of that name hides outer ones
            owner=self.symbols[owner][1]
        return None

    def local_name(self,owner,name):
        """True when a local function is the only reason the name is blocked in this owner."""
        return any(self.facts[sid].get('local') for sid in self.definitions[owner,name])

    def top_level(self,fid,name):
        candidates=self.namespace(fid,name)
        if candidates is None:return []
        if not candidates:candidates=self.imported(fid,name,'')
        if len(candidates)!=1:return []
        fact=self.facts[candidates[0]]
        if fact['role']=='function':return [(candidates[0],'high')]
        if fact['role']=='class':
            ctor=self.definitions[candidates[0],name]
            return [(ctor[0] if len(ctor)==1 and self.facts[ctor[0]]['role']=='constructor' else candidates[0],'high')]
        return []

    def targets(self,fid,owner,name,receiver='',line=None):
        """Reference targets (tear-offs): functions and methods only, never a class or a constructor."""
        return [sid for sid,_ in self.call_targets(fid,owner,name,receiver,line) if self.facts[sid]['role'] in ('function','method')]
