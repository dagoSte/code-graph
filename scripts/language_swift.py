"""Swift calls resolved from declared types, argument labels and the module's types and extensions; no build or package execution."""
from collections import defaultdict
import json

EXTENSIONS={'.swift':'swift'}
DEFINITIONS={'function_declaration':'function','class_declaration':'class','protocol_declaration':'interface'}
CALL_TYPES=('call_expression',)
BINARY={'additive_expression','multiplicative_expression','infix_expression','comparison_expression',
        'conjunction_expression','disjunction_expression','nil_coalescing_expression'}
# Top-level public/SPI SDK names, Apple Swift 6.4.2 symbol graph in mode 5; collision guard.
STDLIB_NAMES=set("""
Actor AdditiveArithmetic AnyActor AnyBidirectionalCollection AnyClass AnyCollection AnyHashable AnyIndex
AnyIterator AnyKeyPath AnyObject AnyRandomAccessCollection AnyRegexOutput AnySequence Array
ArrayLiteralConvertible ArraySlice AsyncCompactMapSequence AsyncDropFirstSequence AsyncDropWhileSequence
AsyncFilterSequence AsyncFlatMapSequence AsyncIteratorProtocol AsyncMapSequence AsyncPrefixSequence
AsyncPrefixWhileSequence AsyncSequence AsyncStream AsyncThrowingCompactMapSequence
AsyncThrowingDropWhileSequence AsyncThrowingFilterSequence AsyncThrowingFlatMapSequence
AsyncThrowingMapSequence AsyncThrowingPrefixWhileSequence AsyncThrowingStream
AutoreleasingUnsafeMutablePointer BidirectionalCollection BidirectionalIndexable BidirectionalSlice
BinaryFloatingPoint BinaryInteger BitwiseCopyable Bool BooleanLiteralConvertible BooleanLiteralType
BorrowingIteratorAdapter BorrowingIteratorProtocol ByteOrder CBool CChar CChar16 CChar32 CChar8 CDouble
CFloat CFloat16 CInt CLong CLongDouble CLongLong CShort CSignedChar CUnsignedChar CUnsignedInt
CUnsignedLong CUnsignedLongLong CUnsignedShort CVaListPointer CVarArg CWideChar CancellationError
CaseIterable Character CheckedContinuation Clock ClosedRange ClosedRangeIndex Codable CodingKey
CodingKeyRepresentable CodingUserInfoKey Collection CollectionDifference CollectionOfOne CommandLine
Comparable ConcurrentValue ContiguousArray Continuation ContinuousClock ConvertibleFromBytes
ConvertibleToBytes Copyable CountableClosedRange CountablePartialRangeFrom CountableRange
CustomConsumingRegexComponent CustomDebugStringConvertible CustomLeafReflectable
CustomPlaygroundDisplayConvertible CustomPlaygroundQuickLookable CustomReflectable
CustomStringConvertible DebugDescription Decodable Decoder DecodingError DefaultBidirectionalIndices
DefaultIndices DefaultRandomAccessIndices DefaultStringInterpolation Dictionary DictionaryIndex
DictionaryIterator DictionaryLiteral DictionaryLiteralConvertible DiscardingTaskGroup DiscontiguousSlice
Double DropFirstSequence DropWhileSequence Duration DurationProtocol EmptyCollection EmptyIterator
Encodable Encoder EncodingError EnumeratedIterator EnumeratedSequence Equatable Error Escapable Executor
ExecutorJob ExpressibleByArrayLiteral ExpressibleByBooleanLiteral ExpressibleByDictionaryLiteral
ExpressibleByExtendedGraphemeClusterLiteral ExpressibleByFloatLiteral ExpressibleByIntegerLiteral
ExpressibleByNilLiteral ExpressibleByStringInterpolation ExpressibleByStringLiteral
ExpressibleByUnicodeScalarLiteral ExtendedGraphemeClusterLiteralConvertible ExtendedGraphemeClusterType
FixedWidthInteger FlattenBidirectionalCollection FlattenBidirectionalCollectionIndex FlattenCollection
FlattenCollectionIndex FlattenSequence Float Float16 Float32 Float64 FloatLiteralConvertible
FloatLiteralType FloatingPoint FloatingPointClassification FloatingPointRoundingRule FloatingPointSign
FullyInhabited GlobalActor Hashable Hasher Identifiable Indexable IndexableBase IndexingIterator
InlineArray InstantProtocol Int Int128 Int16 Int32 Int64 Int8 IntegerLiteralConvertible
IntegerLiteralType Iterable IteratorOverOne IteratorProtocol IteratorSequence Job JobPriority
JoinedIterator JoinedSequence KeyPath KeyValuePairs KeyedDecodingContainer KeyedDecodingContainerProtocol
KeyedEncodingContainer KeyedEncodingContainerProtocol LazyBidirectionalCollection LazyCollection
LazyCollectionProtocol LazyDropWhileBidirectionalCollection LazyDropWhileCollection LazyDropWhileIndex
LazyDropWhileIterator LazyDropWhileSequence LazyFilterBidirectionalCollection LazyFilterCollection
LazyFilterIndex LazyFilterIterator LazyFilterSequence LazyMapBidirectionalCollection LazyMapCollection
LazyMapIterator LazyMapRandomAccessCollection LazyMapSequence LazyPrefixWhileBidirectionalCollection
LazyPrefixWhileCollection LazyPrefixWhileIndex LazyPrefixWhileIterator LazyPrefixWhileSequence
LazyRandomAccessCollection LazySequence LazySequenceProtocol LosslessStringConvertible MainActor
ManagedBuffer ManagedBufferPointer MemoryLayout Mirror MirrorPath MutableBidirectionalSlice
MutableCollection MutableIndexable MutableRandomAccessSlice MutableRangeReplaceableBidirectionalSlice
MutableRangeReplaceableRandomAccessSlice MutableRangeReplaceableSlice MutableRawSpan MutableRef
MutableSlice MutableSpan Never NilLiteralConvertible Numeric ObjectIdentifier OpaquePointer OptionSet
Optional OutputRawSpan OutputSpan PartialAsyncTask PartialKeyPath PartialRangeFrom PartialRangeThrough
PartialRangeUpTo PlaygroundQuickLook PrefixSequence RandomAccessCollection RandomAccessIndexable
RandomAccessSlice RandomNumberGenerator Range RangeExpression RangeReplaceableBidirectionalSlice
RangeReplaceableCollection RangeReplaceableIndexable RangeReplaceableRandomAccessSlice
RangeReplaceableSlice RangeSet RawRepresentable RawSpan Ref ReferenceWritableKeyPath Regex RegexComponent
RegexRepetitionBehavior RegexSemanticLevel RegexWordBoundaryKind Repeated Result ReversedCollection
ReversedIndex ReversedRandomAccessCollection SIMD SIMD16 SIMD2 SIMD3 SIMD32 SIMD4 SIMD64 SIMD8 SIMDMask
SIMDScalar SIMDStorage Sendable SendableMetatype Sequence SerialExecutor Set SetAlgebra SetIndex
SetIterator SignedInteger SignedNumeric SingleValueDecodingContainer SingleValueEncodingContainer Slice
Span StaticBigInt StaticString StrideThrough StrideThroughIterator StrideTo StrideToIterator Strideable
String StringInterpolationConvertible StringInterpolationProtocol StringLiteralConvertible
StringLiteralType StringProtocol Substring SuspendingClock SystemRandomNumberGenerator Task TaskExecutor
TaskGroup TaskLocal TaskPriority TextOutputStream TextOutputStreamable ThrowingDiscardingTaskGroup
ThrowingTaskGroup UInt UInt128 UInt16 UInt32 UInt64 UInt8 UTF16 UTF32 UTF8 UTF8Span UnboundedRange
UnboundedRange_ UnfoldFirstSequence UnfoldSequence Unicode UnicodeCodec UnicodeDecodingResult
UnicodeScalar UnicodeScalarLiteralConvertible UnicodeScalarType UniqueArray UniqueBox
UnkeyedDecodingContainer UnkeyedEncodingContainer Unmanaged UnownedJob UnownedSerialExecutor
UnownedTaskExecutor UnsafeBufferPointer UnsafeBufferPointerIterator UnsafeConcurrentValue
UnsafeContinuation UnsafeCurrentTask UnsafeMutableBufferPointer UnsafeMutablePointer
UnsafeMutableRawBufferPointer UnsafeMutableRawBufferPointerIterator UnsafeMutableRawPointer UnsafePointer
UnsafeRawBufferPointer UnsafeRawBufferPointerIterator UnsafeRawPointer UnsafeSendable
UnsafeThrowingContinuation UnsignedInteger Void WritableKeyPath Zip2Iterator Zip2Sequence abs all any
assert assertionFailure async asyncDetached bitCast column debugPrint detach dsohandle dump error
exchange extendLifetime externalMacro extractIsolation fatalError file fileID filePath function getVaList
globalConcurrentExecutor isKnownUniquelyReferenced isolation line max min numericCast pointwiseMax
pointwiseMin precondition preconditionFailure print readLine repeatElement sequence stride swap transcode
type unsafeBitCast unsafeDowncast warning withCheckedContinuation withCheckedThrowingContinuation
withContinuation withDiscardingTaskGroup withExtendedLifetime withTaskCancellationHandler
withTaskCancellationShield withTaskExecutorPreference withTaskGroup withTaskPriorityEscalationHandler
withTemporaryAllocation withThrowingDiscardingTaskGroup withThrowingTaskGroup withUnsafeBytes
withUnsafeContinuation withUnsafeCurrentTask withUnsafeMutableBytes withUnsafeMutablePointer
withUnsafePointer withUnsafeTemporaryAllocation withUnsafeThrowingContinuation withVaList
withoutActuallyEscaping zip
""".split())


