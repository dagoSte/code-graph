"""TypeScript, JavaScript, Python and PHP bindings that must not be certain when the compiler or type checker would bind elsewhere."""
import argparse
import contextlib
import importlib.util
import io
from pathlib import Path
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('cg_ts_tests', REPO / 'scripts/cg.py')
cg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cg)


class TypeScriptBindings(unittest.TestCase):
    def index(self, files):
        temp = tempfile.TemporaryDirectory(prefix='cg-ts-'); self.addCleanup(temp.cleanup)
        root = self.root = Path(temp.name)
        for path, text in files.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True); (root / path).write_text(text)
        with contextlib.redirect_stdout(io.StringIO()):
            cg.cmd_index(argparse.Namespace(root=str(root), full=False))
        with contextlib.closing(cg.connect(str(root))) as db:
            return {(a, b, conf) for a, b, conf in db.execute(
                'SELECT sa.qname,sb.qname,e.conf FROM edges e JOIN symbols sa ON sa.id=e.caller_id JOIN symbols sb ON sb.id=e.callee_id')}

    def test_interface_calls_are_medium_with_every_implementation(self):
        edges = self.index({'src/router.ts': 'export interface Router { add(p: string): void }\n'
                            'export class Trie implements Router { add(p: string) {} }\nexport class Linear implements Router { add(p: string) {} }\n',
                            'src/app.ts': "import { Router } from './router'\nexport class App { router: Router\n"
                            "  constructor(r: Router) { this.router = r }\n  run() { this.router.add('/x') } }\n"})
        self.assertEqual({(b, c) for a, b, c in edges if a == 'App.run'},
                         {('Router.add', 'medium'), ('Trie.add', 'medium'), ('Linear.add', 'medium')})

    def test_es_modules_see_only_declared_or_imported_classes(self):
        edges = self.index({'src/types.ts': 'export interface Response { ok: boolean }\nexport class Box { constructor() {} }\n',
                            'src/use.ts': "import { helper } from './helper'\nexport function make() { helper(); return new Response('x') }\n",
                            'src/helper.ts': 'export function helper() {}\n'})
        self.assertEqual({b for a, b, c in edges if a == 'make'}, {'helper'})   # the global Response, not the project's type

    def test_class_fields_and_function_locals_shadow_methods_and_module_functions(self):
        edges = self.index({'src/r.ts': 'export interface Router { match(p: string): string }\n'
                            'export function match(p: string) { return p }\n'
                            'export class Fast implements Router { match: (p: string) => string = match }\n'
                            'export function use(f: Fast) { return f.match("x") }\n'
                            'export function outer() { const match = (p: string) => p; return match("y") }\n'})
        self.assertFalse({b for a, b, c in edges if a == 'use' and c != 'low'})   # the field, not Router.match nor match()
        self.assertEqual({b for a, b, c in edges if a == 'outer'}, {'outer.match'})   # the local arrow function


