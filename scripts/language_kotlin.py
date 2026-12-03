"""Kotlin declarations for search, maps and cross-language links; calls between Kotlin functions are not resolved."""
import json

EXTENSIONS = {'.kt': 'kotlin', '.kts': 'kotlin'}
DEFINITIONS = {'class_declaration': 'class', 'object_declaration': 'class', 'function_declaration': 'function'}
CALL_TYPES = ()
CONTAINERS = ('class_declaration', 'object_declaration', 'companion_object')


def extract(ex, root):
    """Classes, objects, companion objects and functions (methods inside a class) with full spans. No calls are
    recorded: Kotlin calls are not resolved, so none would be reported as a gap of the graph."""
    module = ex.add_sym('<module>', 'module', None, root, sig='')
    package = next((txt(n.named_children[0]) for n in root.named_children if n.type == 'package_header' and n.named_children), '')
    ex.observations.append(dict(owner=module, kind='kotlin.file', callee='', line=1,
                                value=json.dumps(dict(package=package, partial=root.has_error), sort_keys=True), value_kind='json'))
    pending = [(child, module, False) for child in reversed(root.named_children)]
    while pending:
        node, owner, in_class = pending.pop()
        kind = node.type
        if kind in CONTAINERS:
            name_node = next((n for n in node.named_children if n.type in ('type_identifier', 'simple_identifier')), None)
            name = txt(name_node) if name_node is not None else 'Companion'
            sid = ex.add_sym(name, 'class', owner, node)
            body = next((n for n in node.named_children if n.type in ('class_body', 'enum_class_body')), None)
            if body is not None:
                pending.extend((child, sid, True) for child in reversed(body.named_children))
            continue
        if kind == 'function_declaration':
            name_node = next((n for n in node.named_children if n.type == 'simple_identifier'), None)
            if name_node is None:
                continue
            parameters = next((n for n in node.named_children if n.type == 'function_value_parameters'), None)
            count = len([n for n in parameters.named_children if n.type == 'parameter']) if parameters is not None else 0
            sid = ex.add_sym(txt(name_node), 'method' if in_class else 'function', owner, node, pmin=count, pmax=count)
            body = next((n for n in node.named_children if n.type == 'function_body'), None)
            if body is not None:   # local functions and classes inside a body
                pending.extend((child, sid, False) for child in reversed(body.named_children))
            continue
        pending.extend((child, owner, in_class and kind not in ('function_body',)) for child in reversed(node.named_children))
    return ex