import re

TYPE_KINDS = {'class', 'struct', 'enum', 'actor', 'protocol', 'extension'}
WRAPPERS = ('try_expression', 'await_expression', 'postfix_expression', 'parenthesized_expression', 'force_unwrap_expression')
EXTERNAL_TYPES = set('String Int Double Float Bool Array Dictionary Set Optional Character Substring Data URL Date UUID'.split())


def nodes(root):
    pending=[root] if root is not None else []
    while pending:
        node=pending.pop();yield node;pending.extend(reversed(node.named_children))


def clean(node):
    return txt(node).strip('`')


def named(node,kinds):
    return next((clean(n) for n in node.children_by_field_name('name') if n.type in kinds),'')


def flags(node):
    group=next((n for n in node.named_children if n.type=='modifiers'),None)
    return {txt(n) for n in group.named_children} if group is not None else set()


def access_of(mods):
    return next((v for v in ('private','fileprivate','internal','public','open','package') if v in mods),'internal')


def type_text(node):
    """A written type without sugar: `Repo`, `[Item]` -> `[Item]`, `Item?` -> `Item`, `Foo<Bar>` -> `Foo<Bar>`."""
    if node is None:return ''
    kind=node.type
    if kind in ('optional_type','implicitly_unwrapped_type'):
        inner=node.child_by_field_name('wrapped') or next(iter(node.named_children),None)
        return type_text(inner)
    if kind=='array_type':
        inner=node.child_by_field_name('element') or node.child_by_field_name('name') or next(iter(node.named_children),None)
        return '['+type_text(inner)+']'
    if kind=='user_type':
        parts=[]
        for child in node.named_children:
            if child.type=='type_identifier':parts.append(clean(child))
            elif child.type=='type_arguments' and parts:parts[-1]+='<'+','.join(type_text(a) for a in child.named_children)+'>'
        return '.'.join(parts)
    if kind=='type_identifier':return clean(node)
    if kind=='tuple_type':   # (any P)? : one parenthesised element
        items=[n for n in node.named_children if n.type=='tuple_type_item']
        if len(items)==1:
            inner=items[0].child_by_field_name('element') or next(iter(items[0].named_children),None)
            return type_text(inner)
        return ''
    if kind in ('existential_type','opaque_type'):   # any P, some P
        return type_text(next((n for n in node.named_children if n.type in ('user_type','optional_type','array_type')),None))
    if kind in ('type_annotation',):return type_text(node.child_by_field_name('name') or next(iter(node.named_children),None))
    return ''


def unwrap(node):
    while node is not None and node.type in WRAPPERS:
        inner=node.child_by_field_name('expr') or node.child_by_field_name('target')
        inner=inner or next((n for n in node.named_children if n.type not in ('try_operator','await_operator','bang')),None)
        if inner is None or inner==node:break
        node=inner
    return node


def labels(call):
    """(argument labels, trailing closures) of a call_expression: `save(1, to: x) { }` -> (['_','to'], 1)."""
    suffix=next((n for n in call.named_children if n.type in ('call_suffix','constructor_suffix')),None)
    out,trailing=[],0
    if suffix is None:return out,trailing
    for part in suffix.named_children:
        if part.type=='value_arguments':
            for argument in part.named_children:
                if argument.type!='value_argument':continue
                label=argument.child_by_field_name('name')
                out.append(clean(next((n for n in nodes(label) if n.type=='simple_identifier'),label)) if label is not None else '_')
        elif part.type=='lambda_literal':trailing+=1
    return out,trailing


def expr(node):
    """A JSON-able description of an expression, typed at resolve time."""
    node=unwrap(node)
    if node is None:return ['?']
    kind=node.type
    if kind=='simple_identifier':return ['n',clean(node)]
    if kind=='self_expression':return ['self']
    if kind=='super_expression':return ['super']
    if kind=='navigation_expression':
        # The pinned grammar reads `a.b() + c.d()` as `(a.b() + c).d()`: the receiver is the right operand.
        target=tail(node.child_by_field_name('target'));suffix=node.child_by_field_name('suffix')
        member=suffix.child_by_field_name('suffix') if suffix is not None else None
        if member is None or member.type!='simple_identifier':return ['?']
        if target is None:return ['?']   # .member: the type comes from the context
        return ['f',expr(target),clean(member)]
    if kind=='call_expression':
        callee=unwrap(tail(next((n for n in node.named_children if n.type!='call_suffix'),None)))
        names,trailing=labels(node)
        if callee is not None and callee.type=='simple_identifier':return ['c',None,clean(callee),names,trailing]
        if callee is not None and callee.type=='navigation_expression':
            spec=expr(callee)
            if spec[0]=='f':return ['c',spec[1],spec[2],names,trailing]
        return ['?']
    if kind=='constructor_expression':   # Protected<[Int]>([]): a generic type's initializer
        built=type_text(node.child_by_field_name('constructed_type')).split('<')[0]
        names,trailing=labels(node)
        return ['c',None,built,names,trailing] if built else ['?']
    if kind=='as_expression':
        target=next((n for n in node.named_children if n.type in ('user_type','optional_type','array_type')),None)
        return ['cast',type_text(target)] if target is not None else ['?']
    if kind in ('line_string_literal','multi_line_string_literal'):return ['lit','String']
    if kind=='integer_literal':return ['lit','Int']
    if kind=='real_literal':return ['lit','Double']
    if kind=='boolean_literal':return ['lit','Bool']
    if kind=='nil_coalescing_expression':
        return expr(node.child_by_field_name('value') or next(iter(node.named_children),None))
    if kind=='array_literal':
        elements=[n for n in node.named_children]
        return ['array',expr(elements[0])] if elements else ['?']
    return ['?']