class PythonBases(TypeScriptBindings):
    def test_a_dotted_outside_base_is_not_a_project_class_of_that_name(self):
        edges = self.index({'pkg/__init__.py': 'from .models import Request, Mock\n',
                            'pkg/models.py': 'class Request:\n    def __init__(self):\n        pass\n'
                            'class Mock:\n    def __init__(self):\n        pass\n',
                            'pkg/compat.py': 'import urllib.request\nimport pkg\n'
                            'class Compat(urllib.request.Request):\n    def __init__(self):\n        super().__init__("x")\n'
                            'class Fake(pkg.Mock):\n    def __init__(self):\n        super().__init__()\n'})
        self.assertFalse({b for a, b, c in edges if a == 'Compat.__init__'})   # urllib's Request, not the project's
        self.assertEqual({b for a, b, c in edges if a == 'Fake.__init__'}, {'Mock.__init__'})   # re-exported by the package

    def test_a_class_imported_from_its_own_module_is_certain(self):
        edges = self.index({'pkg/__init__.py': '', 'pkg/style.py': 'class Style:\n    def __init__(self, color=None):\n        pass\n',
                            'pkg/bar.py': 'from .style import Style\ndef bar():\n    return Style(color="red")\n',
                            'pkg/compat.py': 'try:\n    from .style import Style\nexcept ImportError:\n    from .old import Style\n'
                                             'def compat():\n    return Style()\n',
                            'pkg/old.py': 'class Style:\n    def __init__(self):\n        pass\n'})
        self.assertEqual({(b, c) for a, b, c in edges if a == 'bar'}, {('Style.__init__', 'high')})
        self.assertEqual({c for a, b, c in edges if a == 'compat'}, {'medium'})   # either arm may bind it

    def test_objects_built_from_a_module_attribute_keep_their_class(self):
        edges = self.index({'pkg/__init__.py': 'from ._models import URL, Client\n',
                            'pkg/_models.py': 'class URL:\n    def join(self, p) -> "URL":\n        return self\n'
                            'class Client:\n    def get(self, u) -> URL:\n        return u\n'
                            '    def __enter__(self) -> "Client":\n        return self\n    def __exit__(self, *a):\n        pass\n',
                            'tests/test_url.py': 'import pkg\nimport os\n'
                            'def test_join():\n    url = pkg.URL()\n    url.join("/x")\n'
                            '    with pkg.Client() as client:\n        client.get(url).join("y")\n'
                            '    path = os.path.join("a", "b")\n'})
        found = {(b, c) for a, b, c in edges if a == 'test_join'}
        self.assertTrue({('URL.join', 'high'), ('Client.get', 'high')} <= found)
        self.assertFalse({b for b, c in found if c == 'high'} - {'URL.join', 'Client.get', 'URL', 'Client', 'Client.__enter__', 'Client.__exit__'})


class ReturnTypes(TypeScriptBindings):
    def test_values_returned_by_calls_keep_their_declared_class(self):
        edges = self.index({'app/text.py': 'class Text:\n    def join(self, parts) -> "Text":\n        return self\n'
                            '    def plain(self) -> str:\n        return ""\n'
                            '    @classmethod\n    def parse(cls, raw) -> "Text":\n        return cls()\n',
                            'app/use.py': 'from app.text import Text\nclass Box:\n    def __enter__(self) -> "Box":\n        return self\n'
                            '    def close(self) -> None:\n        pass\n'
                            'def make() -> Text:\n    return Text()\n'
                            'def run():\n    t = Text().join([])\n    t.plain()\n    Text.parse("x").plain()\n    make().plain()\n'
                            '    with Box() as box:\n        box.close()\n',
                            'web/repo.ts': 'export class Repo { load(): Item { return new Item() } }\nexport class Item { save() {} }\n'
                            'export function open(): Repo { return new Repo() }\n',
                            'web/app.ts': "import { open } from './repo'\nexport async function main() { const item = open().load(); item.save() }\n"})
        self.assertEqual({(b, c) for a, b, c in edges if a == 'run'},
                         {('Text.join', 'high'), ('Text.plain', 'high'), ('Text.parse', 'high'), ('make', 'high'), ('Box.close', 'high'), ('Text', 'high'), ('Box', 'high')})
        self.assertIn(('main', 'Item.save', 'high'), edges)
        self.assertIn(('main', 'Repo.load', 'high'), edges)


class PhpDeclaredTypes(TypeScriptBindings):
    def test_a_declared_parameter_or_property_type_wins_over_an_assigned_value(self):
        edges = self.index({'src/D.php': '<?php\ninterface Dispatch { public function seed(): void; }\n'
                            'class Impl implements Dispatch { public function seed(): void {} }\n'
                            'class Other implements Dispatch { public function seed(): void {} }\n'
                            'class App {\n  protected Dispatch $d;\n'
                            '  public function __construct(?Dispatch $given = null) {\n'
                            '    if (!$given) { $given = new Impl(); } else { $given->seed(); }\n'
                            '    $this->d = new Impl();\n  }\n'
                            '  public function run(): void { $this->d->seed(); }\n}\n'})
        for caller in ('App.__construct', 'App.run'):
            self.assertEqual({(b, c) for a, b, c in edges if a == caller and b.endswith('seed')},
                             {('Dispatch.seed', 'medium'), ('Impl.seed', 'medium'), ('Other.seed', 'medium')}, caller)

    def test_values_returned_by_calls_keep_their_declared_class(self):
        edges = self.index({'src/M.php': '<?php\nclass Dispatcher {\n  public function add(): self { return $this; }\n'
                            '  public function handle(): void {}\n'
                            '  public static function create(): ?Dispatcher { return new Dispatcher(); }\n}\n'
                            'class Request { public function withHeader(): static { return $this; } public function send(): void {} }\n'
                            'class Test {\n  protected function make(): Dispatcher { return new Dispatcher(); }\n'
                            '  protected function request(): Request { return new Request(); }\n'
                            '  public function run(): void {\n    $d = $this->make();\n    $d->add()->handle();\n'
                            '    $e = Dispatcher::create();\n    $e->handle();\n'
                            '    $this\n      ->request()\n      ->withHeader()\n      ->send();\n  }\n}\n'})
        found = {(b, c) for a, b, c in edges if a == 'Test.run'}
        for target in ('Test.make', 'Dispatcher.add', 'Dispatcher.handle', 'Dispatcher.create', 'Request.withHeader', 'Request.send'):
            self.assertIn((target, 'high'), found)
        with contextlib.closing(cg.connect(str(self.root))) as db:
            lines = dict(db.execute("SELECT name,line FROM calls WHERE name IN ('request','withHeader','send')"))
        self.assertEqual(lines, {'request': 17, 'withHeader': 18, 'send': 19})   # a split chain: the line of each name


