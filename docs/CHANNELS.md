# Flutter platform channels and named routes

A Flutter app reaches native code through `MethodChannel`: Dart calls
`invokeMethod('capture')` on a channel name, and Swift, Kotlin or Java code registered for the
same name answers `capture`. No call in either language names the other side, so a static
graph does not see the link. code-graph matches the two string literals.

## What is linked

- **Dart side.** `invokeMethod`, `invokeListMethod` and `invokeMapMethod` on a variable or field
  assigned `MethodChannel('name')` or `OptionalMethodChannel('name')` in the same file, or on
  `MethodChannel('name')` written inline. The method name must be a string literal.
- **Native side.** A channel created with its name as a literal and a handler registered on it:
  - Swift: `FlutterMethodChannel(name: "name", ...)`, then `channel.setMethodCallHandler { ... }`
    with `switch call.method { case "m": ... }` (several labels per case too) or `call.method == "m"`;
  - Kotlin: `MethodChannel(messenger, "name")`, then `setMethodCallHandler { ... }` with
    `when (call.method) { "m" -> ... }` or `call.method == "m"` / `!= "m"`, also chained on the
    constructor and with `setMethodCallHandler(this)` answered by `onMethodCall`;
  - Java: `new MethodChannel(messenger, "name")` with `case "m":`, `call.method.equals("m")` or
    `"m".equals(call.method)`.
- **Target.** The function the branch calls when the same file declares it
  (`case "capture": capture(result)` links to `capture`); otherwise the function that registers
  the handler.

Every link is a medium edge from the Dart function to the native function, the only edges
besides HTTP links that cross languages. `impact` on a native function therefore lists the Dart
code that reaches it, and `impact` on the Dart method lists both platforms.

## What is not linked

- A channel or method name built at run time (`invokeMethod(method)`, a name in a constant
  defined in another file).
- `EventChannel`, `BasicMessageChannel`, Pigeon-generated APIs and FFI.
- Handlers that dispatch through a map or a helper instead of a literal test of `call.method`.

`cg routes` (text and `--json`) lists every channel call with its handlers, and the native
handlers that no literal Dart call reaches: in the measured app those are `stop` and `cancel`,
which the Dart side invokes with a method name held in a variable.

## Kotlin

Kotlin files (`.kt`, `.kts`) are indexed for their declarations: classes, objects, companion
objects, functions and local functions, with full spans for search and maps. Calls between Kotlin
functions are not extracted or resolved, so none is reported as a gap.

## Flutter named routes

`Navigator.pushNamed` and the routes table connect screens through strings too: the code that
opens `/sleep-stress` and the `SleepStressForm` registered for it share only the name.

- **Routes.** `static const routeName = '/x'` (any `static const` string starting with `/`) in a
  class; entries of `routes: {...}` (also inside `if (cond) ...{...}`) whose key is a literal or a
  `Class.field` constant and whose builder constructs a widget; `GoRoute(path: '/x', builder: ...)`.
  A builder that calls a helper (`(c) => _pilotPanel(c)`) registers the class of the constant.
- **Openings.** `pushNamed`, `pushReplacementNamed`, `popAndPushNamed`, `pushNamedAndRemoveUntil`
  and the restorable forms with a literal route (`Navigator.pushNamed(context, '/x')` too);
  GoRouter `go`/`push`/`replace` with a literal path; and any reference to a route constant whose
  name contains `route` or `path` (`Screen.routeName`, `Legal.termsRoute`) outside the routes
  table, so a helper such as `_open(Screen.routeName)` counts where the constant is passed.
- **Target.** The screen's unnamed constructor when it declares one, else its class. Medium edges.

`cg routes` lists every route with its screens and the places that open it; `--unlinked` keeps
the routes without a screen or with an opening that reaches none. A route built at run time
(`'/item/$id'`, a name in a variable) is not followed.