def block_end(node):
    current=node.parent
    while current is not None and current.type not in ('statements','function_body','lambda_literal','for_statement','class_body',
                                                       'if_statement','guard_statement','while_statement','do_statement'):
        current=current.parent
    if current is not None and current.type=='guard_statement':
        current=current.parent   # guard let binds for the rest of the enclosing block
    return current.end_point[0]+1 if current is not None else 10**9   # top-level code: to the end of the file


def locals_of(root,first,last):
    """[name, kind, value, first line, last line]: t=declared type, e=initializer, unwrap=if/guard let, each=for-in, ?=unknown."""
    out=[]
    def add(name_node,kind,value,until):
        if name_node is not None:out.append([clean(name_node),kind,value,name_node.start_point[0]+1,until])
    for node in nodes(root):
        kind=node.type
        if kind in ('class_declaration','protocol_declaration','function_declaration') and node!=root:continue
        if kind=='property_declaration' and node.parent is not None and node.parent.type!='class_body':
            pattern=node.child_by_field_name('name')
            bound=pattern.child_by_field_name('bound_identifier') if pattern is not None else None
            annotation=next((n for n in node.named_children if n.type=='type_annotation'),None)
            value=node.child_by_field_name('value')
            if bound is None and pattern is not None:   # let (a, b) = ...: the names exist, their types are not read
                for name in (n for n in nodes(pattern) if n.type=='simple_identifier'):add(name,'?','',block_end(node))
            elif annotation is not None:add(bound,'t',type_text(annotation),block_end(node))
            elif value is not None:add(bound,'e',expr(value),block_end(node))
            else:add(bound,'?','',block_end(node))
        elif kind in ('if_statement','guard_statement','while_statement'):
            children=node.children
            for index,child in enumerate(children):
                if child.type=='bound_identifier' or (child.type=='simple_identifier' and node.field_name_for_child(index)=='bound_identifier'):
                    value=next((children[j] for j in range(index+1,len(children)) if node.field_name_for_child(j)=='condition'),None)
                    add(child,'unwrap' if value is not None else '?',expr(value) if value is not None else '',
                        node.end_point[0]+1 if kind!='guard_statement' else block_end(node))
        elif kind=='for_statement':
            item=node.child_by_field_name('item')
            bound=item.child_by_field_name('bound_identifier') if item is not None else None
            add(bound,'each',expr(node.child_by_field_name('collection')),node.end_point[0]+1)
        elif kind=='lambda_parameter':
            name=node.child_by_field_name('name')
            annotation=next((n for n in node.named_children if n.type in ('user_type','optional_type','array_type')),None)
            lam=node.parent.parent.parent if node.parent is not None and node.parent.parent is not None else None
            site=closure_site(lam) if annotation is None and lam is not None and lam.type=='lambda_literal' else None
            if name is not None:   # a closure parameter is in scope from its own column: `state.write { state in ... }`
                position=[c for c in node.parent.named_children if c.type=='lambda_parameter'].index(node)
                out.append([clean(name),'t' if annotation is not None else ('closure' if site else '?'),
                            type_text(annotation) if annotation is not None else (site+[position] if site else ''),
                            name.start_point[0]+1+name.start_point[1]/100000,
                            node.parent.parent.end_point[0]+1 if node.parent is not None and node.parent.parent is not None else last])
        elif kind=='lambda_literal' and node.child_by_field_name('type') is None:
            site=closure_site(node)   # { $0.request(...) }: the implicit parameters take the passed-to function's types
            if site:
                for position in range(4):
                    out.append(['$%d'%position,'closure',site+[position],node.start_point[0]+1+node.start_point[1]/100000,
                                node.end_point[0]+1])
        elif kind=='catch_block':
            out.append(['error','?','',node.start_point[0]+1,node.end_point[0]+1])
    return out


def parameters_of(node):
    out=[]
    for parameter in (n for n in node.named_children if n.type=='parameter'):
        external=parameter.child_by_field_name('external_name')
        internal=parameter.child_by_field_name('name')
        label=clean(external) if external is not None else clean(internal) if internal is not None else '_'
        written=next((n for n in parameter.named_children if n.type in ('user_type','optional_type','array_type','function_type','dictionary_type','tuple_type','attributed_type','existential_type','opaque_type')),None)
        if written is not None and written.type=='attributed_type':   # @escaping T: the attribute marks a closure
            inner=next((n for n in written.named_children if n.type in ('user_type','function_type','optional_type')),None)
            written=inner if inner is not None and inner.type=='function_type' else written
        variadic=any(c.type=='...' or txt(c)=='...' for c in parameter.children)
        written_text=type_text(written) or (' '.join(txt(written).split()) if written is not None and written.type=='function_type' else '')
        out.append(dict(label=label,name=clean(internal) if internal is not None else label,type=written_text,
                        function=written is not None and written.type in ('function_type','attributed_type'),variadic=variadic))
    defaults=node.children_by_field_name('default_value')
    # A default value follows its parameter: mark the parameter just before each default.
    for default in defaults:
        before=[p for p in (n for n in node.named_children if n.type=='parameter') if p.end_byte<=default.start_byte]
        if before:
            index=[n for n in node.named_children if n.type=='parameter'].index(before[-1])
            out[index]['default']=True
    return out


HIDDEN = [
    (re.compile(rb'@unchecked\b'), None),                                   # class C: @unchecked Sendable
    (re.compile(rb'\b(?:nonisolated|isolated)\s*\(\s*unsafe\s*\)'), None),  # nonisolated(unsafe) var x
    (re.compile(rb'(?<=[:(,<\[=>]\s)any(?=\s+[A-Z])|(?<=[:(,<\[])any(?=\s+[A-Z])'), None),  # any Error
    (re.compile(rb'(?:(?<=[(:,=]\s)|(?<=[(:,=]))\(\)(?!\s*(?:->|async|throws|rethrows))'), b'0 '),  # .success(()), value: ()
    (re.compile(rb'(?m)^[ \t]*#(?:if|elseif|else|endif|error|warning)\b[^\n]*'), None),   # #if inside a type: both branches are read
    (re.compile(rb'\b(?:consuming|borrowing|sending)(?=\s+[A-Z(\[])'), None),  # parameter ownership modifiers
    (re.compile(rb'\bthrows\s*\(\s*[A-Za-z_][\w.]*\s*\)'), b'throws'),       # typed throws(E)
]


def prepare(src):
    """The source the pinned grammar reads: forms it lacks are blanked with every byte in place (`@unchecked`, `any`,
    `nonisolated(unsafe)`, `()` as a value, `consuming`, `throws(E)`, and `#if` lines, which it rejects inside a
    type: the branches of a condition are then all read). Used only when it makes the whole file readable."""
    data=bytearray(src);changed=False
    for pattern,replacement in HIDDEN:
        for m in pattern.finditer(src):
            width=m.end()-m.start()
            filler=(replacement or b'')+b' '*width
            data[m.start():m.end()]=filler[:width]
            changed=True
    return (bytes(data),()) if changed else (None,())