class JavaScriptImports(TypeScriptBindings):
    def test_default_imports_and_requires_reach_the_class_and_globals_stay_outside(self):
        edges = self.index({'lib/Manager.js': 'class Manager {\n  constructor() {}\n  use(x) { return x }\n}\nexport default Manager;\n',
                            'lib/Store.js': 'class Store {\n  constructor() {}\n  get(k) { return k }\n}\nmodule.exports = Store;\n',
                            'lib/FormData.js': 'export class FormData { append() {} }\n',
                            'test/a.test.js': "import Manager from '../lib/Manager.js';\n"
                            'export function run() { const m = new Manager(); m.use(1); }\n',
                            'test/b.test.cjs': "const Store = require('../lib/Store.js');\n"
                            'function check() { const s = new Store(); s.get(1); const f = new FormData(); f.append(); }\nmodule.exports = check;\n'})
        self.assertEqual({b for a, b, c in edges if a == 'run' and c == 'high'}, {'Manager.constructor', 'Manager.use'})
        self.assertEqual({b for a, b, c in edges if a == 'check' and c != 'low'}, {'Store.constructor', 'Store.get'})   # FormData is the global

    def test_members_of_a_default_exported_object_are_certain(self):
        edges = self.index({'lib/utils.js': 'const isPlainObject = (v) => v !== null;\nfunction merge(a, b) { return a }\n'
                            'export default { isPlainObject, merge };\n',
                            'lib/use.js': "import utils from './utils.js';\nexport function check(v) { return utils.isPlainObject(v) && utils.merge(v, v) }\n"})
        self.assertEqual({(b, c) for a, b, c in edges if a == 'check'}, {('isPlainObject', 'high'), ('merge', 'high')})


