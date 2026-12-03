"""Java source bindings resolved from declared types; no compiler, build scripts or classpath execution.

Extraction stores, per call, the receiver and the arguments as small expression specs; resolution
types them from declarations (locals, parameters, fields, return types, casts, constructors), walks
the project's class hierarchy and picks the overload with Java's three phases when the argument types
are known. A call the analysis cannot type stays unlinked; a call it can only narrow gets medium edges.
"""
from collections import defaultdict
import json
import posixpath
import re

EXTENSIONS = {'.java': 'java'}
DEFINITIONS = {'class_declaration':'class', 'interface_declaration':'interface',
              'enum_declaration':'enum', 'record_declaration':'class', 'method_declaration':'method'}
CALL_TYPES = ('method_invocation','object_creation_expression','explicit_constructor_invocation')
TYPES = {'class_declaration','interface_declaration','enum_declaration','record_declaration','annotation_type_declaration'}
COMMENTS = ('line_comment','block_comment')
ANNOTATIONS = ('marker_annotation','annotation')
PRIMITIVES = ('byte','short','char','int','long','float','double','boolean','void')
WIDENING = {'byte':('short','int','long','float','double'),'short':('int','long','float','double'),
            'char':('int','long','float','double'),'int':('long','float','double'),'long':('float','double'),
            'float':('double',),'double':(),'boolean':()}
BOXES = {'byte':'Byte','short':'Short','char':'Character','int':'Integer','long':'Long','float':'Float',
         'double':'Double','boolean':'Boolean'}
UNBOX = {v:k for k,v in BOXES.items()}
# Supertypes of common final JDK types: enough to decide applicability for literals and boxed values.
KNOWN_SUPERS = {'String':{'Object','CharSequence','Comparable','Serializable','Constable','ConstantDesc'},
                'Class':{'Object','Type','GenericDeclaration','AnnotatedElement','Serializable','TypeDescriptor','OfField','Constable'}}
for _box in BOXES.values():
    KNOWN_SUPERS[_box]={'Object','Serializable','Comparable','Constable'}|({'Number'} if _box not in ('Boolean','Character') else set())|({'ConstantDesc'} if _box not in ('Boolean','Character','Byte','Short') else set())
# Members of the implicit external supertypes, so a project overload set can be called complete.
_OBJECT_MEMBERS='equals hashCode toString getClass notify notifyAll wait clone finalize '
_THROWABLE=_OBJECT_MEMBERS+'getMessage getLocalizedMessage getCause initCause printStackTrace getStackTrace setStackTrace fillInStackTrace addSuppressed getSuppressed'
EXTERNAL_MEMBERS = {'Object':set('equals hashCode toString getClass notify notifyAll wait clone finalize'.split()),
                    'Cloneable':set(_OBJECT_MEMBERS.split()),'Serializable':set(_OBJECT_MEMBERS.split()),
                    'Comparable':set((_OBJECT_MEMBERS+'compareTo').split()),'Runnable':set((_OBJECT_MEMBERS+'run').split()),
                    'AutoCloseable':set((_OBJECT_MEMBERS+'close').split()),'Closeable':set((_OBJECT_MEMBERS+'close').split()),
                    'Iterable':set((_OBJECT_MEMBERS+'iterator forEach spliterator').split()),
                    'Throwable':set(_THROWABLE.split()),'Exception':set(_THROWABLE.split()),'RuntimeException':set(_THROWABLE.split()),
                    'Error':set(_THROWABLE.split()),'IOException':set(_THROWABLE.split()),
                    'IllegalArgumentException':set(_THROWABLE.split()),'IllegalStateException':set(_THROWABLE.split()),
                    'UnsupportedOperationException':set(_THROWABLE.split()),'UncheckedIOException':set(_THROWABLE.split()),
                    'Iterator':set((_OBJECT_MEMBERS+'hasNext next remove forEachRemaining').split()),
                    'Number':set((_OBJECT_MEMBERS+'intValue longValue floatValue doubleValue byteValue shortValue').split()),
                    'Enum':set('equals hashCode toString getClass notify notifyAll wait clone finalize name ordinal compareTo getDeclaringClass describeConstable valueOf'.split()),
                    'Record':set('equals hashCode toString getClass notify notifyAll wait clone finalize'.split())}
# External supertypes without accessible fields: a name not found in the project part is not one of theirs.
FIELDLESS = {'Object','Enum','Record','Runnable','Callable','Comparator','Iterator','Iterable','Supplier','Function',
             'Consumer','Predicate','BiFunction','BiConsumer','UnaryOperator','BinaryOperator','Comparable','Cloneable',
             'Serializable','AutoCloseable','Closeable','CharSequence','Exception','RuntimeException','Throwable','Error',
             'IllegalArgumentException','IllegalStateException','UnsupportedOperationException','IOException',
             'AbstractList','AbstractMap','AbstractSet','AbstractCollection','Number'}
_COLLECTION=(_OBJECT_MEMBERS+'add addAll remove removeAll retainAll removeIf contains containsAll size isEmpty clear iterator '
             'toArray stream parallelStream spliterator forEach')
_LIST=_COLLECTION+' get set indexOf lastIndexOf listIterator subList sort replaceAll getFirst getLast addFirst addLast removeFirst removeLast reversed of copyOf'
_MAP=(_OBJECT_MEMBERS+'size isEmpty containsKey containsValue get put remove putAll clear keySet values entrySet getOrDefault forEach '
      'replaceAll putIfAbsent replace computeIfAbsent computeIfPresent compute merge of ofEntries entry copyOf')
_STREAM=_OBJECT_MEMBERS+'read skip available close mark reset markSupported transferTo readAllBytes readNBytes skipNBytes nullInputStream'
_WRITER=_OBJECT_MEMBERS+'write append flush close nullWriter nullOutputStream'
for _name,_members in (('Collection',_COLLECTION),('AbstractCollection',_COLLECTION),('List',_LIST),('AbstractList',_LIST+' removeRange'),
                       ('ArrayList',_LIST+' ensureCapacity trimToSize removeRange'),('LinkedList',_LIST+' offer offerFirst offerLast peek peekFirst peekLast poll pollFirst pollLast pop push element descendingIterator removeFirstOccurrence removeLastOccurrence'),
                       ('Set',_COLLECTION+' of copyOf'),('AbstractSet',_COLLECTION),('HashSet',_COLLECTION+' newHashSet'),('LinkedHashSet',_COLLECTION+' newLinkedHashSet getFirst getLast addFirst addLast removeFirst removeLast reversed'),
                       ('Map',_MAP),('AbstractMap',_MAP),('HashMap',_MAP+' newHashMap'),('LinkedHashMap',_MAP+' removeEldestEntry newLinkedHashMap sequencedKeySet sequencedValues sequencedEntrySet putFirst putLast firstEntry lastEntry pollFirstEntry pollLastEntry reversed'),
                       ('InputStream',_STREAM),('FilterInputStream',_STREAM),('BufferedInputStream',_STREAM),('Reader',_STREAM+' ready read transferTo nullReader'),
                       ('Writer',_WRITER),('OutputStream',_WRITER),('FilterOutputStream',_WRITER)):
    EXTERNAL_MEMBERS[_name]=set(_members.split())
for _name,_members in (('CharSequence','length charAt subSequence toString chars codePoints isEmpty compare'),
                       ('Appendable','append'),('Entry','getKey getValue setValue comparingByKey comparingByValue copyOf'),('ListIterator','hasNext next hasPrevious previous nextIndex previousIndex remove set add forEachRemaining'),
                       ('Comparator','compare equals reversed thenComparing thenComparingInt thenComparingLong thenComparingDouble reverseOrder naturalOrder nullsFirst nullsLast comparing comparingInt comparingLong comparingDouble')):
    EXTERNAL_MEMBERS[_name]=set((_OBJECT_MEMBERS+_members).split())
# Parameter lists of external methods a project class commonly overrides: an override with the same list hides them.
EXTERNAL_SIGNATURES = {'equals':[['Object']],'hashCode':[[]],'toString':[[]],'getClass':[[]],'notify':[[]],'notifyAll':[[]],
                       'wait':[[],['long'],['long','int']],'clone':[[]],'finalize':[[]],'compareTo':[['*']],'run':[[]],'close':[[]],
                       'iterator':[[]],'hasNext':[[]],'next':[[]],'intValue':[[]],'longValue':[[]],'floatValue':[[]],'doubleValue':[[]],
                       'byteValue':[[]],'shortValue':[[]],'getMessage':[[]],'getLocalizedMessage':[[]],'getCause':[[]],
                       'length':[[]],'charAt':[['int']],'subSequence':[['int','int']],'isEmpty':[[]],'size':[[]],
                       'fillInStackTrace':[[]],'initCause':[['Throwable']],'compare':[['*','*']],'get':[['*']],'accept':[['*']],'apply':[['*']],'test':[['*']]}
# Return types of common JDK generic methods, as an index into the receiver's type arguments (or a wrapper).
LIST_LIKE = {'List','ArrayList','LinkedList','Collection','Set','HashSet','LinkedHashSet','TreeSet','SortedSet','NavigableSet',
             'Queue','Deque','ArrayDeque','Iterable','Vector','Stack','CopyOnWriteArrayList','SequencedCollection','PriorityQueue'}
ELEMENT_RETURNS = {'get':1,'getFirst':0,'getLast':0,'removeFirst':0,'removeLast':0,'peek':0,'poll':0,'pop':0,'element':0,
                   'first':0,'last':0,'pollFirst':0,'pollLast':0,'peekFirst':0,'peekLast':0}