def readable(root):
    return not root.has_error


def tail(node):
    while node is not None and node.type in BINARY:
        node=node.child_by_field_name('rhs')
    return node


def head(node):
    """(name, receiver) of a function value: `leaf` -> ('leaf',''), `Item.save` -> ('save','Item')."""
    node=tail(node)
    if node is None:return '',''
    if node.type=='simple_identifier':return clean(node),''
    if node.type=='navigation_expression':
        target=tail(node.child_by_field_name('target'));suffix=node.child_by_field_name('suffix')
        member=suffix.child_by_field_name('suffix') if suffix is not None else None
        if target is not None and target.type=='simple_identifier' and member is not None and member.type=='simple_identifier':
            return clean(member),clean(target)
    return '',''


def generics(node):
    group=next((n for n in node.named_children if n.type=='type_parameters'),None)
    return [named(p,{'type_identifier','simple_identifier'}) or txt(next(iter(p.named_children),p)) for p in group.named_children if p.type=='type_parameter'] if group is not None else []


def handle_call(ex,node,owner,class_id=None):
    callee=unwrap(tail(next((n for n in node.named_children if n.type not in ('call_suffix','constructor_suffix')),None)))
    suffix_node=next((n for n in node.named_children if n.type=='call_suffix'),None)
    values=next((n for n in suffix_node.named_children if n.type=='value_arguments'),None) if suffix_node is not None else None
    if values is not None and any(n.children_by_field_name('reference_specifier') for n in values.named_children):
        name,receiver=head(callee)   # leaf(_:), Item.save(value:): a function value selected by its labels
        if name:ex.references.append(dict(owner=owner,name=name,receiver=receiver,kind='swift.function_value',line=node.start_point[0]+1))
        return callee
    name,receiver,names,trailing,at=call_parts(node,callee)
    payload=json.dumps([receiver,names,trailing,at.start_point[1]],separators=(',',':'))
    ex.calls.append(dict(caller=owner,name=name or '<indirect>',recv='swift_call '+payload,
        recv_name='.'.join(_names(receiver)) if receiver else '',line=at.start_point[0]+1,column_bytes=at.start_point[1],
        nargs=len(names)+trailing,splat=0,dynamic=int(not name),end=(node.end_point[0]+1,node.end_point[1])))
    return callee


def call_parts(node,callee=None):
    """(name, receiver spec, argument labels, trailing closures, node the call sits on) of a call."""
    if callee is None:
        callee=unwrap(tail(next((n for n in node.named_children if n.type not in ('call_suffix','constructor_suffix')),None)))
    names,trailing=labels(node)
    name,receiver,at='',None,node
    if node.type=='constructor_expression':
        built=node.child_by_field_name('constructed_type')
        name=type_text(built).split('<')[0].split('.')[-1];at=built if built is not None else node
    elif callee is not None and callee.type=='simple_identifier':
        name,at=clean(callee),callee
    elif callee is not None and callee.type=='navigation_expression':
        spec=expr(callee)
        if spec[0]=='f':
            name,receiver=spec[2],spec[1]
            suffix=callee.child_by_field_name('suffix')
            at=suffix.child_by_field_name('suffix') if suffix is not None else callee
        elif callee.child_by_field_name('target') is None:
            suffix=callee.child_by_field_name('suffix');member=suffix.child_by_field_name('suffix') if suffix is not None else None
            if member is not None:name,receiver,at=clean(member),['implicit'],member
    return name,receiver,names,trailing,at


def closure_site(lam):
    """Where a closure is passed: [call name, receiver, labels, trailing, line, column, slot], slot ['t', k, count] for
    the k-th trailing closure or ['a', i] for the i-th argument; None when it is not an argument of a call."""
    parent=lam.parent
    if parent is None:return None
    if parent.type=='call_suffix':
        call=parent.parent
        lambdas=[c for c in parent.named_children if c.type=='lambda_literal']
        slot=['t',lambdas.index(lam),len(lambdas)]
    elif parent.type=='value_argument' and parent.parent is not None and parent.parent.parent is not None \
            and parent.parent.parent.type=='call_suffix':
        call=parent.parent.parent.parent
        slot=['a',[c for c in parent.parent.named_children if c.type=='value_argument'].index(parent)]
    else:return None
    if call is None or call.type!='call_expression':return None
    name,receiver,names,trailing,at=call_parts(call)
    if not name:return None
    return [name,receiver,names,trailing,at.start_point[0]+1,at.start_point[1],slot]


def _names(spec):
    if not spec or spec[0]=='?':return ['?']
    if spec[0]=='n':return [spec[1]]
    if spec[0] in ('self','super','implicit'):return [spec[0] if spec[0]!='implicit' else '']
    if spec[0]=='f':return _names(spec[1])+[spec[2]]
    if spec[0]=='c':return (_names(spec[1]) if spec[1] else [])+[spec[2]+'()']
    return ['?']


