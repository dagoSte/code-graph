# Swift adapter: calls resolved from declared types and argument labels

Indexing needs no Swift or Xcode installation and never runs a package manifest, a compiler
or project code. Facts come from the pinned tree-sitter grammar; calls are resolved from the
declarations the module writes down.

## Extraction

- Index `.swift` declarations: functions, types (class, struct, enum, actor, protocol),
  extensions (their own owners, `<extension Name@line>`), initializers, subscripts,
  properties and type aliases, with full spans. Calls keep their argument labels and trailing
  closures, and sit on the line and column of the called name.
- A function used as a value (`let f = leaf`, `apply(leaf)`, `leaf(_:)`) is a reference, not a call.
- **Newer syntax the grammar lacks** is hidden from it with every byte in place, only when that
  makes the whole file readable: `@unchecked`, `any` / `some`, `nonisolated(unsafe)`, `()` as a
  value (`.success(())`), `consuming` / `borrowing` / `sending`, typed `throws(E)`, and the
  `#if`/`#elseif`/`#else`/`#endif`/`#error` lines, which it rejects inside a type: the branches of
  a condition are then all read. A file still unreadable is excluded and named by `cg index`.

## Resolution

- **Module.** Files of one SwiftPM target (`Sources/<Target>`, `Tests/<Target>`) or of one top-level
  folder (an Xcode target such as `ios/Runner`) form a module: their internal declarations see
  each other without imports. A type the module declares shadows a standard-library type of the
  same name. `private` and `fileprivate` globals are visible only in their file.
- **Values.** Receivers are typed from parameters, locals (`let x: T`, `let x = T(...)`,
  `let x = f()` with a declared return type), `if let` / `guard let`, `for x in xs` over an array,
  closure parameters with a written type or typed by the parameter they are passed to (`perform { $0.seen() }`
  with `perform(_ event: (Monitor) -> Void)`), properties (stored or computed, in the type and its
  extensions, inherited from project superclasses), `self`, `super`, `Self`, static members, casts
  (`as? T`) and singletons of outside types (`NotificationCenter.default`). A closure parameter, a
  local or a tuple binding with the name of a function hides it (`{ leaf in leaf() }`).
- **Members.** A type's members are its own, its extensions' (also `extension A.B` and extensions
  through a `typealias`), its superclasses', and its protocols' default implementations. Members the
  project adds to an outside type (`extension String`, `extension Error`) are found on values of that
  type; there they are certain only when every parameter is passed, since the type's own overloads
  win over one that needs default values.
- **Overloads** are chosen by argument labels, default values, variadic parameters and trailing
  closures. Labels that fit several declarations (`pick(_ n: Int)` and `pick(_ s: String)`) give a
  medium edge to each. An enum case or property with the called name makes the call medium too.
- **Dispatch.** A call through a protocol, or on a class whose subclasses override the method, gives
  medium edges to the declaration and every implementation; a struct, enum, `final` member or
  `static` method has one target, high.
- **Initializers.** `Repo(...)` and `Repo.init(...)` link to the matching `init`; a type without one
  links to the type itself (memberwise or default initializer).
- **Gaps and outside calls.** A call on a value of an outside type is recorded as external.
  closures passed to generic or untyped parameters, `.member` shorthands (their type comes from the context), key paths,
  operators and generic inference stay unlinked; a standard-library function name (`abs`, `min`,
  `print`) called without a receiver is not linked. An unreadable file of the module makes global
  function calls medium: it may declare an overload.

## Measured against the Swift compiler (3 December 2026)

`swiftc -dump-ast` (Apple Swift 6.4.2, macOS SDK) type-checked Alamofire's 41 source files; every
applied reference to a function, method or initializer declared in the module was compared with
code-graph's edge at the same line and called name.

| Project | Calls the compiler binds to the module | Found | Found with high confidence | Wrong high edges |
|---|---:|---:|---:|---:|
| Alamofire (Source/, 41 files) | 1,223 | 84.5% | 56.2% | 0 of 687 |

No edge, high or medium, lands on a call the compiler binds outside the module. What is missed is
mostly closures passed to generic parameters, `.member` shorthands and members reached through generic results.
The comparison found these rules before release, each now a test: the grammar reads
`a.b() + c.d()` as `(a.b() + c).d()`, so the receiver is the right operand; a closure parameter is in
scope from its own column (`state.write { state in ... }`); a parameter typed with a function alias
(`@escaping Validation`) takes a trailing closure; an extension's member does not beat the outside
type's own overload (`self.init()` in `extension OperationQueue`).