MAP_LIKE = {'Map','HashMap','LinkedHashMap','TreeMap','SortedMap','NavigableMap','ConcurrentHashMap','ConcurrentMap','EnumMap','WeakHashMap','IdentityHashMap'}
ITERABLES = {'Iterable','Collection','List','Set','SortedSet','NavigableSet','Queue','Deque','ArrayList','LinkedList',
             'HashSet','LinkedHashSet','TreeSet','ArrayDeque','CopyOnWriteArrayList','Stack','Vector'}
ELEMENT_GETTERS = {'get','getFirst','getLast','remove','removeFirst','removeLast','peek','poll','pop','element',
                   'first','last','pollFirst','pollLast','peekFirst','peekLast','iterator','next'}


def nodes(root):
    pending=[root] if root is not None else []
    while pending:
        node=pending.pop()
        yield node
        pending.extend(reversed(node.named_children))


def named(node):
    return [n for n in node.named_children if n.type not in COMMENTS] if node is not None else []


def qualified(node):
    if node is None:return ''
    if node.type in ('identifier','type_identifier','this','super'):return txt(node)
    if node.type=='scoped_type_identifier':
        parts=[qualified(n) for n in named(node)]
        return '.'.join(parts) if parts and all(parts) else ''
    if node.type in ('scoped_identifier','field_access'):
        left=node.child_by_field_name('scope') or node.child_by_field_name('object')
        right=node.child_by_field_name('name') or node.child_by_field_name('field')
        a,b=qualified(left),qualified(right)
        return a+'.'+b if a and b else ''
    return ''


def modifiers(node):
    group=next((n for n in node.named_children if n.type=='modifiers'),None)
    return {txt(n) for n in group.children} if group is not None else set()


def type_text(node):
    """A declared type as text without annotations: 'List<Foo>', 'int[]', 'a.b.C', '?' when unknown."""
    if node is None:return '?'
    kind=node.type
    if kind in ('type_identifier','integral_type','floating_point_type','boolean_type','void_type'):return txt(node)
    parts=[n for n in named(node) if n.type not in ANNOTATIONS]
    if kind=='scoped_type_identifier':return '.'.join(type_text(n) for n in parts)
    if kind=='generic_type':
        base=[n for n in parts if n.type!='type_arguments']
        arguments=next((n for n in parts if n.type=='type_arguments'),None)
        inner=[type_text(n) for n in named(arguments) if n.type not in ANNOTATIONS] if arguments is not None else []
        return type_text(base[0])+('<'+','.join(inner)+'>' if inner else '<>') if base else '?'
    if kind=='array_type':
        dimensions=node.child_by_field_name('dimensions')
        return type_text(node.child_by_field_name('element'))+'[]'*max(1,txt(dimensions).count('['))
    if kind=='wildcard':
        if any(c.type=='super' for c in node.children) or not parts:return '?'
        return type_text(parts[-1])
    if kind=='annotated_type':return type_text(parts[-1]) if parts else '?'
    return '?'


def literal(node):
    kind=node.type;value=txt(node)
    if kind in ('decimal_integer_literal','hex_integer_literal','octal_integer_literal','binary_integer_literal'):
        return 'long' if value[-1:] in 'lL' else 'int'
    if kind in ('decimal_floating_point_literal','hex_floating_point_literal'):
        return 'float' if value[-1:] in 'fF' else 'double'
    return {'character_literal':'char','string_literal':'String','text_block':'String','true':'boolean',
            'false':'boolean','null_literal':'null'}.get(kind)


def expr(node):
    """A compact, JSON-able description of an expression, typed at resolve time."""
    if node is None:return ['?']
    kind=node.type
    if kind=='parenthesized_expression':
        inner=named(node);return expr(inner[-1]) if inner else ['?']
    if kind=='identifier':return ['n',txt(node)]
    if kind=='this':return ['this']
    if kind=='super':return ['super']
    if literal(node):return ['lit',literal(node)]
    if kind=='field_access':
        obj=node.child_by_field_name('object');field=node.child_by_field_name('field')
        if field is not None and field.type=='this':return ['othis',qualified(obj)]
        if field is None or field.type!='identifier' or any(c.type=='super' for c in node.children):return ['?']
        return ['f',expr(obj),txt(field)]
    if kind=='method_invocation':
        obj=node.child_by_field_name('object')
        if any(c.type=='super' for c in node.children if c!=obj) and obj is not None:return ['?']
        return ['c',expr(obj) if obj is not None else None,txt(node.child_by_field_name('name')),arguments(node)]
    if kind=='object_creation_expression':
        if node.child_by_field_name('object') is not None:return ['?']
        if any(n.type=='class_body' for n in node.named_children):
            return ['anon','<anonymous@'+str(node.start_point[0]+1)+':'+str(node.start_point[1])+'>']
        return ['new',type_text(node.child_by_field_name('type')),arguments(node)]
    if kind=='cast_expression':
        types=[n for n in node.children_by_field_name('type')]
        return ['cast',type_text(types[0]) if len(types)==1 else '?',expr(node.child_by_field_name('value'))]
    if kind=='array_access':return ['idx',expr(node.child_by_field_name('array'))]
    if kind=='array_creation_expression':
        depth=sum(1 for n in named(node) if n.type=='dimensions_expr')+sum(txt(n).count('[') for n in named(node) if n.type=='dimensions')
        return ['arr',type_text(node.child_by_field_name('type'))+'[]'*max(1,depth)]
    if kind=='ternary_expression':
        return ['cond',expr(node.child_by_field_name('consequence')),expr(node.child_by_field_name('alternative'))]
    if kind=='binary_expression':
        operator=txt(node.child_by_field_name('operator'))
        if operator in ('==','!=','<','>','<=','>=','&&','||'):return ['lit','boolean']
        left,right=expr(node.child_by_field_name('left')),expr(node.child_by_field_name('right'))
        if operator=='+':return ['plus',left,right]
        if operator in ('<<','>>','>>>'):return ['num1',left]
        return ['num',left,right]
    if kind=='instanceof_expression':return ['lit','boolean']
    if kind=='unary_expression':
        operator=txt(node.child_by_field_name('operator'))
        return ['lit','boolean'] if operator=='!' else ['num1',expr(node.child_by_field_name('operand'))]
    if kind=='update_expression':
        inner=named(node);return ['num1',expr(inner[0])] if inner else ['?']
    if kind=='assignment_expression':return expr(node.child_by_field_name('left'))
    if kind=='lambda_expression':
        group=node.child_by_field_name('parameters')
        count=1 if group is not None and group.type=='identifier' else len(named(group)) if group is not None else 0
        return ['fn',count]
    if kind=='method_reference':return ['fn',None]
    if kind=='class_literal':return ['lit','Class']
    return ['?']


def arguments(node):
    group=node.child_by_field_name('arguments')
    return [expr(n) for n in named(group)] if group is not None else []


def block_end(node):
    """Last line where a local declared at node is in scope: the end of the enclosing block or statement."""
    current=node.parent
    while current is not None and current.type not in ('block','switch_block_statement_group','switch_rule','constructor_body',
                                                       'for_statement','enhanced_for_statement','catch_clause',
                                                       'try_with_resources_statement','lambda_expression','class_body',
                                                       'method_declaration','constructor_declaration','switch_block'):
        current=current.parent
    return (current or node).end_point[0]+1


def scope_of(root,start_line,end_line):
    """Local names of a body: [name, kind, value, first line, last line]; kind t=declared type, e=initializer, each=loop value, ?=unknown."""
    entries=[];opaque_types=set()
    def add(name_node,kind,value,last):
        if name_node is not None:entries.append([txt(name_node),kind,value,name_node.start_point[0]+1,last])
    for node in nodes(root):
        kind=node.type
        if kind in TYPES or kind=='class_body':continue
        if kind in ('local_variable_declaration','resource'):
            declared=node.child_by_field_name('type');text=type_text(declared)
            declarators=[n for n in node.named_children if n.type=='variable_declarator'] if kind=='local_variable_declaration' else [node]
            last=block_end(node) if kind=='local_variable_declaration' else node.parent.parent.end_point[0]+1
            for declarator in declarators:
                name=declarator.child_by_field_name('name');value=declarator.child_by_field_name('value')
                dims=declarator.child_by_field_name('dimensions')
                if text=='var':add(name,'e',expr(value) if value is not None else ['?'],last)
                else:add(name,'t',text+'[]'*(txt(dims).count('[') if dims is not None else 0),last)
        elif kind=='enhanced_for_statement':
            text=type_text(node.child_by_field_name('type'))
            name=node.child_by_field_name('name')
            if text=='var':add(name,'each',expr(node.child_by_field_name('value')),node.end_point[0]+1)
            else:add(name,'t',text,node.end_point[0]+1)
        elif kind=='catch_formal_parameter':
            caught=next((n for n in node.named_children if n.type=='catch_type'),None)
            options=named(caught)
            add(node.child_by_field_name('name'),'t' if len(options)==1 else '?',type_text(options[0]) if len(options)==1 else '',node.parent.end_point[0]+1)
        elif kind=='lambda_expression':
            group=node.child_by_field_name('parameters');last=node.end_point[0]+1
            if group is not None and group.type=='identifier':add(group,'?','',last)
            elif group is not None:
                for parameter in named(group):
                    if parameter.type=='identifier':add(parameter,'?','',last)
                    elif parameter.type in ('formal_parameter','spread_parameter'):
                        text=type_text(parameter.child_by_field_name('type') or next((n for n in parameter.named_children if n.type not in ('modifiers','variable_declarator','identifier')),None))
                        name=parameter.child_by_field_name('name') or next((n.child_by_field_name('name') for n in parameter.named_children if n.type=='variable_declarator'),None)
                        add(name,'?' if text in ('var','?') else 't',text+('[]' if parameter.type=='spread_parameter' else ''),last)
        elif kind=='instanceof_expression':
            name=node.child_by_field_name('name')
            right=node.child_by_field_name('right') or node.child_by_field_name('pattern')
            if name is not None:add(name,'t',type_text(right),block_end(node.parent) if node.parent is not None else end_line)
            elif right is not None and right.type!='type_identifier':
                for sub in nodes(right):
                    if sub.type=='type_pattern':
                        parts=named(sub);add(parts[-1],'?','',end_line)
        elif kind=='type_pattern':
            if node.parent is not None and node.parent.type=='instanceof_expression':continue
            parts=named(node)
            if len(parts)>=2 and parts[-1].type=='identifier':
                add(parts[-1],'t' if node.parent is not None and node.parent.type=='pattern' else '?',type_text(parts[0]),block_end(node))
        elif kind=='record_pattern_component' or kind=='record_pattern':
            for sub in named(node):
                if sub.type=='identifier':add(sub,'?','',end_line)
        elif kind=='local_class_declaration':
            continue
    return entries


