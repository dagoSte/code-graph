# Java adapter: calls resolved from declared types

Indexing never invokes a compiler, Maven/Gradle, annotation processors, build hooks or
project code, and needs no JDK. Facts are extracted with the pinned tree-sitter grammar;
calls are resolved from the declarations the project writes down.

## Extraction and ownership

- Index `.java` declarations: classes, interfaces, enums, records, annotations,
  methods, constructors and fields, with complete byte spans for source and FTS.
  Overloads remain separate declarations even when qualified names match.
- Record method and constructor calls with their receiver and argument expressions,
  enum constants (each one runs a constructor), explicit `this(...)`/`super(...)` and the
  implicit `super()` of a constructor or default constructor in a class that `extends`.
  A call is placed on the line of the method name, so a chain split over lines points at
  the call itself.
- Field and initializer calls belong to the class; methods and constructors own their
  bodies. Local, nested and anonymous classes are their own owners; an anonymous class's
  supertype is the type after `new` (or the enum, for a constant with a body).
- Method references are references, not calls; `C::new` names a constructor.

## Resolution

- **Types.** A type name is looked up like `javac` does: type parameters, member types of
  the enclosing classes and their supertypes, the compilation unit, single-type imports, the
  package, then on-demand imports. A fully qualified name uses the longest package prefix
  that names a project type. A type name an external static import may supply is unknown.
- **Where a type lives.** One fully qualified name is one declaration in the same source root,
  else in the same module (`core/src/main/java` and `core/src/test/java` are one module, so
  tests reach main code). A type found only in another module gives medium edges: that
  module may not be on this build's class path. `module-info.java` does not change bindings.
- **Values.** Receivers and arguments are typed from parameters, locals (`var` from its
  initializer), for-each variables (arrays, `Iterable<T>` and project types that implement it),
  catch parameters, pattern bindings (`instanceof Foo f`, `case Foo f`), fields (inherited too),
  `this`, `Outer.this`, `super`, casts, `new`, literals, string concatenation, numeric
  promotion, array access, conditional expressions and declared return types. Class type
  arguments are substituted (`Box<Item>.get()` is an `Item`); a method type variable is fixed
  by an argument of exactly that type. A few JDK generic results are known: `List.get`,
  `Map.get`/`values`/`keySet`/`entrySet`, `Map.Entry.getKey`/`getValue`, `Optional.get`,
  `Iterator.next`. Untyped lambda parameters are unknown.
- **Members.** Methods are looked up through the project hierarchy: private members are not
  inherited, interface static methods are not inherited, an override replaces the overridden
  method. An external supertype may add overloads: for `Object`, `Enum`, `Record`, the common
  exceptions, collections, maps, streams and functional interfaces, the member names are
  known; an override with the same parameters hides the external one. Any other external
  supertype leaves the set incomplete and the edges medium.
- **Overloads.** Java's three phases: strict (subtyping and primitive widening), loose
  (boxing and unboxing) and variable arity, then the most specific method. Generic types are
  invariant (`Supplier<?>` is not a `Supplier<Object>`). When an argument type is unknown and
  several overloads could apply, each of them is a medium edge.
- **Dispatch.** The method the compiler binds is high. When project subtypes override it, the
  object decides at run time: the declared method and every override are medium. `super.m()`,
  static, private and final methods have no overrides.
- **Calls that leave the project.** A call without targets whose receiver is a known external
  type (`List`, `String`, an array), or that reaches only members inherited from an external
  supertype, is recorded as external. `cg stats` counts it apart from the gaps.
- Files with a parse error, or with a `\uXXXX` escape that becomes a quote, backslash, line end
  or comment delimiter, supply no targets and resolve no calls. Reflection, dependency
  injection and generated code that is not in the project stay unresolved.

## Measured against javac

`javac` 21 (Temurin 21.0.13) compiled each project with its test dependencies, and a small
tool walked the attributed trees: for every call and `new` it printed the method or
constructor the compiler bound, when that declaration is in the project. The comparison is
per call site (file, line of the name, name).

| Project | Files | Calls the compiler binds to project code | Found by code-graph (any confidence) | Found with high confidence | Wrong high-confidence edges |
|---|---:|---:|---:|---:|---:|
| Apache Commons Lang (main + tests) | 656 | 44,357 | 99.0% | 87.3% | 0 |
| jsoup (main + tests) | 216 | 22,641 | 99.1% | 87.9% | 0 |

Before this version the adapter linked 2.4% and 3.0% of these calls. Medium edges beside the
right one are overrides and overload candidates, by design. What remains unlinked is mostly
calls on untyped lambda parameters, results of generic methods whose type comes from the
call's target, and receivers built by external generic APIs (`stream().map(...)`).

The comparison found these rules, each now covered by a test:

- overloads of one class are all members, even with the same written parameter types
  (`<T> T f(T x)` and `<T extends Throwable> T f(T x)` differ);
- the type parameters of a class are in scope in its own `extends` clause;
- an anonymous class is the static type of its `new` expression, and an enum constant body
  extends its enum;
- generic types are invariant, so a wildcard argument makes applicability unknown;
- a fully qualified type name may be used without any import.

## Oracle programs

`tools/oracle_matrix.py --language java --rerun --java-home DIR` recompiles the recorded
programs with `--release 17 -proc:none -implicit:none` and empty class paths. A medium edge
beside the target that ran is a candidate, not a wrong claim.