def extract(ex,root):
    module=ex.add_sym('<module>','module',None,root,sig='')
    def observe(owner,kind,node,value):
        ex.observations.append(dict(owner=owner,kind='swift.'+kind,callee='',line=node.start_point[0]+1,
            value=json.dumps(value,sort_keys=True),value_kind='json'))
    imports=[]
    for node in root.named_children:
        if node.type=='import_declaration':
            name=txt(node).partition('import')[2].strip()
            imports.append(name);ex.imports.append((name,'',node.start_point[0]+1))
    observe(module,'file',root,dict(excluded=bool(root.has_error),imports=imports))
    module_scope=[]

    def visit(node,owner,type_owner):
        kind=node.type
        if kind in ('class_declaration','protocol_declaration'):
            declared=txt(node.child_by_field_name('declaration_kind')) or ('protocol' if kind=='protocol_declaration' else 'class')
            name_node=node.child_by_field_name('name')
            source_name=type_text(name_node) if name_node is not None and name_node.type=='user_type' else clean(name_node) if name_node is not None else ''
            source_name=source_name.split('<')[0]
            name=source_name if declared!='extension' else '<extension '+source_name+'@'+str(node.start_point[0]+1)+'>'
            sid=ex.add_sym(name,'interface' if declared=='protocol' else 'enum' if declared=='enum' else 'class',owner,node)
            mods=flags(node)
            inherits=[type_text(n.child_by_field_name('inherits_from')) for n in node.named_children if n.type=='inheritance_specifier']
            body=node.child_by_field_name('body')
            properties=[]
            for member in (body.named_children if body is not None else []):
                if member.type=='property_declaration':
                    pattern=member.child_by_field_name('name')
                    bound=pattern.child_by_field_name('bound_identifier') if pattern is not None else None
                    if bound is None:continue
                    annotation=next((n for n in member.named_children if n.type=='type_annotation'),None)
                    value=member.child_by_field_name('value')
                    static=bool({'static','class'} & {txt(m) for m in nodes(next((n for n in member.named_children if n.type=='modifiers'),None))}) if any(n.type=='modifiers' for n in member.named_children) else False
                    properties.append([clean(bound),type_text(annotation) if annotation is not None else '',expr(value) if value is not None and annotation is None else None,static])
                elif member.type=='enum_entry':
                    for case in member.children_by_field_name('name'):
                        properties.append([clean(case),source_name,None,True])
            observe(sid,'symbol',node,dict(role='extension' if declared=='extension' else 'type',name=source_name,kind=declared,
                access=access_of(mods),final='final' in mods or declared in ('struct','enum'),inherits=inherits,properties=properties,
                nested=ex.syms[owner]['kind']!='module',generics=generics(node)))
            for member in (body.named_children if body is not None else []):visit(member,sid,sid)
            return
        if kind in ('function_declaration','init_declaration','protocol_function_declaration','deinit_declaration','subscript_declaration'):
            if kind=='init_declaration':name='init'
            elif kind=='deinit_declaration':name='deinit'
            elif kind=='subscript_declaration':name='subscript'
            else:name=named(node,{'simple_identifier'}) or txt(node.child_by_field_name('name'))
            mods=flags(node)
            keyword=next((i for i,c in enumerate(node.children) if c.type=='func'),0)
            if any(txt(c) in ('class','static') for c in node.children[:keyword]):mods|={'static'}   # class func
            parameters=parameters_of(node)
            returns=[n for n in node.children_by_field_name('name') if n.type in ('user_type','optional_type','array_type')]
            sid=ex.add_sym(name,'method' if type_owner is not None else 'function',owner,node,
                           pmin=sum(1 for p in parameters if not p.get('default') and not p['variadic']),pmax=None if any(p['variadic'] for p in parameters) else len(parameters))
            body=node.child_by_field_name('body')
            observe(sid,'symbol',node,dict(role='init' if kind=='init_declaration' else 'function',name=name,access=access_of(mods),
                static=bool({'static','class'} & mods),override='override' in mods,final='final' in mods,body=body is not None,
                params=[[p['label'],bool(p.get('default')),p['variadic'],p['function'],p['type']] for p in parameters],
                returns=type_text(returns[-1]) if returns else '',top=type_owner is None,generics=generics(node),
                failable=kind=='init_declaration' and any(txt(c) in ('?','!') for c in node.children[:4])))
            first,last=node.start_point[0]+1,node.end_point[0]+1
            entries=[[p['name'],'t' if p['type'] else '?',p['type'],first,last] for p in parameters]
            if body is not None:entries+=locals_of(body,first,last)
            observe(sid,'scope',node,dict(locals=entries))
            if body is not None:walk(body,sid,type_owner)
            else:   # a subscript's or computed accessor's getter and setter
                for child in node.named_children:
                    if child.type in ('computed_property','computed_getter','computed_setter','statements'):walk(child,sid,type_owner)
            for default in node.children_by_field_name('default_value'):walk(_Wrap(default),sid,type_owner)
            return
        if kind=='typealias_declaration':
            name=named(node,{'type_identifier','simple_identifier'})
            target=[n for n in node.named_children if n.type in ('user_type','optional_type','array_type')]
            target=target[-1] if target else None
            if name:
                sid=ex.add_sym(name,'variable',owner,node)
                observe(sid,'symbol',node,dict(role='alias',name=name,target=type_text(target) if target is not None else '',top=ex.syms[owner]['kind']=='module'))
            return
        if kind=='property_declaration' and ex.syms[owner]['kind'] in ('module','class','enum','interface'):
            for pattern in node.children_by_field_name('name'):
                for bound in (n for n in nodes(pattern) if n.type=='simple_identifier' and n.parent is not None and n.parent.type=='pattern'):
                    ex.add_sym(clean(bound),'variable',owner,node)
        walk(node,owner,type_owner)

    heads=set()
    def reference(owner,node):
        if (node.start_byte,node.end_byte) in heads:return
        name,receiver=head(node)
        if name:ex.references.append(dict(owner=owner,name=name,receiver=receiver,kind='swift.function_value',line=node.start_point[0]+1))

    def walk(node,owner,type_owner):
        for child in node.named_children:
            if child.type in ('class_declaration','protocol_declaration','function_declaration','init_declaration','typealias_declaration'):
                visit(child,owner,type_owner if child.type not in ('class_declaration','protocol_declaration') else None)
                continue
            if child.type in ('call_expression','constructor_expression'):
                callee=handle_call(ex,child,owner)
                if callee is not None:heads.add((callee.start_byte,callee.end_byte))
            # A function used as a value (`let f = leaf`, `apply(leaf)`, `[leaf]`) is a reference, not a call.
            value=any(child in node.children_by_field_name(field) for field in ('value','result','lhs','rhs','element')) or node.type=='statements'
            if value and child.type in ('simple_identifier','navigation_expression'):reference(owner,child)
            walk(child,owner,type_owner)

    for node in root.named_children:
        if node.type not in ('class_declaration','protocol_declaration','function_declaration','init_declaration','import_declaration','typealias_declaration'):
            # Top-level code (a main.swift): its variables and closure parameters shadow globals there.
            module_scope.extend(locals_of(node,node.start_point[0]+1,node.end_point[0]+1) if node.type!='property_declaration'
                                else locals_of(_Wrap(node),node.start_point[0]+1,node.end_point[0]+1))
        if node.type in ('class_declaration','protocol_declaration','function_declaration','property_declaration','init_declaration','typealias_declaration'):
            visit(node,module,None)
        elif node.type!='import_declaration':
            walk(_Wrap(node),module,None)
    observe(module,'scope',root,dict(locals=module_scope))
    return ex


class _Wrap:
    """A one-child container, so a top-level statement is walked (and its own call recorded) like a block's child."""
    def __init__(self,node):self.named_children=[node];self.type='statements';self.node=node
    def children_by_field_name(self,name):return []


def module_of(path):
    """Swift module of a file: SwiftPM `Sources/<Target>` or `Tests/<Target>`, else the first folder (an Xcode target)."""
    parts=path.split('/')
    for index,part in enumerate(parts[:-1]):
        if part in ('Sources','Tests') and index+1<len(parts)-1:return '/'.join(parts[:index+2])
    return parts[0] if len(parts)>1 else ''