def parameters_of(node):
    group=node.child_by_field_name('parameters')
    out=[]
    for parameter in named(group):
        if parameter.type=='formal_parameter':
            out.append(dict(name=txt(parameter.child_by_field_name('name')),type=type_text(parameter.child_by_field_name('type'))+'[]'*txt(parameter.child_by_field_name('dimensions')).count('[') if parameter.child_by_field_name('dimensions') is not None else type_text(parameter.child_by_field_name('type')),varargs=False))
        elif parameter.type=='spread_parameter':
            declarator=next((n for n in parameter.named_children if n.type=='variable_declarator'),None)
            base=next((n for n in parameter.named_children if n.type not in ('modifiers','variable_declarator')+ANNOTATIONS),None)
            out.append(dict(name=txt(declarator.child_by_field_name('name')) if declarator is not None else '',type=type_text(base)+'[]',varargs=True))
        elif parameter.type=='receiver_parameter':continue
    return out


def type_parameters(node):
    group=node.child_by_field_name('type_parameters')
    out=[]
    for parameter in named(group):
        if parameter.type!='type_parameter':continue
        parts=[n for n in named(parameter) if n.type not in ANNOTATIONS]
        bound=next((n for n in parts if n.type=='type_bound'),None)
        bounds=[type_text(n) for n in named(bound)] if bound is not None else []
        out.append([txt(parts[0]),bounds[0] if bounds else None])
    return out


def handle_call(ex,node,function_id,class_id=None):
    constructor=node.type!='method_invocation'
    obj=node.child_by_field_name('object')
    if constructor:
        name='<init>'
        if node.type=='explicit_constructor_invocation':
            head=node.child_by_field_name('constructor')
            spec=['ctor','this' if head is not None and head.type=='this' else 'super',arguments(node),obj is not None]
        else:
            body=any(n.type=='class_body' for n in node.named_children)
            spec=['ctor','new',arguments(node),obj is not None,type_text(node.child_by_field_name('type')),body]
        line=node.start_point[0]+1;receiver=qualified(node.child_by_field_name('type'))
    else:
        name_node=node.child_by_field_name('name');name=txt(name_node)
        spec=['call',expr(obj) if obj is not None else None,arguments(node)]
        if obj is not None and obj.type=='super':spec=['call',['super'],arguments(node)]
        line=name_node.start_point[0]+1;receiver=qualified(obj)
    group=node.child_by_field_name('arguments')
    ex.calls.append(dict(caller=function_id,name=name,recv=('java_constructor ' if constructor else 'java_method ')+json.dumps(spec,separators=(',',':')),
        recv_name=receiver,line=line,column_bytes=node.start_point[1],
        nargs=len(named(group)) if group is not None else 0,
        splat=0,dynamic=0,end=(node.end_point[0]+1,node.end_point[1])))


def escaped_syntax(source):
    """Java translates \\uXXXX before parsing: only escapes that become quotes, backslashes or line ends change the syntax."""
    for match in re.finditer(rb'\\u+([0-9a-fA-F]{4})',source):
        if int(match.group(1),16) in (0x22,0x27,0x5c,0x0a,0x0d,0x2a,0x2f):return True
    return False


def extract(ex,root):
    module=ex.add_sym('<module>','module',None,root,sig='')
    def observe(owner,kind,node,value):
        ex.observations.append(dict(owner=owner,kind='java.'+kind,callee='',line=node.start_point[0]+1,
                                    value=json.dumps(value,sort_keys=True),value_kind='json'))
    package=''
    imports=[]
    for node in root.named_children:
        if node.type=='package_declaration':
            package=next((qualified(n) for n in node.named_children if n.type in ('identifier','scoped_identifier')),'')
        elif node.type=='import_declaration':
            path=next((qualified(n) for n in node.named_children if n.type in ('identifier','scoped_identifier')),'')
            static=any(n.type=='static' for n in node.children)
            wildcard=any(n.type=='asterisk' for n in node.named_children)
            imports.append(dict(path=path,static=static,wildcard=wildcard))
            ex.imports.append((path+('.*' if wildcard else ''),'static' if static else '',node.start_point[0]+1))
    directory=posixpath.dirname(ex.source_path or '')
    suffix=package.replace('.','/')
    source_root=(directory[:-len(suffix)].rstrip('/') if suffix and (directory==suffix or directory.endswith('/'+suffix)) else directory if not suffix else None)
    observe(module,'file',root,dict(package=package,root=source_root,imports=imports,
            excluded=root.has_error or escaped_syntax(ex.src),module_info=any(n.type=='module_declaration' for n in root.named_children)))

    components_of={};extends={}
    def implicit_super(owner,at):
        """A constructor without this(...) or super(...) starts with an implicit super()."""
        ex.calls.append(dict(caller=owner,name='<init>',recv='java_constructor '+json.dumps(['ctor','super',[],False,'',False,'implicit'],separators=(',',':')),
            recv_name='super',line=at.start_point[0]+1,column_bytes=at.start_point[1],nargs=0,splat=0,dynamic=0,end=(at.end_point[0]+1,at.end_point[1])))
    def declare_type(node,owner,name,kind,anonymous_super=None):
        sid=ex.add_sym(name,DEFINITIONS.get(kind,'interface') if kind!='anonymous' else 'class',owner,node,
                       exported=int('public' in modifiers(node)) if kind!='anonymous' else 0)
        body=node.child_by_field_name('body') if kind!='anonymous' else node
        members=[]
        for member in named(body):
            members.extend(named(member) if member.type=='enum_body_declarations' else [member])
        fields=[];nested=[]
        for member in members:
            if member.type in ('field_declaration','constant_declaration'):
                text=type_text(member.child_by_field_name('type'));static='static' in modifiers(member) or kind=='interface_declaration'
                for declarator in (n for n in member.named_children if n.type=='variable_declarator'):
                    dims=declarator.child_by_field_name('dimensions')
                    fields.append([txt(declarator.child_by_field_name('name')),text+'[]'*(txt(dims).count('[') if dims is not None else 0),static])
            elif member.type in TYPES:nested.append(txt(member.child_by_field_name('name')))
            elif member.type=='enum_constant':fields.append([txt(member.child_by_field_name('name')),name,True])
        components=[]
        if kind=='record_declaration':
            components=[[p['name'],p['type']] for p in parameters_of(node)]
            fields.extend([c[0],c[1],False] for c in components)
        superclass=next((n for n in node.named_children if n.type=='superclass'),None) if kind!='anonymous' else None
        interfaces=next((n for n in node.named_children if n.type in ('super_interfaces','extends_interfaces')),None) if kind!='anonymous' else None
        interface_list=[]
        if interfaces is not None:
            listed=next((n for n in interfaces.named_children if n.type=='type_list'),interfaces)
            interface_list=[type_text(n) for n in named(listed) if n.type not in ANNOTATIONS]
        flags=modifiers(node) if kind!='anonymous' else set()
        observe(sid,'symbol',node,dict(role='type',name=name,public='public' in flags,static='static' in flags,
            final='final' in flags or kind in ('record_declaration','anonymous'),abstract='abstract' in flags,
            heritage=superclass is not None or bool(interface_list) or kind=='anonymous',
            superclass=anonymous_super if kind=='anonymous' else type_text(named(superclass)[-1]) if superclass is not None and named(superclass) else None,
            interfaces=interface_list,nested=node.parent is None or node.parent.type!='program',
            fields=fields,types=nested,components=components,kind=kind,tparams=type_parameters(node) if kind!='anonymous' else []))
        components_of[sid]=components;extends[sid]=superclass is not None
        if kind=='class_declaration' and superclass is not None and not any(m.type=='constructor_declaration' for m in members):
            implicit_super(sid,node.child_by_field_name('name'))
        for member in members:visit(member,sid,sid)
        if kind=='enum_declaration':
            for constant in (m for m in members if m.type=='enum_constant'):
                group=constant.child_by_field_name('arguments')
                ex.calls.append(dict(caller=sid,name='<init>',recv='java_constructor '+json.dumps(['ctor','enum',[expr(n) for n in named(group)],False,name,False],separators=(',',':')),
                    recv_name=name,line=constant.start_point[0]+1,column_bytes=constant.start_point[1],
                    nargs=len(named(group)) if group is not None else 0,splat=0,dynamic=0,end=(constant.end_point[0]+1,constant.end_point[1])))
        return sid

    def visit(node,owner,cls):
        if node.type in TYPES:
            declare_type(node,owner,txt(node.child_by_field_name('name')),node.type)
            return
        if node.type in ('method_declaration','constructor_declaration','compact_constructor_declaration','annotation_type_element_declaration'):
            name=txt(node.child_by_field_name('name'))
            flags=modifiers(node)
            parameters=parameters_of(node) if node.type!='compact_constructor_declaration' else [
                dict(name=c[0],type=c[1],varargs=False) for c in components_of.get(cls,[])]
            minimum=sum(not p['varargs'] for p in parameters)
            maximum=None if any(p['varargs'] for p in parameters) else len(parameters)
            sid=ex.add_sym(name,'method',owner,node,pmin=minimum,pmax=maximum,exported=int('public' in flags))
            body=node.child_by_field_name('body')
            observe(sid,'symbol',node,dict(role='method' if node.type in ('method_declaration','annotation_type_element_declaration') else 'constructor',name=name,
                static='static' in flags,final='final' in flags,visibility=next((v for v in ('public','private','protected') if v in flags),'package'),
                body=body is not None,params=[[p['type'],p['varargs']] for p in parameters],
                returns=type_text(node.child_by_field_name('type')) if node.type!='constructor_declaration' and node.type!='compact_constructor_declaration' else None,
                tparams=type_parameters(node),default='default' in flags))
            first,last=node.start_point[0]+1,node.end_point[0]+1
            entries=[[p['name'],'t',p['type'],first,last] for p in parameters]+(scope_of(body,first,last) if body is not None else [])
            observe(sid,'scope',node,dict(locals=entries))
            if node.type=='constructor_declaration' and body is not None and extends.get(cls) and not any(n.type=='explicit_constructor_invocation' for n in named(body)[:1]):
                implicit_super(sid,node.child_by_field_name('name'))
            if body is not None:visit(body,sid,cls)
            return
        if node.type in ('field_declaration','constant_declaration'):
            for declaration in node.named_children:
                if declaration.type!='variable_declarator':continue
                ex.add_sym(txt(declaration.child_by_field_name('name')),'variable',owner,declaration)
                value=declaration.child_by_field_name('value')
                if value is not None:
                    observe(owner,'scope',value,dict(locals=scope_of(value,value.start_point[0]+1,value.end_point[0]+1)));visit(value,owner,cls)
            return
        if (node.type=='static_initializer' or (node.type=='block' and node.parent.type=='class_body')) and owner==cls:
            observe(owner,'scope',node,dict(locals=scope_of(node,node.start_point[0]+1,node.end_point[0]+1)))
        if node.type=='enum_constant':
            for group in node.named_children:
                if group.type=='argument_list':observe(owner,'scope',group,dict(locals=scope_of(group,group.start_point[0]+1,group.end_point[0]+1)))
        if node.type in CALL_TYPES:handle_call(ex,node,owner,cls)
        elif node.type=='method_reference':
            parts=[n for n in named(node) if n.type!='type_arguments']
            constructor=any(n.type=='new' for n in node.children)
            name=txt(parts[-1]) if not constructor and parts and parts[-1].type=='identifier' else '<init>'
            head=parts[0] if parts else None
            spec=['new',type_text(head) if head is not None and head.type.endswith('type') else qualified(head)] if constructor else [
                 'ref',expr(head) if head is not None and head.type not in ('generic_type','array_type','integral_type') else ['?']]
            ex.references.append(dict(owner=owner,name=name,receiver=json.dumps(spec,separators=(',',':')),kind='java.constructor_reference' if constructor else 'java.method_reference',line=node.start_point[0]+1))
        for child in node.named_children:
            if node.type in ('object_creation_expression','enum_constant') and child.type=='class_body':
                name='<anonymous@'+str(node.start_point[0]+1)+':'+str(node.start_point[1])+'>'
                if node.type=='object_creation_expression':parent_type=type_text(node.child_by_field_name('type'))
                else:
                    declaration=node.parent.parent if node.parent is not None else None
                    parent_type=txt(declaration.child_by_field_name('name')) if declaration is not None and declaration.type=='enum_declaration' else None
                declare_type(child,owner,name,'anonymous',parent_type if parent_type!='?' else None)
                if node.type=='enum_constant':pass
            else:visit(child,owner,cls)
    for node in root.named_children:visit(node,module,None)
    return ex