class SchemaBuilders(TypeScriptBindings):
    FILES = {'src/types.ts': 'export class Schema {\n  parse(x: unknown) { return x }\n}\n'
                             'export class Str extends Schema {\n'
                             '  static create = (): Str => { return new Str() }\n'
                             '  min(n: number) { return this.check(n) }\n'
                             '  check(n: number): Str { return this }\n'
                             '  async later() { return this }\n'
                             '}\n'
                             'const stringType = Str.create;\nexport { stringType as string };\n',
             'src/index.ts': 'export * from "./types";\n',
             'src/use.ts': 'import * as z from "./index";\n'
                           'export function run() {\n  const s = z.string().min(2);\n  s.parse(1);\n  z.string().later();\n}\n'}

    def test_exported_static_member_alias_and_its_result_chain(self):
        edges = self.index(self.FILES)
        run = {(b, c) for a, b, c in edges if a == 'run'}
        self.assertIn(('Str.create', 'high'), run)      # z.string(): stringType = Str.create, exported as string
        self.assertIn(('Str.min', 'high'), run)         # ...whose declared result is Str
        self.assertIn(('Schema.parse', 'high'), run)    # min() returns this.check(), declared Str: parse is inherited
        self.assertIn(('Str.later', 'high'), run)

    def test_members_of_imported_namespaces_and_split_chains(self):
        files = dict(self.FILES)
        files.update({'src/helpers.ts': 'export namespace util {\n  export const assertEqual = (a: number) => a\n}\n'
                                        'export const assertEqual = (a: string) => a\n',
                      'src/external.ts': 'export * from "./types";\n',
                      'src/root.ts': 'import * as z from "./external";\nexport { z };\n',
                      'src/check.ts': 'import { util } from "./helpers";\nimport { z } from "./root";\n'
                                      'export function check() {\n  util.assertEqual(1);\n  z\n    .string()\n    .min(1);\n}\n'})
        edges = self.index(files)
        found = {(b, c) for a, b, c in edges if a == 'check'}
        self.assertTrue({('Str.create', 'high'), ('Str.min', 'high')} <= found, found)
        with contextlib.closing(cg.connect(str(self.root))) as db:
            target = db.execute("SELECT s.line FROM edges e JOIN symbols s ON s.id=e.callee_id JOIN calls c ON c.id=e.call_id "
                                "JOIN files f ON f.id=c.file_id WHERE f.path='src/check.ts' AND c.name='assertEqual'").fetchall()
            lines = dict(db.execute("SELECT c.name,c.line FROM calls c JOIN files f ON f.id=c.file_id "
                                    "WHERE f.path='src/check.ts' AND c.name IN ('string','min')"))
        self.assertEqual(target, [(2,)])   # the namespace's assertEqual, not the module's own homonym
        self.assertEqual(lines, {'string': 6, 'min': 7})

    def test_named_imports_are_certain_and_getters_type_property_reads(self):
        edges = self.index({'src/cache/index.ts': 'export const cache = (name: string) => name\n',
                            'src/cache/index.test.ts': "import { cache } from '.'\nexport function useCache() { cache('x') }\n",
                            'src/request.ts': 'export class HonoRequest { param(n: string) { return n } }\n',
                            'src/context.ts': "import { HonoRequest } from './request'\n"
                                              'export class Context {\n  get req(): HonoRequest<string> { return new HonoRequest() }\n'
                                              '  json(x: unknown) { return x }\n}\n',
                            'src/handler.ts': "import { Context } from './context'\n"
                                              "export function handle(c: Context) { return c.req.param('id') }\n"})
        self.assertIn(('cache', 'high'), {(b, c) for a, b, c in edges if a == 'useCache'})
        self.assertIn(('HonoRequest.param', 'high'), {(b, c) for a, b, c in edges if a == 'handle'})

    def test_multi_line_generic_results_and_overloads_keep_their_class(self):
        edges = self.index({'src/s.ts': 'export class Effects<T> {\n  parse(x: unknown) { return x }\n}\n'
                            'export class Obj<T> {\n'
                            '  static create = <T>(shape: T): Obj<\n    T,\n    "strip"\n  > => new Obj<T>()\n'
                            '  refine(check: (v: T) => boolean): Effects<this>;\n'
                            '  refine(check: (v: T) => boolean, message: string): Effects<this>;\n'
                            '  refine(check: (v: T) => boolean, message?: string): Effects<this> { return new Effects() }\n}\n',
                            'src/use.ts': "import { Obj } from './s'\n"
                            'export function run() {\n  const o = Obj.create({ a: 1 })\n  o.refine(() => true).parse(1)\n}\n'})
        found = {(b, c) for a, b, c in edges if a == 'run'}
        self.assertTrue({('Obj.refine', 'high'), ('Effects.parse', 'high')} <= found, found)

    def test_function_under_a_type_assertion_is_a_function(self):
        # the grammar reads some generic arrows (`= <T>(x: T) => x`) the same way: a type assertion around the function
        edges = self.index({'src/hooks.ts': "import { update } from './render'\n"
                            'export const useStore = <any>function (x: number) {\n  const update = () => x\n  return x\n}\n'
                            'export function useState() { update() }\n',
                            'src/render.ts': 'export const update = () => 1\n'})
        # useStore is a function, so its local update stays inside it: useState() calls the imported update
        with contextlib.closing(cg.connect(str(self.root))) as db:
            targets = set(db.execute('SELECT f.path,e.conf FROM edges e JOIN symbols s ON s.id=e.callee_id '
                                     'JOIN files f ON f.id=s.file_id JOIN symbols c ON c.id=e.caller_id WHERE c.name=?', ('useState',)))
        self.assertEqual(targets, {('src/render.ts', 'high')})


if __name__ == '__main__':
    unittest.main()