class SwiftFiles:
    def __init__(self,db):
        self.files,self.facts,self.scopes={},{},defaultdict(list)
        for fid,owner,kind,value in db.execute("SELECT file_id,owner_id,kind,value FROM observations WHERE kind IN ('swift.file','swift.symbol','swift.scope')"):
            fact=json.loads(value)
            if kind=='swift.file':self.files[fid]=fact
            elif kind=='swift.symbol':self.facts[owner]=fact
            else:self.scopes[owner].extend(fact.get('locals',[]))
        self.paths=dict(db.execute("SELECT id,path FROM files WHERE lang='swift'"))
        self.symbols={sid:(fid,parent) for sid,fid,parent in db.execute("SELECT s.id,s.file_id,s.parent_id FROM symbols s JOIN files f ON f.id=s.file_id WHERE f.lang='swift'")}
        self.types=defaultdict(list);self.extensions=defaultdict(list);self.members=defaultdict(list);self.globals=defaultdict(list)
        self.aliases=defaultdict(list)
        for sid,fact in self.facts.items():
            fid,parent=self.symbols[sid]
            if fact['role']=='type':self.types[fact['name']].append(sid)
            elif fact['role']=='alias':self.aliases[fact['name']].append(fact.get('target',''))
            elif fact['role']=='extension':self.extensions[fact['name']].append(sid)
            elif fact.get('top'):self.globals[fact['name']].append(sid)
            else:self.members[parent,fact['name']].append(sid)
        self.cache={};self.children=None

    def module(self,sid):return module_of(self.paths[self.symbols[sid][0]])

    def type_named(self,text,fid,context=None):
        """A project type from written text, in the caller's module first; nested names through their parent."""
        base=text.split('<')[0].strip()
        if not base or base.startswith('['):return None
        scope=context
        while scope is not None and scope in self.symbols:   # a generic parameter hides a type of that name
            if base.split('.')[0] in self.facts.get(scope,{}).get('generics',[]):return None
            scope=self.symbols[scope][1]
        if base in self.aliases and base not in self.types:
            targets=set(self.aliases[base])
            return self.type_named(targets.pop(),fid) if len(targets)==1 and targets!={base} else None
        if base=='Self' and context is not None:
            current=self.type_of(context);return current if isinstance(current,int) else None
        parts=base.split('.')
        # A nested type is visible by its simple name inside its parent.
        if len(parts)==1 and context is not None:
            scope=self.type_of(context)
            scope=scope if isinstance(scope,int) else None
            while scope is not None:
                nested=[c for c in self.nested_types(scope) if self.facts[c]['name']==parts[0]]
                if nested:return nested[0]
                parent=self.symbols[scope][1]
                scope=parent if parent in self.facts and self.facts[parent]['role']=='type' else None
        found=[sid for sid in self.types[parts[0]] if not self.facts[sid]['nested']]
        if not found:return None
        mine=module_of(self.paths[fid])
        same=[sid for sid in found if self.module(sid)==mine]
        chosen=same if same else found
        if len(chosen)!=1:return None
        current=chosen[0]
        for part in parts[1:]:
            nested=[c for c in self.nested_types(current) if self.facts[c]['name']==part]
            if len(nested)!=1:return None
            current=nested[0]
        return current

    def nested_types(self,sid):
        if self.children is None:
            self.children=defaultdict(list)
            for other,fact in self.facts.items():
                if fact['role']=='type':self.children[self.symbols[other][1]].append(other)
            for name,extensions in self.extensions.items():
                for extension in extensions:
                    for target in self.types.get(name,[]):
                        self.children[target].extend(c for c in list(self.children.get(extension,[])))
        return self.children.get(sid,[])

    def type_of(self,owner):
        """The type whose members `self` sees inside owner (an extension sees the type it extends)."""
        while owner is not None and owner in self.symbols:
            fact=self.facts.get(owner,{})
            if fact.get('role')=='type':return owner
            if fact.get('role')=='extension':
                fid=self.symbols[owner][0]
                found=self.type_named(fact['name'],fid)
                # An extension of an outside type (String, Error, DispatchQueue): its members are the project's part.
                return found if found is not None else 'ext:'+fact['name'].split('<')[0]
            owner=self.symbols[owner][1]
        return None

    def qualified(self,sid):
        names=[self.facts[sid]['name']]
        parent=self.symbols[sid][1]
        while parent in self.facts and self.facts[parent]['role'] in ('type','extension'):
            names.append(self.facts[parent]['name']);parent=self.symbols[parent][1]
        return '.'.join(reversed(names))

    def bodies(self,sid):
        """The type and its extensions in the project (`extension A.B` too)."""
        key=('bodies',sid)
        if key in self.cache:return self.cache[key]
        self.cache[key]=[sid]
        out=[sid]
        names=[self.facts[sid]['name'],self.qualified(sid)]
        names+=[alias for alias,targets in self.aliases.items() if self.facts[sid]['name'] in {t.split('<')[0] for t in targets}]
        for name in dict.fromkeys(names):
            for extension in self.extensions.get(name,[]):
                if '.' in name or not self.facts[sid]['nested']:
                    out.append(extension)
        out=list(dict.fromkeys(out))
        self.cache[key]=out
        return out

    def outside_members(self,base,name):
        """Members the project adds to an outside type or protocol by extension (`extension String`, `extension Error`)."""
        return [m for extension in self.extensions.get(base,[]) for m in self.members[extension,name]]

    def supertypes(self,sid):
        key=('supers',sid)
        if key in self.cache:return self.cache[key]
        out=[];complete=True
        fid=self.symbols[sid][0]
        for body in self.bodies(sid):
            for text in self.facts[body].get('inherits',[]):
                found=self.type_named(text,self.symbols[body][0],body)
                if found is None:
                    base=text.split('<')[0]
                    if base not in STDLIB_NAMES:complete=False
                elif found!=sid:out.append(found)
        self.cache[key]=(out,complete)
        return out,complete

    def lookup(self,sid,name,seen=None):
        """Members named name of a type: own, extensions, superclasses and protocols (with their extensions);
        and whether the hierarchy is fully in the project."""
        seen=seen if seen is not None else set()
        if sid in seen:return [],True
        seen.add(sid)
        found=[]
        for body in self.bodies(sid):
            found.extend(self.members[body,name])
        supers,complete=self.supertypes(sid)
        for body in self.bodies(sid):
            for text in self.facts[body].get('inherits',[]):
                if self.type_named(text,self.symbols[body][0],body) is None:
                    found.extend(self.outside_members(text.split('<')[0],name))
        for parent in supers:
            more,whole=self.lookup(parent,name,seen)
            complete=complete and whole
            own={self.signature(m) for m in found}
            found.extend(m for m in more if self.signature(m) not in own or self.facts[self.symbols[m][1]].get('kind')=='protocol' and False)
        return found,complete

    def signature(self,sid):
        fact=self.facts[sid]
        return (fact['name'],tuple(p[0] for p in fact.get('params',[])))

    def accepts(self,sid,names,trailing):
        """Do the call's argument labels fit the declaration's parameters (defaults, variadics, trailing closures)?"""
        fact=self.facts[sid]
        if fact.get('role') not in ('function','init'):return False
        params=fact.get('params',[])
        index=0
        for label in names:
            while index<len(params) and params[index][0]!=label and (params[index][1] or (params[index][2] and index>0 and params[index-1][2])):
                index+=1
            if index>=len(params):
                # extra unlabelled values for a variadic parameter
                if label=='_' and params and params[-1][2]:continue
                return False
            if params[index][0]!=label:
                if params[index][2] and label=='_' and index>0 and params[index-1][0]==params[index][0]:pass
                return False
            index+=1 if not params[index][2] else 1
        remaining=params[index:]
        if trailing:
            # A trailing closure fills a closure parameter; a parameter typed with an alias (`Validation`) may be one.
            closures=[p for p in remaining if p[3] or self.maybe_closure(p[4])]
            if len(closures)<trailing:return False
            taken=closures[-trailing:]
            remaining=[p for p in remaining if p not in taken]
        return all(p[1] or p[2] for p in remaining)

    def exact(self,sid,names,trailing):
        """Every parameter is passed: on an outside type, a member the project adds is the binding only then, since the
        type's own overloads (`init()` of `OperationQueue`) win over one that needs defaults."""
        return len(self.facts[sid].get('params',[]))==len(names)+trailing

    def maybe_closure(self,text):
        if not text or text.startswith('['):return not text
        base=text.split('<')[0].split('.')[-1]
        if base in EXTERNAL_TYPES or base in STDLIB_NAMES:return False
        found=self.types.get(base,[])
        # A generic parameter (`Value`) may itself be a closure; only a top-level project type is surely not one.
        return not any(self.facts[sid]['kind'] in ('class','struct','enum','actor') and not self.facts[sid]['nested'] for sid in found)

    def choose(self,candidates,names,trailing):
        fitting=[sid for sid in candidates if self.accepts(sid,names,trailing)]
        return fitting

    # ------------------------------------------------------------- values
    def local(self,owner,name,line):
        hits=[e for e in self.scopes.get(owner,()) if e[0]==name and e[3]<=line<=e[4]+0.99999]
        if not hits:return None
        if len({(e[1],json.dumps(e[2])) for e in hits})>1:
            hits=[max(hits,key=lambda e:(e[3],-e[4]))]
        return hits[-1]

    def value(self,fid,owner,spec,line,depth=0):
        """('v', type sid or 'ext:Name' or None, sure) for a value, ('t', type sid) for a type name, or None."""
        if spec is None or depth>30:return None
        tag=spec[0]
        if tag=='self':
            current=self.type_of(owner)
            return ('v',current,True) if current is not None else None
        if tag=='super':
            current=self.type_of(owner)
            if not isinstance(current,int):return None
            supers,_=self.supertypes(current)
            classes=[s for s in supers if self.facts[s]['kind'] in ('class','actor')]
            return ('super',classes[0],True) if classes else None
        if tag=='n':return self.name_value(fid,owner,spec[1],line,depth)
        if tag=='lit':return ('v','ext:'+spec[1],True)
        if tag=='cast':
            found=self.type_named(spec[1],fid,owner)
            return ('v',found if found is not None else 'ext:'+spec[1].split('<')[0],True) if spec[1] else None
        if tag=='array':return ('v','ext:Array',True)
        if tag=='f':
            target=self.value(fid,owner,spec[1],line,depth+1)
            if target is None:return None
            if not isinstance(target[1],int):
                # NotificationCenter.default, Bundle.main: a static member of an outside type is usually of that type.
                if target[0]=='t' and target[1].startswith('ext:') and spec[2] in ('default','shared','main','current','standard','none','zero','empty','now'):
                    return ('v',target[1],target[2])
                return ('v','ext:?',target[2])   # a member of an outside type
            if target[0]=='t':
                nested=[c for c in self.nested_types(target[1]) if self.facts[c]['name']==spec[2]]
                if len(nested)==1:return ('t',nested[0],target[2])
                return self.property(target[1],spec[2],True,target[2])
            if target[0] in ('v','super') and isinstance(target[1],int):
                return self.property(target[1],spec[2],False,target[2])
            if target[0]=='v' and isinstance(target[1],str):return ('v','ext:?',target[2])
            return None
        if tag=='c':
            chosen,sure,receiver=self.invoke(fid,owner,spec[1],spec[2],spec[3],spec[4],line,depth+1)
            if len(chosen)!=1:
                if receiver is not None and isinstance(receiver,str):return ('v','ext:?',True)
                return None
            target=chosen[0];fact=self.facts[target]
            if fact['role']=='type':return ('v',target,sure)
            if fact['role']=='init':return ('v',self.type_of(target),sure)
            returns=fact.get('returns','')
            if not returns:return None
            if returns=='Self':return ('v',self.type_of(target),sure)
            found=self.type_named(returns,self.symbols[target][0],target)
            return ('v',found if found is not None else 'ext:'+returns.split('<')[0].strip('[]'),sure)
        return None

    def property(self,sid,name,static,sure):
        for body in self.bodies(sid):
            for prop,written,initial,is_static in self.facts[body].get('properties',[]):
                if prop!=name:continue
                fid=self.symbols[body][0]
                if written:
                    return ('v',self.written(written,fid,body),sure)
                if initial is not None:
                    value=self.value(fid,body,initial,0)
                    return ('v',value[1],sure and value[2]) if value and value[0]=='v' else None
                return None
        supers,_=self.supertypes(sid)
        for parent in supers:
            found=self.property(parent,name,static,sure)
            if found is not None:return found
        return None

    def name_value(self,fid,owner,name,line,depth):
        scope=owner
        while scope is not None and scope in self.symbols:
            entry=self.local(scope,name,line)
            if entry is not None:return self.local_value(fid,scope,entry,depth)
            fact=self.facts.get(scope,{})
            if fact.get('role') in ('type','extension'):break
            scope=self.symbols[scope][1]
        current=self.type_of(owner)
        if isinstance(current,int):
            found=self.property(current,name,False,True)
            if found is not None:return found
        found=self.type_named(name,fid,owner)
        if found is not None:return ('t',found,True)
        if name in self.globals:
            group=self.globals[name]
            if len(group)==1 and self.facts[group[0]]['role']!='function':return None
        if name[:1].isupper():return ('t','ext:'+name,True)
        return None

    def written(self,text,fid,context):
        """A value of a written type: a project type id, 'arr:<element text>' for an array, or 'ext:Name'."""
        if text.startswith('[') and text.endswith(']') and ':' not in text:return 'arr:'+text[1:-1]
        found=self.type_named(text,fid,context)
        return found if found is not None else 'ext:'+text.split('<')[0]

    def closure_value(self,fid,scope,entry,depth):
        """The type a closure parameter takes from the parameter of the function the closure is passed to."""
        name,receiver,names,trailing,line,column,slot,position=entry[2]
        chosen,sure,_=self.invoke(fid,scope,receiver,name,names,trailing,line+column/100000,depth+1)
        if len(chosen)!=1:return None
        params=self.facts[chosen[0]].get('params',[])
        if slot[0]=='t':
            closures=[p for p in params if p[3] or self.maybe_closure(p[4])][-slot[2]:]
            param=closures[slot[1]] if len(closures)==slot[2] else None
        else:
            label=names[slot[1]] if slot[1]<len(names) else None
            group=[p for p in params if p[0]==label] if label and label!='_' else \
                [p for p in params if p[0]=='_'][names[:slot[1]].count('_'):][:1]
            param=group[0] if len(group)==1 else None
        if param is None:return None
        text=param[4].strip()
        while text.startswith('@'):text=text.split(None,1)[1] if ' ' in text else ''
        if not text.startswith('('):return None
        depth_,parts,current=0,[],''
        for ch in text[1:]:
            if ch in '([<':depth_+=1
            elif ch in ')]>':
                if depth_==0:break
                depth_-=1
            if ch==',' and depth_==0:parts.append(current);current=''
            else:current+=ch
        parts.append(current)
        if position>=len(parts):return None
        part=parts[position].strip()
        if ':' in part and part.split(':')[0].replace('_','').strip().isidentifier():part=part.split(':',1)[1].strip()
        for word in ('inout ','any ','some ','__owned '):part=part.removeprefix(word)
        part=part.rstrip('?!').strip()
        base=part.split('<')[0]
        if not part or not base.replace('.','').isidentifier() or base in self.facts[chosen[0]].get('generics',[]):return None
        target=self.written(part,self.symbols[chosen[0]][0],chosen[0])
        return ('v',target,sure) if isinstance(target,int) else None

    def local_value(self,fid,scope,entry,depth):
        kind=entry[1]
        if kind=='closure':
            key=('closure',id(entry))
            if key not in self.cache:
                self.cache[key]=None
                self.cache[key]=self.closure_value(fid,scope,entry,depth)
            return self.cache[key]
        if kind=='t':
            return ('v',self.written(entry[2],fid,scope),True) if entry[2] else None
        if kind in ('e','unwrap'):
            key=('local',id(entry))
            if key in self.cache:return self.cache[key]
            self.cache[key]=None
            result=self.value(fid,scope,entry[2],entry[3],depth+1)
            result=result if result and result[0]=='v' else None
            self.cache[key]=result
            return result
        if kind=='each':
            collection=self.value(fid,scope,entry[2],entry[3],depth+1)
            if collection and collection[0]=='v' and isinstance(collection[1],str) and collection[1].startswith('arr:'):
                return ('v',self.written(collection[1][4:],fid,scope),collection[2])
            return None
        return None

    def invoke(self,fid,owner,receiver,name,names,trailing,line,depth=0):
        """([targets], sure, receiver type) for a call."""
        if receiver is None:
            if self.shadowed(owner,name,line):return [],False,None   # a closure held in a variable or parameter
            current=self.type_of(owner)
            if isinstance(current,str):
                found=self.outside_members(current[4:],name)
                if found:
                    chosen=self.choose(found,names,trailing)
                    return chosen,len(chosen)==1 and self.exact(chosen[0],names,trailing),current
                current=None
            if current is not None:
                found,complete=self.lookup(current,name)
                if found:
                    chosen=self.choose(found,names,trailing)
                    return chosen,complete and len(chosen)==1,current
            group=[sid for sid in self.globals.get(name,[]) if self.facts[sid]['role']=='function'
                   and (self.facts[sid]['access'] not in ('private','fileprivate') or self.symbols[sid][0]==fid)]
            same=[sid for sid in group if self.module(sid)==module_of(self.paths[fid])] or group
            if same:
                if name in STDLIB_NAMES:return [],False,None   # abs, min, print: the standard library overloads them
                chosen=self.choose(same,names,trailing)
                mine=module_of(self.paths[fid])
                if 'excluded_modules' not in self.__dict__:   # modules with an unreadable file, computed once
                    self.excluded_modules={module_of(self.paths[other]) for other,info in self.files.items() if info.get('excluded')}
                blocked=mine in self.excluded_modules
                return chosen,len(chosen)==1 and not blocked,None
            kind=self.type_named(name,fid,owner)
            if kind is not None:return self.initializers(kind,names,trailing),True,kind
            return [],False,None
        if receiver==['implicit']:return [],False,None
        target=self.value(fid,owner,receiver,line,depth+1)
        if target is None:return [],False,None
        kind=target[1]
        if isinstance(kind,str):
            found=self.outside_members(kind[4:],name) if kind.startswith('ext:') and kind!='ext:?' else []
            chosen=self.choose(found,names,trailing)
            return chosen,target[2] and len(chosen)==1 and self.exact(chosen[0],names,trailing),kind
        if not isinstance(kind,int):return [],False,kind
        if target[0]=='t' and name=='init':return self.initializers(kind,names,trailing),target[2],kind
        if target[0]=='super' and name=='init':
            return self.initializers(kind,names,trailing),target[2],kind
        found,complete=self.lookup(kind,name)
        if target[0]=='t':found=[sid for sid in found if self.facts[sid].get('static') or self.facts[sid]['role']=='init']
        chosen=self.choose(found,names,trailing)
        # An enum case or a closure property of that name (`.leaf(2)`) competes with the method.
        case=any(prop[0]==name for body in self.bodies(kind) for prop in self.facts[body].get('properties',[]))
        return chosen,target[2] and complete and len(chosen)==1 and not case,kind if target[0]!='super' else ('super',kind)

    def shadowed(self,owner,name,line):
        scope=owner
        while scope is not None and scope in self.symbols:
            if self.local(scope,name,line) is not None:return True
            fact=self.facts.get(scope,{})
            if fact.get('role') in ('type','extension'):
                scope=self.symbols[scope][1]
                continue
            scope=self.symbols[scope][1]
        return False

    def initializers(self,sid,names,trailing):
        inits=[]
        for body in self.bodies(sid):inits.extend(self.members[body,'init'])
        if not inits:return [sid]   # memberwise or default initializer: the type itself
        return self.choose(inits,names,trailing)

    def implementations(self,sid):
        """Methods that replace sid at run time: overrides in project subclasses and protocol conformers' members."""
        fact=self.facts[sid]
        if fact.get('static') or fact['role']!='function' or fact.get('final'):return []
        owner=self.type_of(sid)
        if not isinstance(owner,int):return []
        owner_fact=self.facts[owner]
        if owner_fact['kind'] in ('struct','enum') :return []
        if owner_fact['kind']=='class' and owner_fact.get('final'):return []
        out=[]
        signature=self.signature(sid)
        for other,other_fact in self.facts.items():
            if other_fact['role']!='type' or other==owner:continue
            if owner not in self.ancestors(other):continue
            for body in self.bodies(other):
                out.extend(m for m in self.members[body,fact['name']] if self.signature(m)==signature and self.facts[m].get('body'))
        return out

    def ancestors(self,sid,seen=None):
        seen=seen if seen is not None else set()
        supers,_=self.supertypes(sid)
        for parent in supers:
            if parent not in seen:
                seen.add(parent);self.ancestors(parent,seen)
        return seen

    def call_targets(self,fid,owner,name,recv,line):
        if self.files.get(fid,{}).get('excluded') or owner not in self.symbols:return []
        _,_,payload=recv.partition(' ')
        if not payload:return []
        receiver,names,trailing,column=(json.loads(payload)+[0])[:4]
        line=line+column/100000   # the call's own column: a closure parameter declared later on the line is not yet in scope
        chosen,sure,receiver_type=self.invoke(fid,owner,receiver,name,names,trailing,line)
        chosen=[sid for sid in chosen if not self.files[self.symbols[sid][0]].get('excluded')]
        if not chosen:return []
        mine=module_of(self.paths[fid])
        sure=sure and len(chosen)==1 and all(self.module(sid)==mine for sid in chosen)
        virtual=not (isinstance(receiver_type,tuple)) and len(chosen)==1
        others=[o for o in self.implementations(chosen[0]) if o!=chosen[0]] if virtual else []
        protocol=self.facts.get(self.type_of(chosen[0]),{}).get('kind')=='protocol' if len(chosen)==1 else False
        high=sure and not others and not (protocol and not self.facts[chosen[0]].get('body'))
        return [(sid,'high' if high else 'medium') for sid in chosen]+[(o,'medium') for o in others]

    def external(self,fid,owner,name,recv,line):
        if self.files.get(fid,{}).get('excluded') or owner not in self.symbols:return False
        _,_,payload=recv.partition(' ')
        if not payload:return False
        receiver,names,trailing,column=(json.loads(payload)+[0])[:4]
        line=line+column/100000
        if receiver is None:
            current=self.type_of(owner)
            if isinstance(current,int):
                found,complete=self.lookup(current,name)
                if found or not complete:return not found and not complete
            return name in STDLIB_NAMES or (name[:1].isupper() and self.type_named(name,fid,owner) is None)
        if receiver==['implicit']:return False
        target=self.value(fid,owner,receiver,line)
        if target is None:return False
        if isinstance(target[1],str):return True
        if isinstance(target[1],int):
            found,complete=self.lookup(target[1],name)
            return not found and not complete
        return False

    def targets(self,fid,owner,name,receiver='',line=0):
        """Function references (`run(_:)`, `Item.save`): a unique global function or member."""
        if self.files.get(fid,{}).get('excluded') or owner not in self.symbols:return []
        if receiver:
            if self.shadowed(owner,receiver,line or 10**8):return []
            kind=self.type_named(receiver,fid,owner)
            if kind is None:return []
            found,_=self.lookup(kind,name)
            found=[f for f in found if self.facts[f]['role']=='function' and self.facts[f].get('static')]
            return found if len(found)==1 else []
        if self.shadowed(owner,name,line or 10**8) or name in STDLIB_NAMES:return []
        if not receiver:
            current=self.type_of(owner)
            if isinstance(current,int):
                found,_=self.lookup(current,name)
                found=[f for f in found if self.facts[f]['role']=='function']
                if found:return found if len(found)==1 else []
            group=[sid for sid in self.globals.get(name,[]) if self.facts[sid]['role']=='function'
                   and (self.facts[sid]['access'] not in ('private','fileprivate') or self.symbols[sid][0]==fid)]
            return group if len(group)==1 else []
        return []