def store_config(db,paths):
    value=json.dumps(sorted(paths))
    previous=db.execute("SELECT v FROM meta WHERE k='java_modules'").fetchone()
    db.execute("INSERT OR REPLACE INTO meta VALUES('java_modules',?)",(value,))
    return previous is None or previous[0]!=value


def split_args(text):
    out=[];depth=0;current=''
    for char in text:
        if char=='<':depth+=1
        elif char=='>':depth-=1
        if char==',' and depth==0:out.append(current);current=''
        else:current+=char
    if current:out.append(current)
    return out


def module_key(root):
    if root is None:return None
    match=re.match(r'^(.*?)(?:^|/)src/[^/]+/(?:java|kotlin|groovy)$',root)
    return match.group(1) if match else root


# Types: ('P', sid, args) project · ('X', name, args) external · ('prim', name) · ('arr', element) · ('tv', name, bound) · ('null',) · ('fn', arity)
OBJECT=('X','Object',None)


class JavaClasses:
    def __init__(self,db):
        self.paths=dict(db.execute("SELECT id,path FROM files WHERE lang='java'"))
        self.files,self.facts,self.scopes={},{},defaultdict(list)
        for fid,owner,kind,value in db.execute("SELECT file_id,owner_id,kind,value FROM observations WHERE kind IN ('java.file','java.symbol','java.scope')"):
            fact=json.loads(value)
            if kind=='java.file':self.files[fid]=fact
            elif kind=='java.symbol':self.facts[owner]=fact
            else:self.scopes[owner].extend(fact.get('locals',[]))
        self.symbols={sid:(fid,parent,kind) for sid,fid,parent,kind in db.execute("SELECT s.id,s.file_id,s.parent_id,s.kind FROM symbols s JOIN files f ON f.id=s.file_id WHERE f.lang='java'")}
        self.top=defaultdict(list);self.methods=defaultdict(list);self.member_types={};self.constructors=defaultdict(list)
        self.children=defaultdict(list);self.anonymous={}
        for sid,fact in self.facts.items():
            fid,parent,kind=self.symbols[sid]
            if fact['role']=='type':
                info=self.files[fid]
                if not fact['nested']:self.top[info['package']+'.'+fact['name'] if info['package'] else fact['name']].append(sid)
                elif parent in self.facts or parent in self.symbols:self.member_types[parent,fact['name']]=sid
                self.children[parent].append(sid)
                if fact['kind']=='anonymous':self.anonymous[fid,fact['name']]=sid
            elif fact['role']=='method':self.methods[parent,fact['name']].append(sid)
            elif fact['role']=='constructor':self.constructors[parent].append(sid)
        self.cache={};self.subtypes_cache=None

    # ---------------------------------------------------------------- structure
    def is_type(self,sid):return self.facts.get(sid,{}).get('role')=='type'

    def owner_class(self,owner):
        while owner is not None and not self.is_type(owner):
            owner=self.symbols.get(owner,(None,None,None))[1]
        return owner

    def top_level(self,sid):
        while sid is not None and self.facts.get(sid,{}).get('nested'):
            sid=self.owner_class(self.symbols[sid][1])
        return sid

    def package_of(self,sid):return self.files[self.symbols[sid][0]]['package']

    def pick(self,sids,fid):
        """One declaration for a fully qualified name: the same source root, else the same module; else unknown."""
        if len(sids)==1:
            other=self.files[self.symbols[sids[0]][0]];mine=self.files[fid]
            sure=other['root']==mine['root'] or module_key(other['root'])==module_key(mine['root'])
            return sids[0],sure
        mine=self.files[fid]
        same=[s for s in sids if self.files[self.symbols[s][0]]['root']==mine['root']]
        if len(same)!=1:same=[s for s in sids if module_key(self.files[self.symbols[s][0]]['root'])==module_key(mine['root'])]
        return (same[0],True) if len(same)==1 else (None,False)

    # ---------------------------------------------------------------- types
    def parse(self,text):
        text=text.strip()
        dims=0
        while text.endswith('[]'):text=text[:-2].strip();dims+=1
        args=None
        if text.endswith('>') and '<' in text:
            cut=text.index('<');inner=text[cut+1:-1];text=text[:cut]
            args=[a.strip() for a in split_args(inner)] if inner.strip() else []
        return text,args,dims

    def resolve_type(self,text,fid,context):
        """A type written in file fid, inside the class or method `context` (sid or None)."""
        if not text or text=='?':return None
        key=(text,fid,context)
        if key in self.cache:return self.cache[key]
        self.cache[key]=None
        base,args,dims=self.parse(text)
        result=self._base(base,fid,context)
        if result is not None and args is not None and result[0] in ('P','X'):
            result=(result[0],result[1],tuple(self.resolve_type(a,fid,context) if a!='?' else None for a in args) if args else ())
        for _ in range(dims):result=('arr',result) if result is not None else None
        self.cache[key]=result
        return result

    def _base(self,name,fid,context):
        if name in PRIMITIVES:return ('prim',name)
        if name=='var':return None
        parts=name.split('.')
        first=self._simple(parts[0],fid,context)
        if first is not None and len(parts)>1:
            current=first
            for part in parts[1:]:
                if current[0]!='P':return ('X',name,None)
                nested=self.member_type(current[1],part)
                if nested is None:return None
                current=('P',nested,None)
            return current
        if first is not None:return first
        if len(parts)==1:return ('X',name,None)
        for cut in range(len(parts),0,-1):
            found=self.top.get('.'.join(parts[:cut]))
            if found:
                sid,_=self.pick(found,fid)
                if sid is None:return None
                current=('P',sid,None)
                for part in parts[cut:]:
                    nested=self.member_type(current[1],part)
                    if nested is None:return None
                    current=('P',nested,None)
                return current
        return ('X',name,None)

    def member_type(self,sid,name,seen=None):
        if (sid,name) in self.member_types:return self.member_types[sid,name]
        seen=seen or set()
        if sid in seen:return None
        seen.add(sid)
        for parent in self.supertypes(sid):
            if parent is not None and parent[0]=='P':
                found=self.member_type(parent[1],name,seen)
                if found is not None:return found
        return None

    def _simple(self,name,fid,context):
        scope=context
        if scope is not None and scope<0:
            # The header of a class (extends, implements): its type parameters are in scope, its members are not.
            header=-scope
            for variable,bound in self.facts[header].get('tparams',[]):
                if variable==name:
                    resolved=self.resolve_type(bound,fid,-header) if bound and bound.partition('<')[0]!=name else OBJECT
                    return ('tv',name,resolved or OBJECT,header)
            scope=self.symbols[header][1]
            if scope is not None and self.symbols[scope][2]=='module':scope=None
        while scope is not None:
            fact=self.facts.get(scope,{})
            for variable,bound in fact.get('tparams',[]):
                if variable==name:
                    resolved=self.resolve_type(bound,fid,self.symbols[scope][1]) if bound else OBJECT
                    return ('tv',name,resolved or OBJECT,scope)
            if fact.get('role')=='type':
                found=self.member_type(scope,name)
                if found is not None:return ('P',found,None)
            elif fact.get('role') in ('method','constructor'):
                local=[c for c in self.children[scope] if self.facts[c]['name']==name]
                if local:return ('P',local[0],None)
            if fact.get('role')=='type' and fact['name']==name and not fact['kind']=='anonymous':return ('P',scope,None)
            scope=self.symbols[scope][1] if scope in self.symbols else None
            if scope is not None and self.symbols[scope][2]=='module':scope=None
        info=self.files[fid]
        own=[sid for sid in self.top.get(info['package']+'.'+name if info['package'] else name,[]) if self.symbols[sid][0]==fid]
        if own:return ('P',own[0],None)
        for entry in info['imports']:
            if entry['wildcard'] or entry['path'].rpartition('.')[2]!=name:continue
            if entry['static']:
                owner=self._qualified(entry['path'].rpartition('.')[0],fid)
                if owner is None:return None   # an external member of that name may be a type
                nested=self.member_type(owner[1],name)
                if nested is not None:return ('P',nested,None)
                continue
            found=self._qualified(entry['path'],fid)
            if found is not None and not self.visible_type(found[1],fid):return None
            return found if found is not None else ('X',entry['path'],None)
        found=self.top.get(info['package']+'.'+name if info['package'] else name)
        if found:
            sid,_=self.pick(found,fid)
            return ('P',sid,None) if sid is not None else None
        hits=[]
        for entry in info['imports']:
            if not entry['wildcard']:continue
            found=self.top.get(entry['path']+'.'+name)
            if found:
                sid,_=self.pick(found,fid)
                if sid is None:return None
                hits.append(sid)
            else:
                owner=self._qualified(entry['path'],fid)
                if owner is not None and owner[0]=='P':
                    nested=self.member_type(owner[1],name)
                    if nested is not None:hits.append(nested)
        if len(set(hits))==1:return ('P',hits[0],None)
        if hits:return None
        return None

    def visible_type(self,sid,fid):
        fact=self.facts[sid];top=self.top_level(sid)
        return fact.get('public') or self.package_of(top)==self.files[fid]['package'] or self.symbols[sid][0]==fid

    def _qualified(self,path,fid):
        parts=path.split('.')
        for cut in range(len(parts),0,-1):
            found=self.top.get('.'.join(parts[:cut]))
            if found:
                sid,_=self.pick(found,fid)
                if sid is None:return None
                for part in parts[cut:]:
                    sid=self.member_type(sid,part)
                    if sid is None:return None
                return ('P',sid,None)
        return None

    def declared(self,sid):
        """The type of `this` inside class sid: its own type parameters as variables."""
        fact=self.facts[sid]
        return ('P',sid,tuple(self._simple(v,self.symbols[sid][0],sid) for v,_ in fact.get('tparams',[])) or None)

    def supertypes(self,sid):
        """Resolved direct supertypes; None marks a supertype the analysis cannot read."""
        key=('supers',sid)
        if key in self.cache:return self.cache[key]
        self.cache[key]=[]
        fact=self.facts[sid];fid=self.symbols[sid][0];context=-sid
        out=[]
        kind=fact['kind']
        if fact.get('superclass'):out.append(self.resolve_type(fact['superclass'],fid,context if kind!='anonymous' else self.symbols[sid][1]))
        elif kind=='enum_declaration':out.append(('X','Enum',None))
        elif kind=='record_declaration':out.append(('X','Record',None))
        elif kind not in ('interface_declaration','annotation_type_declaration'):out.append(OBJECT)
        out.extend(self.resolve_type(t,fid,context) for t in fact.get('interfaces',[]))
        if kind in ('interface_declaration','annotation_type_declaration') and not fact.get('interfaces'):out.append(OBJECT)
        out=[o if o is None or o[0] in ('P','X') else None for o in out]
        self.cache[key]=out
        return out

    def substitution(self,receiver):
        """Type variable name -> type for a parameterised project type."""
        if receiver is None or receiver[0]!='P' or not receiver[2]:return {}
        names=[(receiver[1],v) for v,_ in self.facts[receiver[1]].get('tparams',[])]
        return dict(zip(names,receiver[2])) if len(names)==len(receiver[2]) else {}

    def substitute(self,kind,mapping,raw=False):
        if kind is None:return None
        if kind[0]=='tv':
            if (kind[3],kind[1]) in mapping:return mapping[kind[3],kind[1]]
            return kind
        if kind[0]=='arr':
            inner=self.substitute(kind[1],mapping,raw);return ('arr',inner) if inner is not None else None
        if kind[0] in ('P','X') and kind[2]:
            return (kind[0],kind[1],tuple(self.substitute(a,mapping,raw) for a in kind[2]))
        return kind

    def ancestors(self,kind):
        """(type, substitution) for kind and every supertype; a None entry marks an unreadable supertype."""
        out=[];seen=set();pending=[kind]
        while pending:
            current=pending.pop(0)
            if current is None:out.append(None);continue
            if current[0]=='X':out.append(current);continue
            if current[0]!='P' or current[1] in seen:continue
            seen.add(current[1]);out.append(current)
            mapping=self.substitution(current)
            for parent in self.supertypes(current[1]):
                pending.append(self.substitute(parent,mapping) if parent is not None else None)
        return out

    def subtype(self,a,b):
        """True, False or None (unknown) for a <: b among reference types."""
        if a is None or b is None:return None
        if a[0]=='null':return b[0]!='prim'
        if b[0]=='tv':return self.subtype(a,b[2])
        if a[0]=='tv':
            if b[0]=='tv' and a[1]==b[1] and a[3]==b[3]:return True
            return self.subtype(a[2],b)
        if b[0]=='X' and b[1].rpartition('.')[2]=='Object':return a[0]!='prim'
        if a[0]=='arr':
            if b[0]=='arr':
                if a[1] is not None and a[1][0]=='prim':return b[1] is not None and b[1]==a[1]
                return self.subtype(a[1],b[1]) if b[1] is None or b[1][0]!='prim' else False
            return b[0]=='X' and b[1].rpartition('.')[2] in ('Cloneable','Serializable')
        if b[0]=='arr' or a[0]=='prim' or b[0]=='prim':return False
        if a[0]=='P':
            unknown=False
            for parent in self.ancestors(a):
                if parent is None:unknown=True
                elif parent[0]=='P' and b[0]=='P' and parent[1]==b[1]:return self.same_arguments(parent,b)
                elif parent[0]=='X' and b[0]=='X' and parent[1].rpartition('.')[2]==b[1].rpartition('.')[2]:return self.same_arguments(parent,b)
                elif parent[0]=='X' and parent[1].rpartition('.')[2] not in ('Object','Enum','Record'):unknown=True
            if b[0]=='P':return None if unknown and any(p is None for p in self.ancestors(a)) else False
            return None if unknown else False
        if a[0]=='X':
            if b[0]=='P':return False
            simple_a,simple_b=a[1].rpartition('.')[2],b[1].rpartition('.')[2]
            if simple_a==simple_b:return self.same_arguments(a,b)
            if simple_a in KNOWN_SUPERS:return simple_b in KNOWN_SUPERS[simple_a]
            if simple_b in KNOWN_SUPERS:return False   # final JDK classes have no subtypes
            return None
        return None

    def same_arguments(self,a,b):
        """Generic types are invariant: List<A> is a List<B> only for the same arguments; wildcards are not modelled."""
        if not b[2]:return True
        if a[2] and len(a[2])==len(b[2]) and all(x is not None and x==y for x,y in zip(a[2],b[2])):return True
        return None

    def convert(self,arg,param,phase):
        """Can a value of type arg be passed to param in this phase (1 strict, 2 loose with boxing)?"""
        if arg is None or param is None:return None
        if arg[0]=='fn':
            if param[0] in ('prim','arr'):return False
            if param[0]=='P' and self.facts[param[1]]['kind']!='interface_declaration':return False
            if param[0]=='X' and param[1].rpartition('.')[2] in KNOWN_SUPERS:return False
            return None
        if arg[0]=='prim':
            if param[0]=='prim':return param[1]==arg[1] or param[1] in WIDENING.get(arg[1],())
            if phase==1:return False
            return self.subtype(('X',BOXES.get(arg[1],'?'),None),param)
        if param[0]=='prim':
            if arg[0]=='null':return False
            if phase==1:return False
            if arg[0]=='X' and arg[1].rpartition('.')[2] in UNBOX:
                prim=UNBOX[arg[1].rpartition('.')[2]];return param[1]==prim or param[1] in WIDENING.get(prim,())
            if arg[0] in ('P','arr'):return False
            if arg[0]=='X' and arg[1].rpartition('.')[2] in KNOWN_SUPERS:return False
            return None
        return self.subtype(arg,param)

    def method_params(self,sid,mapping):
        fact=self.facts[sid];fid=self.symbols[sid][0]
        return [self.substitute(self.resolve_type(text,fid,sid),mapping) for text,_ in fact['params']]

    def applicable(self,sid,mapping,args,phase):
        fact=self.facts[sid];params=self.method_params(sid,mapping);varargs=bool(fact['params']) and fact['params'][-1][1]
        if phase<3 or not varargs:
            if len(params)!=len(args):return False
            pairs=list(zip(args,params))
        else:
            if len(args)<len(params)-1:return False
            element=params[-1][1] if params[-1] is not None and params[-1][0]=='arr' else None
            pairs=list(zip(args,params[:-1]))+[(a,element) for a in args[len(params)-1:]]
        result=True
        for arg,param in pairs:
            ok=self.convert(arg,param,phase)
            if ok is False:return False
            if ok is None:result=None
        return result

    def more_specific(self,a,b,mapping):
        pa,pb=self.method_params(a[0],a[1]),self.method_params(b[0],b[1])
        if len(pa)!=len(pb):return None
        out=True
        for x,y in zip(pa,pb):
            if x is None or y is None:return None
            ok=(x==y or y[1] in WIDENING.get(x[1],())) if x[0]=='prim' and y[0]=='prim' else self.subtype(x,y)
            if ok is not True:return ok
        return out

    def choose(self,candidates,args):
        """Java's overload selection: (chosen, sure). Unknown argument types give every possible candidate, not sure."""
        if not candidates:return [],True
        possible=[c for c in candidates if any(self.applicable(c[0],c[1],args,p) is not False for p in (1,2,3))]
        if len(possible)<=1:return possible,True
        for phase in (1,2,3):
            results=[(c,self.applicable(c[0],c[1],args,phase)) for c in possible]
            if all(r is False for _,r in results):continue
            if any(r is None for _,r in results):return [c for c,r in results if r is not False],False
            applicable=[c for c,r in results if r]
            best=[c for c in applicable if all(c is d or self.more_specific(c,d,None) is True for d in applicable)]
            if len(best)==1:return best,True
            return applicable,False
        return possible,False

    # ---------------------------------------------------------------- members
    def accessible(self,method,caller):
        fact=self.facts[method];target=self.owner_class(method)
        if fact['visibility']=='private':return self.top_level(target)==self.top_level(self.owner_class(caller))
        if fact['visibility']=='package' and self.facts[target]['kind']!='interface_declaration':
            return self.package_of(target)==self.package_of(caller)
        return True

    def members(self,kind,name,caller,nargs=None,static=False):
        """Methods named name that are members of kind: [(sid, substitution)], and whether the set is complete.
        External supertypes may add overloads: known ones are hidden by an override with the same parameters."""
        if kind is None:return [],False
        if kind[0]=='tv':kind=kind[2]
        if kind is None:return [],False
        if kind[0]=='arr':return [],name in EXTERNAL_MEMBERS['Object']
        if kind[0]!='P':return [],kind[0]!='X'
        found=[];complete=True;signatures=set();first=True;external=False
        superclasses=self.superclass_chain(kind) if static else None
        for parent in self.ancestors(kind):
            if parent is None:complete=False;continue
            if parent[0]=='X':
                if static and parent not in superclasses:continue
                simple=parent[1].rpartition('.')[2]
                if simple not in EXTERNAL_MEMBERS:complete=False
                elif name in EXTERNAL_MEMBERS[simple]:
                    if name in EXTERNAL_SIGNATURES:external=True
                    else:complete=False
                continue
            mapping=self.substitution(parent)
            interface=self.facts[parent[1]]['kind']=='interface_declaration'
            for sid in self.methods[parent[1],name]:
                fact=self.facts[sid]
                if not first and (fact['visibility']=='private' or (interface and fact['static'])):continue
                if not self.accessible(sid,caller):continue
                # A method overridden lower in the hierarchy is not a member again; overloads of one class all are.
                signature=tuple(text.rpartition('.')[2] for text,_ in fact['params'])
                if any(sig==signature and owner!=parent[1] for sig,owner in signatures):continue
                signatures.add((signature,parent[1]))
                found.append((sid,mapping))
            first=False
        if external and complete:
            for params in EXTERNAL_SIGNATURES[name]:
                if nargs is not None and len(params)!=nargs:continue
                covered=any(len(self.facts[sid]['params'])==len(params) and all(p=='*' or text.rpartition('.')[2].partition('<')[0]==p or len(text)<=2
                            for (text,_),p in zip(self.facts[sid]['params'],params)) for sid,_ in found)
                if not covered:complete=False
        return found,complete

    def superclass_chain(self,kind):
        out=[];seen=set()
        while kind is not None and kind[0]=='P' and kind[1] not in seen:
            seen.add(kind[1]);parents=self.supertypes(kind[1])
            fact=self.facts[kind[1]]
            if fact['kind'] in ('interface_declaration','annotation_type_declaration') or not parents:break
            kind=self.substitute(parents[0],self.substitution(kind)) if parents[0] is not None else None
            out.append(kind)
        return out

    def field(self,kind,name,caller):
        """Field name on kind: (type or None, status) with status found, absent or unknown."""
        if kind is None:return None,'unknown'
        if kind[0]=='tv':kind=kind[2]
        if kind is None:return None,'unknown'
        if kind[0]=='arr':return (('prim','int'),'found') if name=='length' else (None,'absent')
        if kind[0]!='P':return None,'unknown'
        status='absent'
        for parent in self.ancestors(kind):
            if parent is None:status='unknown';continue
            if parent[0]=='X':
                if parent[1].rpartition('.')[2] not in FIELDLESS:status='unknown'
                continue
            fact=self.facts[parent[1]]
            for field,text,_ in fact['fields']:
                if field==name:
                    declared=self.substitute(self.resolve_type(text,self.symbols[parent[1]][0],parent[1]),self.substitution(parent))
                    return (self.in_scope(declared,caller) if caller is not None else declared),'found'
        return None,status

    def static_imports(self,fid,name,want_field):
        """Members imported statically under name: (types or method candidates, sure). A single-static-import
        shadows the on-demand ones; an on-demand import of an external type may add its own members."""
        single=[e for e in self.files[fid]['imports'] if e['static'] and not e['wildcard'] and e['path'].rpartition('.')[2]==name]
        out=[];sure=True
        for entry in single or [e for e in self.files[fid]['imports'] if e['static'] and e['wildcard']]:
            if not entry['static']:continue
            path=entry['path'] if entry['wildcard'] else entry['path'].rpartition('.')[0]
            if not entry['wildcard'] and entry['path'].rpartition('.')[2]!=name:continue
            owner=self._qualified(path,fid)
            if owner is None:
                sure=False;continue
            if want_field:
                found,status=self.field(owner,name,None)
                if status=='found':out.append(found)
            else:
                for sid in self.methods[owner[1],name]:
                    if self.facts[sid]['static']:out.append((sid,{}))
        return out,sure

    # ---------------------------------------------------------------- expressions
    def local(self,owner,name,line):
        """A local variable or parameter visible at line: the entry, None, or 'blocked' when several disagree."""
        hits=[e for e in self.scopes.get(owner,()) if e[0]==name and e[3]<=line<=e[4]]
        if not hits:return None
        if len({(e[1],json.dumps(e[2])) for e in hits})>1:return 'blocked'
        return hits[-1]

    def name_value(self,fid,owner,name,line):
        """Simple expression name: ('v', type, sure) for a variable, ('t', type, sure) for a type, ('pkg', name, sure) else."""
        scope=owner;sure=True
        while scope is not None and scope in self.symbols and self.symbols[scope][2]!='module':
            entry=self.local(scope,name,line)
            if entry=='blocked':return None
            if entry is not None:return ('v',self.local_type(fid,scope,entry),sure)
            if self.is_type(scope):
                kind,status=self.field(self.declared(scope),name,owner)
                if status=='found':return ('v',kind,sure) if kind is not None else None
                if status=='unknown':sure=False
            scope=self.symbols[scope][1]
        found,imported_sure=self.static_imports(fid,name,True)
        if len(found)==1:return ('v',found[0],sure and imported_sure)
        if found:return None
        if any(e['static'] and (e['wildcard'] or e['path'].rpartition('.')[2]==name) and self._qualified(e['path'] if e['wildcard'] else e['path'].rpartition('.')[0],fid) is None
               for e in self.files[fid]['imports']):
            sure=False
        kind=self.resolve_type(name,fid,owner if owner in self.symbols else None)
        if kind is not None and kind[0] in ('P','X') and name[:1].isupper():return ('t',kind,True)
        if kind is not None and kind[0]=='P':return ('t',kind,sure)
        if kind is not None and kind[0]=='tv':return None
        return ('pkg',name,sure)

    def local_type(self,fid,scope,entry):
        kind=entry[1]
        if kind=='t':return self.resolve_type(entry[2],fid,scope)
        if kind not in ('e','each'):return None
        key=('local',id(entry))
        if key in self.cache:return self.cache[key]
        self.cache[key]=None
        value=self.value(fid,scope,entry[2],entry[3])
        found=value[1] if value and value[0]=='v' and value[2] and value[1] is not None else None
        if found is not None and kind=='each':found=self.element(found)
        if found is not None and found[0]=='null':found=None
        self.cache[key]=found
        return found

    def element(self,kind):
        if kind[0]=='arr':return kind[1]
        if kind[0]=='X' and kind[1].rpartition('.')[2] in ITERABLES and kind[2] and len(kind[2])==1:return kind[2][0]
        if kind[0]=='P':
            for parent in self.ancestors(kind):
                if parent is not None and parent[0]=='X' and parent[1].rpartition('.')[2] in ITERABLES and parent[2] and len(parent[2])==1:
                    return parent[2][0]
        return None

    def value(self,fid,owner,spec,line,depth=0):
        """('v', type, sure) · ('t', type, sure) · ('pkg', name, sure) · ('super', type, sure) · None."""
        if spec is None or depth>40:return None
        tag=spec[0]
        if tag=='n':return self.name_value(fid,owner,spec[1],line)
        if tag=='this':
            cls=self.owner_class(owner);return ('v',self.declared(cls),True) if cls is not None else None
        if tag=='super':
            cls=self.owner_class(owner)
            if cls is None:return None
            parents=self.supertypes(cls)
            return ('super',parents[0],True) if parents and parents[0] is not None else None
        if tag=='othis':
            cls=self.owner_class(owner)
            while cls is not None and self.facts[cls]['name']!=spec[1].rpartition('.')[2]:
                cls=self.owner_class(self.symbols[cls][1])
            return ('v',self.declared(cls),True) if cls is not None else None
        if tag=='lit':
            name=spec[1]
            if name in PRIMITIVES:return ('v',('prim',name),True)
            if name=='null':return ('v',('null',),True)
            return ('v',('X',name,None),True)
        if tag=='f':
            target=self.value(fid,owner,spec[1],line,depth+1)
            if target is None:return None
            if target[0]=='pkg':
                path=target[1]+'.'+spec[2]
                found=self._qualified(path,fid) if self.top.get(path) else None
                return ('t',found,target[2]) if found is not None else ('pkg',path,target[2])
            if target[0]=='t' and target[1][0]=='X' and spec[2] in ('MAX_VALUE','MIN_VALUE','TRUE','FALSE','SIZE','BYTES'):
                simple=target[1][1].rpartition('.')[2]
                if simple in UNBOX:
                    if spec[2] in ('SIZE','BYTES'):return ('v',('prim','int'),True)
                    return ('v',('X','Boolean',None) if simple=='Boolean' else ('prim',UNBOX[simple]),True)
            if target[0]=='t':
                kind,status=self.field(target[1],spec[2],owner)
                if status=='found':return ('v',kind,target[2]) if kind is not None else None
                if target[1][0]=='P':
                    nested=self.member_type(target[1][1],spec[2])
                    if nested is not None:return ('t',('P',nested,None),target[2])
                return None
            if target[0] in ('v','super'):
                kind,status=self.field(target[1],spec[2],owner)
                return ('v',kind,target[2]) if status=='found' and kind is not None else None
            return None
        if tag=='c':
            chosen,sure,_=self.invoke(fid,owner,spec[1],spec[2],spec[3],line,depth+1)
            if not chosen and spec[1] is not None:return self.jdk_call(fid,owner,spec,line,depth)
            if len(chosen)!=1:return None
            sid,mapping=chosen[0]
            return_type=self.return_type(sid,mapping,fid,owner,spec[3],line,depth)
            return ('v',return_type,sure) if return_type is not None else None
        if tag=='new':
            kind=self.resolve_type(spec[1],fid,self.owner_class(owner) if owner in self.symbols else None)
            if kind is not None and kind[0] in ('P','X') and kind[2]==():kind=(kind[0],kind[1],None)
            return ('v',kind,True) if kind is not None else None
        if tag=='anon':
            found=self.anonymous.get((fid,spec[1]))
            return ('v',('P',found,None),True) if found is not None else None
        if tag=='cast':
            kind=self.resolve_type(spec[1],fid,owner)
            return ('v',kind,True) if kind is not None else None
        if tag=='arr':
            kind=self.resolve_type(spec[1],fid,owner);return ('v',kind,True) if kind is not None else None
        if tag=='idx':
            target=self.value(fid,owner,spec[1],line,depth+1)
            if target and target[0]=='v' and target[1] is not None and target[1][0]=='arr':return ('v',target[1][1],target[2])
            return None
        if tag=='cond':
            a,b=self.value(fid,owner,spec[1],line,depth+1),self.value(fid,owner,spec[2],line,depth+1)
            if not a or not b or a[0]!='v' or b[0]!='v':return None
            if a[1]==b[1]:return ('v',a[1],a[2] and b[2])
            if a[1]==('null',) and b[1] and b[1][0]!='prim':return b
            if b[1]==('null',) and a[1] and a[1][0]!='prim':return a
            return None
        if tag in ('plus','num','num1'):
            values=[self.value(fid,owner,s,line,depth+1) for s in spec[1:]]
            kinds=[v[1] if v and v[0]=='v' else None for v in values]
            if tag=='plus' and any(k is not None and k[0]=='X' and k[1].rpartition('.')[2]=='String' for k in kinds):return ('v',('X','String',None),True)
            prims=[]
            for k in kinds:
                if k is None:return None
                if k[0]=='X' and k[1].rpartition('.')[2] in UNBOX:k=('prim',UNBOX[k[1].rpartition('.')[2]])
                if k[0]!='prim':return None
                prims.append(k[1])
            if all(p=='boolean' for p in prims):return ('v',('prim','boolean'),True)
            for wide in ('double','float','long'):
                if wide in prims:return ('v',('prim',wide),True)
            return ('v',('prim','int'),True)
        if tag=='fn':return ('v',('fn',spec[1]),True)
        return None

    def jdk_call(self,fid,owner,spec,line,depth):
        """The result of a few JDK generic methods on a container whose element type is known: list.get(0), map.get(k)."""
        target=self.value(fid,owner,spec[1],line,depth+1)
        if not target or target[0]!='v' or target[1] is None:return None
        name,count=spec[2],len(spec[3])
        kinds=[target[1]] if target[1][0]=='X' else [p for p in self.ancestors(target[1]) if p is not None and p[0]=='X'] if target[1][0]=='P' else []
        if target[1][0]=='P':
            found,_=self.members(target[1],name,owner,count)
            if found:return None
        for kind in kinds:
            simple=kind[1].rpartition('.')[2];args=kind[2] or ()
            result=None
            if simple in LIST_LIKE and len(args)==1 and ELEMENT_RETURNS.get(name)==count:result=args[0]
            elif simple=='Iterator' and len(args)==1 and name=='next' and count==0:result=args[0]
            elif simple in LIST_LIKE and len(args)==1 and name=='iterator' and count==0:result=('X','Iterator',(args[0],))
            elif simple in MAP_LIKE and len(args)==2:
                if name in ('get','remove') and count==1:result=args[1]
                elif name=='getOrDefault' and count==2:result=args[1]
                elif name=='values' and count==0:result=('X','Collection',(args[1],))
                elif name=='keySet' and count==0:result=('X','Set',(args[0],))
                elif name=='entrySet' and count==0:result=('X','Set',(('X','Entry',(args[0],args[1])),))
            elif simple=='Entry' and len(args)==2 and count==0 and name in ('getKey','getValue'):result=args[0 if name=='getKey' else 1]
            elif simple=='Optional' and len(args)==1 and (name,count) in (('get',0),('orElseThrow',0),('orElse',1),('orElseThrow',1)):result=args[0]
            if result is not None and result[0]!='tv':return ('v',result,target[2])
        return None

    def return_type(self,sid,mapping,fid,owner,args,line,depth):
        fact=self.facts[sid]
        if not fact.get('returns'):return None
        declared=self.resolve_type(fact['returns'],self.symbols[sid][0],sid)
        result=self.substitute(declared,mapping)
        variables={(sid,v) for v,_ in fact.get('tparams',[])}
        if variables and self.mentions(result,variables):
            # A method type variable fixed by one argument of that exact type: <T> T same(T value).
            inferred={}
            for (text,_),arg in zip(fact['params'],args):
                if (sid,text) in variables:
                    value=self.value(fid,owner,arg,line,depth+1)
                    if value and value[0]=='v' and value[1] is not None and value[1][0] in ('P','X','arr'):
                        if (sid,text) in inferred and inferred[sid,text]!=value[1]:return None
                        inferred[sid,text]=value[1]
            result=self.substitute(result,inferred)
        return self.in_scope(result,owner)

    def visible_variables(self,owner):
        out=set();scope=owner
        while scope is not None and scope in self.symbols and self.symbols[scope][2]!='module':
            out.update((scope,v) for v,_ in self.facts.get(scope,{}).get('tparams',[]))
            scope=self.symbols[scope][1]
        return out

    def free(self,kind,out):
        if kind is None:return out
        if kind[0]=='tv':out.add((kind[3],kind[1]))
        elif kind[0]=='arr':self.free(kind[1],out)
        elif kind[0] in ('P','X') and kind[2]:
            for a in kind[2]:self.free(a,out)
        return out

    def in_scope(self,kind,owner):
        """Type variables of other declarations were not tracked: as a whole type they are unknown, as a type
        argument they become an unknown argument (the class is still known, which is all a call binding needs)."""
        free=self.free(kind,set())
        if not free:return kind
        visible=self.visible_variables(owner)
        if free<=visible:return kind
        def clean(current,top):
            if current is None:return None
            if current[0]=='tv':return current if (current[3],current[1]) in visible else None
            if current[0]=='arr':
                inner=clean(current[1],top);return ('arr',inner) if inner is not None else None
            if current[0] in ('P','X') and current[2]:return (current[0],current[1],tuple(clean(a,False) for a in current[2]))
            return current
        return clean(kind,True)

    def mentions(self,kind,variables):
        if kind is None:return False
        if kind[0]=='tv':return (kind[3],kind[1]) in variables
        if kind[0]=='arr':return self.mentions(kind[1],variables)
        if kind[0] in ('P','X') and kind[2]:return any(self.mentions(a,variables) for a in kind[2])
        return False

    def argument_types(self,fid,owner,args,line,depth):
        out=[]
        for spec in args:
            value=self.value(fid,owner,spec,line,depth+1)
            out.append(value[1] if value and value[0]=='v' and value[2] else None)
        return out

    def invoke(self,fid,owner,receiver,name,args,line,depth=0):
        """A method call: ([(sid, substitution)], sure, receiver kind: 'this', 'super', 'type', 'value' or None)."""
        if receiver is None:
            scope=self.owner_class(owner);sure=True
            while scope is not None:
                found,complete=self.members(self.declared(scope),name,owner,len(args))
                if found:
                    chosen,picked=self.choose(found,self.argument_types(fid,owner,args,line,depth))
                    return chosen,sure and picked and complete,'this'
                if not complete:sure=False
                scope=self.owner_class(self.symbols[scope][1])
            found,imported_sure=self.static_imports(fid,name,False)
            if not found:return [],False,None
            chosen,picked=self.choose(found,self.argument_types(fid,owner,args,line,depth))
            return chosen,sure and picked and imported_sure,'type'
        target=self.value(fid,owner,receiver,line,depth+1)
        if target is None or target[0]=='pkg' or target[1] is None:return [],False,None
        found,complete=self.members(target[1],name,owner,len(args),static=target[0]=='t')
        if target[0]=='t':found=[c for c in found if self.facts[c[0]]['static']]
        chosen,picked=self.choose(found,self.argument_types(fid,owner,args,line,depth))
        return chosen,target[2] and picked and complete,{'t':'type','super':'super'}.get(target[0],'value')

    # ---------------------------------------------------------------- entry points
    def subtypes(self,sid):
        if self.subtypes_cache is None:
            self.subtypes_cache=defaultdict(set)
            for other,fact in self.facts.items():
                if fact['role']!='type':continue
                for parent in self.supertypes(other):
                    if parent is not None and parent[0]=='P':self.subtypes_cache[parent[1]].add(other)
        out=set();pending=[sid]
        while pending:
            for child in self.subtypes_cache.get(pending.pop(),()):
                if child not in out:out.add(child);pending.append(child)
        return out

    def overrides(self,sid):
        fact=self.facts[sid]
        if fact['static'] or fact['visibility']=='private' or fact['final']:return []
        cls=self.owner_class(sid);out=[]
        if self.facts[cls]['final']:return []
        signature=[text.rpartition('.')[2] for text,_ in fact['params']]
        for child in self.subtypes(cls):
            for other in self.methods[child,fact['name']]:
                theirs=[text.rpartition('.')[2] for text,_ in self.facts[other]['params']]
                if len(theirs)==len(signature) and all(a==b or len(a)<=2 or len(b)<=2 for a,b in zip(theirs,signature)):
                    if self.facts[other]['body'] and not self.facts[other]['static']:out.append(other)
        return out

    def call_targets(self,fid,owner,name,recv,rname,line):
        """[(sid, confidence)] for one call: high when the static binding is certain, medium for candidates and overrides."""
        if self.files.get(fid,{}).get('excluded') or owner not in self.symbols:return []
        _,_,payload=recv.partition(' ')
        if not payload:return []
        spec=json.loads(payload)
        if spec[0]=='ctor':
            chosen,sure=self.constructor_targets(fid,owner,spec,line)
            virtual=False
        else:
            chosen,sure,kind=self.invoke(fid,owner,spec[1],name,spec[2],line)
            chosen=[sid for sid,_ in chosen]
            virtual=kind in ('this','value')
        chosen=[sid for sid in chosen if not self.files[self.symbols[sid][0]]['excluded']]   # unreadable files supply no targets
        if not chosen:return []
        sure=sure and len(chosen)==1 and all(self.same_module(sid,fid) for sid in chosen)
        overriding=[other for other in self.overrides(chosen[0]) if other!=chosen[0]] if virtual and len(chosen)==1 else []
        # With overrides in the project the object decides at run time: every candidate is medium.
        out=[(sid,'high' if sure and not overriding else 'medium') for sid in chosen]
        return out+[(other,'medium') for other in overriding]

    def constructor_targets(self,fid,owner,spec,line):
        mode,args=spec[1],spec[2]
        if spec[3]:return [],False
        cls=self.owner_class(owner)
        if mode=='new':
            kind=self.resolve_type(spec[4],fid,owner)
            if kind is None or kind[0]!='P':return [],False
            target=kind[1];mapping=self.substitution(kind) if kind[2] else {}
            if self.facts[target]['kind'] in ('interface_declaration','annotation_type_declaration'):return [],False
        elif mode=='enum':target,mapping=cls,{}
        elif mode=='this':target,mapping=cls,{}
        else:
            parents=self.supertypes(cls) if cls is not None else []
            if not parents or parents[0] is None or parents[0][0]!='P':return [],False
            target,mapping=parents[0][1],self.substitution(parents[0])
        if target is None:return [],False
        candidates=[(sid,mapping) for sid in self.constructors[target] if mode=='enum' or self.accessible(sid,owner)]
        chosen,sure=self.choose(candidates,self.argument_types(fid,owner,args,line,0))
        return [sid for sid,_ in chosen],sure

    def targets(self,fid,owner,name,receiver='',line=0):
        """Method and constructor references: a target only when the name has a single member."""
        if self.files.get(fid,{}).get('excluded') or owner not in self.symbols:return []
        try:spec=json.loads(receiver)
        except ValueError:return []
        if not isinstance(spec,list) or not spec:return []
        if spec[0]=='new':
            kind=self.resolve_type(spec[1],fid,owner)
            if kind is None or kind[0]!='P':return []
            found=self.constructors[kind[1]]
            return found if len(found)==1 else []
        target=self.value(fid,owner,spec[1],line)
        if target is None or target[0] not in ('v','t','super') or target[1] is None or not target[2]:return []
        found,complete=self.members(target[1],name,owner)
        return [found[0][0]] if len(found)==1 and complete else []

    def same_module(self,sid,fid):
        return module_key(self.files[self.symbols[sid][0]]['root'])==module_key(self.files[fid]['root'])

    def external(self,fid,owner,name,recv,line):
        """True when a call without targets is made on a value of a known external type, or reaches only
        members inherited from an external supertype: the call leaves the project, it is not a gap."""
        if self.files.get(fid,{}).get('excluded') or owner not in self.symbols:return False
        _,_,payload=recv.partition(' ')
        if not payload:return False
        spec=json.loads(payload)
        if spec[0]=='ctor':
            if spec[1]!='new' or spec[3] or spec[5]:return False   # an anonymous body is project code
            kind=self.resolve_type(spec[4],fid,owner)
            return kind is not None and kind[0]=='X'
        receiver=spec[1]
        if receiver is None:
            scope=self.owner_class(owner)
            while scope is not None:
                found,complete=self.members(self.declared(scope),name,owner,len(spec[2]))
                if found or not complete:return not found
                scope=self.owner_class(self.symbols[scope][1])
            single=[e for e in self.files[fid]['imports'] if e['static'] and not e['wildcard'] and e['path'].rpartition('.')[2]==name]
            return any(self._qualified(e['path'].rpartition('.')[0],fid) is None for e in single)
        target=self.value(fid,owner,receiver,line)
        if target is None or target[0] not in ('v','t','super') or target[1] is None:return False
        kind=target[1]
        if kind[0]=='tv':kind=kind[2]
        if kind is None:return False
        if kind[0] in ('X','arr','prim'):return True
        if kind[0]=='P':
            found,complete=self.members(kind,name,owner,len(spec[2]))
            return not found and not complete
        return False
