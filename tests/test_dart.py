"""The declared Dart subset through the actual index and public query interfaces."""
import argparse
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import runpy
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('cg_dart_tests', REPO/'scripts/cg.py')
cg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cg)
ProjectData = runpy.run_path(str(REPO/'scripts/project_data.py'))['ProjectData']


class Dart(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='cg-dart-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)/'project'
        self.root.mkdir()

    def put(self, path, source):
        target = self.root/path
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text(source)
        return target

    def index(self, full=False):
        with contextlib.redirect_stdout(io.StringIO()):
            cg.cmd_index(argparse.Namespace(root=str(self.root),full=full))

    def rows(self, sql):
        with contextlib.closing(sqlite3.connect(self.root/'.code-graph/graph.db')) as db:
            return db.execute(sql).fetchall()

    def edges(self):
        return set(self.rows('''SELECT f.path,a.qname,g.path,b.qname,e.conf FROM edges e
             JOIN symbols a ON a.id=e.caller_id JOIN symbols b ON b.id=e.callee_id
             JOIN files f ON f.id=a.file_id JOIN files g ON g.id=b.file_id'''))

    def targets(self, caller):
        return {(path,name) for _,owner,path,name,_ in self.edges() if owner==caller}

    def refs(self, owner):
        return self.rows(f'''SELECT f.path,b.qname FROM symbol_refs r JOIN symbols a ON a.id=r.owner_id
             JOIN symbols b ON b.id=r.target_id JOIN files f ON f.id=b.file_id WHERE a.qname='{owner}' ''')

    def test_standalone_library_functions_recursion_and_same_names(self):
        self.put('a.dart','int leaf(int n)=>n; int recur(int n)=>n>0?recur(n-1):leaf(n);')
        self.put('b.dart','int leaf(int n)=>n; int use()=>leaf(1);')
        self.index()
        self.assertEqual(self.targets('recur'),{('a.dart','recur'),('a.dart','leaf')})
        self.assertEqual(self.targets('use'),{('b.dart','leaf')})
        self.assertTrue(all(conf=='high' for *_,conf in self.edges()))

    def test_relative_prefix_unprefixed_import_and_privacy(self):
        self.put('lib/ops.dart','int leaf()=>1; int _secret()=>2;')
        self.put('app.dart',"import 'lib/ops.dart' as api; int use()=>api.leaf()+api._secret();")
        self.put('direct.dart',"import 'lib/ops.dart'; int useDirect()=>leaf()+_secret();")
        self.index()
        self.assertEqual(self.targets('use'),{('lib/ops.dart','leaf')})
        self.assertEqual(self.targets('useDirect'),{('lib/ops.dart','leaf')})

    def test_show_hide_combinators_and_duplicate_prefix_ambiguity(self):
        self.put('a.dart','int leaf()=>1; int hidden()=>2;')
        self.put('b.dart','int leaf()=>3;')
        self.put('c.dart',"import 'a.dart' show leaf; int use()=>leaf()+hidden();")
        self.put('d.dart',"import 'a.dart' as x hide hidden; int prefixed()=>x.leaf()+x.hidden();")
        self.put('e.dart',"import 'a.dart' as x; import 'b.dart' as x; int ambiguous()=>x.leaf();")
        self.index()
        self.assertEqual(self.targets('use'),{('a.dart','leaf')})
        self.assertEqual(self.targets('prefixed'),{('a.dart','leaf')})
        self.assertEqual(self.targets('ambiguous'),set())

    def test_local_declaration_wins_and_noncallable_import_blocks(self):
        self.put('a.dart','int leaf()=>1;')
        self.put('b.dart','final leaf=()=>2;')
        self.put('c.dart',"import 'a.dart'; import 'b.dart'; int ambiguous()=>leaf();")
        self.put('d.dart',"import 'a.dart'; int leaf()=>3; int own()=>leaf();")
        self.index()
        self.assertEqual(self.targets('ambiguous'),set())
        self.assertEqual(self.targets('own'),{('d.dart','leaf')})

    def test_top_level_getters_shadow_imported_functions(self):
        self.put('lib.dart','int leaf()=>1;')
        self.put('a.dart',"import 'lib.dart'; Function get leaf=>()=>2; int use()=>leaf();")
        self.index()
        self.assertEqual(self.targets('use'),set())
        self.assertEqual(self.rows("SELECT qname FROM symbols WHERE name='leaf'"),[('leaf',),('leaf',)])

    def test_parameters_locals_catches_loops_closures_and_patterns_shadow(self):
        self.put('a.dart','void leaf(){}\nvoid plain(){leaf();}\n'
                 'void param(void Function() leaf){leaf();}\n'
                 'void local(){var leaf=(){};leaf();}\n'
                 'void nested(){void leaf(){} leaf();}\n'
                 'void catching(){try {}catch(leaf){leaf();}}\n'
                 'void looping(){for(var leaf in <dynamic>[]){leaf();}}\n'
                 'void closure(){var f=(leaf)=>leaf();leaf();}\n'
                 'void patterned(){var (leaf,other)=(1,2);leaf();}\n')
        self.index()
        self.assertEqual(self.targets('plain'),{('a.dart','leaf')})
        # The local function shadows the global one, and is itself a symbol.
        self.assertEqual(self.targets('nested'),{('a.dart','nested.leaf')})
        for owner in ('param','local','catching','looping','closure','patterned'):
            self.assertEqual(self.targets(owner),set(),owner)

    def test_prefix_shadowing_and_type_parameters(self):
        self.put('lib.dart','int leaf()=>1;')
        self.put('app.dart',"import 'lib.dart' as api; int leaf()=>2; "
                 'dynamic prefix(dynamic api)=>api.leaf(); '
                 'dynamic generic<leaf>()=>leaf(); '
                 'dynamic global()=>api.leaf();')
        self.index()
        self.assertEqual(self.targets('prefix'),set())
        self.assertEqual(self.targets('generic'),set())
        self.assertEqual(self.targets('global'),{('lib.dart','leaf')})

    def test_static_methods_and_uncertain_receivers_never_name_fallback(self):
        self.put('a.dart','class Repo { static int save()=>1; int run()=>1; }\n'
                 'int good()=>Repo.save(); int wrong()=>Repo.run();\n'
                 'dynamic variable(dynamic Repo)=>Repo.save();\n'
                 'dynamic instance(Repo repo)=>repo.run();\n'
                 'class Other { int save()=>1; int inside()=>save(); }\n'
                 'extension E on String { int save()=>1; }\n'
                 'dynamic extension(String value)=>value.save();\n')
        self.index()
        self.assertEqual(self.targets('good'),{('a.dart','Repo.save')})
        self.assertEqual(self.targets('instance'),{('a.dart','Repo.run')})
        self.assertEqual(self.targets('Other.inside'),{('a.dart','Other.save')})
        for owner in ('wrong','variable','extension'):
            self.assertEqual(self.targets(owner),set(),owner)

    def test_parts_and_reexports_resolve_while_conditional_deferred_missing_and_external_abstain(self):
        self.put('leaf.dart','int leaf()=>1;')
        sources={'parts':"part 'piece.dart'; int leaf()=>1; int useParts()=>leaf();",
            'piece':"part of 'parts.dart'; int usePiece()=>leaf();",
            'conditional':"import 'leaf.dart' if(dart.library.io) 'other.dart'; int useConditional()=>leaf();",
            'deferred':"import 'leaf.dart' deferred as api; int useDeferred()=>api.leaf();",
            'external':"import 'package:pkg/lib.dart'; int useExternal()=>leaf();",
            'missing':"import 'missing_file.dart'; import 'leaf.dart'; int useMissing()=>leaf();",
            'barrel':"export 'leaf.dart';", 'usebarrel':"import 'barrel.dart'; int useBarrel()=>leaf();"}
        for name,source in sources.items():self.put(name+'.dart',source)
        self.index()
        self.assertEqual(self.edges(),{('parts.dart','useParts','parts.dart','leaf','high'),
                                       ('piece.dart','usePiece','parts.dart','leaf','high'),
                                       ('usebarrel.dart','useBarrel','leaf.dart','leaf','high')})

    def test_missing_part_hidden_export_and_pattern_bindings_abstain(self):
        self.put('leaf.dart','int leaf()=>1; int other()=>2;')
        self.put('gen.dart',"part 'gen.g.dart'; import 'leaf.dart'; int useGen()=>leaf();")
        self.put('barrel.dart',"export 'leaf.dart' hide leaf;")
        self.put('use.dart',"import 'barrel.dart'; int useHidden()=>leaf(); int useOther()=>other();")
        self.put('pattern.dart',"import 'leaf.dart'; class Ok { const Ok(); }\n"
                 'int match(Object o) { switch (o) { case Ok(): return leaf(); } return 0; }\n'
                 'int bound(Object o) { if (o case int leaf) return leaf; return other(); }\n'
                 'List<int> nulls(int? v) => [?v, leaf()];\n')
        self.index()
        self.assertEqual(self.targets('useGen'),set())
        self.assertEqual(self.targets('useHidden'),set())
        self.assertEqual(self.targets('useOther'),{('leaf.dart','other')})
        # `case Ok():` and `[?v]` are Dart 3 forms the grammar misreads locally: the rest of the file still resolves.
        self.assertEqual(self.targets('match'),{('leaf.dart','leaf')})
        self.assertEqual(self.targets('nulls'),{('leaf.dart','leaf')})
        self.assertEqual(self.targets('bound'),{('leaf.dart','other')})

    def test_initializers_arrow_block_spans_and_function_value_references(self):
        self.put('a.dart','int leaf()=>1;\nfinal seed=leaf();\nvar ref=leaf;\n'
                 'int use(){\n final f=leaf;\n return leaf();\n}\n')
        self.index()
        self.assertEqual(self.targets('a.dart'),{('a.dart','leaf')})
        self.assertEqual(self.targets('use'),{('a.dart','leaf')})
        self.assertEqual(self.refs('a.dart'),[('a.dart','leaf')])
        self.assertEqual(self.refs('use'),[('a.dart','leaf')])
        self.assertEqual(self.rows("SELECT line,end_line FROM symbols WHERE name='use'"),[(4,7)])

    def test_chained_and_immediately_invoked_callbacks_keep_argument_references(self):
        self.put('a.dart','void leaf(){}\nFunction wrap(Function f)=>f;\n'
                 'void use(){wrap(leaf)(); (()=>leaf)();}\n')
        self.index()
        self.assertEqual(self.targets('use'),{('a.dart','wrap')})
        self.assertEqual(self.refs('use'),[('a.dart','leaf'),('a.dart','leaf')])

    def test_imported_function_and_static_method_tearoffs_are_references(self):
        self.put('lib.dart','int leaf()=>1;')
        self.put('a.dart',"import 'lib.dart' as api; class Repo {static int save()=>1;} "
                 'void use(){final a=api.leaf; final b=Repo.save; a();b();}')
        self.index()
        self.assertEqual(self.targets('use'),set())
        self.assertEqual(set(self.refs('use')),{('lib.dart','leaf'),('a.dart','Repo.save')})

    def test_record_values_keep_function_references_without_treating_labels_as_values(self):
        self.put('a.dart','int leaf()=>1; int item()=>2;\n'
                 'dynamic positional()=>(leaf,0);\n'
                 'dynamic named()=>(item:leaf);\n')
        self.index()
        self.assertEqual(self.refs('positional'),[('a.dart','leaf')])
        self.assertEqual(self.refs('named'),[('a.dart','leaf')])

    def test_constructor_names_do_not_become_global_function_references(self):
        self.put('a.dart','class Repo{Repo.named(); const Repo.constant();} void named(){} '
                 'void make(){new Repo.named(); Repo.named();}')
        self.index()
        self.assertEqual(self.targets('make'),{('a.dart','Repo.named')})
        self.assertEqual(self.refs('make'),[])
        self.assertEqual(set(self.rows("SELECT qname FROM symbols WHERE kind='method'")),
                         {('Repo.named',),('Repo.constant',)})

    def test_constructor_initializer_calls_and_references_keep_member_owner(self):
        self.put('a.dart','int helper()=>1; void body(){}\n'
                 'class C { final int x; C():x=helper(){body();} }\n'
                 'class D { int x=helper(); }\n'
                 'class E { final Function ref; E():ref=helper; }\n')
        for full in (False,True):
            self.index(full=full)
            self.assertEqual(set(self.rows('''SELECT s.qname,c.name FROM calls c
                   JOIN symbols s ON s.id=c.caller_id''')),
                             {('C.C','helper'),('C.C','body'),('D','helper')})
            self.assertEqual(self.rows('''SELECT s.qname,r.name FROM symbol_refs r
                   JOIN symbols s ON s.id=r.owner_id WHERE r.name='helper' '''),[('E.E','helper')])
            # Classes without supertypes outside the project see top-level functions with certainty.
            self.assertEqual({(a,b,c) for _,a,_,b,c in self.edges()},
                             {('C.C','helper','high'),('C.C','body','high'),('D','helper','high')})

    def linked(self, owner):
        return {(name,conf) for _,caller,_,name,conf in self.edges() if caller==owner}

    def test_typed_receivers_fields_constructors_locals_and_widget(self):
        self.put('lib/repo.dart','abstract class ProfileRepository { Future<void> saveProfile(int id); }\n'
                 'class Base { void hello() {} }\n'
                 'mixin Audit { void audit() {} }\n'
                 'class DriftRepo extends Base with Audit implements ProfileRepository {\n'
                 '  DriftRepo(); DriftRepo.memory();\n'
                 '  Future<void> saveProfile(int id) async { audit(); hello(); }\n}\n')
        self.put('lib/ctl.dart',"import 'repo.dart';\n"
                 'class Controller {\n'
                 '  final ProfileRepository repository;\n'
                 '  late final _local = DriftRepo.memory();\n'
                 '  Controller(this.repository);\n'
                 '  void toggle() {}\n'
                 '  Future<void> viaField() => repository.saveProfile(1);\n'
                 '  Future<void> viaThis() => this.repository.saveProfile(2);\n'
                 '  void viaLocal(DriftRepo given) { final made = DriftRepo(); given.hello(); made.audit(); _local.hello(); }\n'
                 '  void own() { toggle(); this.toggle(); }\n'
                 '}\n'
                 'class Panel extends StatefulWidget { final Controller controller; const Panel({super.key, required this.controller}); }\n'
                 'class _PanelState extends State<Panel> { void tap() { widget.controller.toggle(); setState(() {}); } }\n'
                 'void setState(Function f) {}\n')
        self.index()
        # The declared type gives the abstract method (high); dispatch can reach the implementation (medium).
        self.assertEqual(self.linked('Controller.viaField'),{('ProfileRepository.saveProfile','medium'),('DriftRepo.saveProfile','medium')})
        self.assertEqual(self.linked('Controller.viaThis'),self.linked('Controller.viaField'))
        self.assertEqual(self.linked('Controller.viaLocal'),{('Base.hello','high'),('Audit.audit','high'),('DriftRepo.DriftRepo','high')})
        self.assertEqual(self.linked('Controller.own'),{('Controller.toggle','high')})
        self.assertEqual(self.linked('DriftRepo.saveProfile'),{('Audit.audit','high'),('Base.hello','high')})
        self.assertEqual(self.linked('Controller'),{('DriftRepo.memory','high')})
        # widget is State<Panel>.widget; setState may be inherited from State, so the top-level one is only medium.
        self.assertEqual(self.linked('_PanelState.tap'),{('Controller.toggle','high'),('setState','medium')})

    def test_untyped_dynamic_shadowed_and_external_receivers_abstain(self):
        self.put('a.dart','class Repo { void run() {} }\n'
                 'class Holder { final Repo repo = Repo(); List<Repo> all = [];\n'
                 '  void shadow(dynamic repo) { repo.run(); }\n'
                 '  void untyped() { var x = make(); x.run(); }\n'
                 '  void listed() { all.first.run(); }\n'
                 '  void twice(bool b) { if (b) { final Repo v = Repo(); v.run(); }\n'
                 '    else { final v = 1; v.run(); } }\n'
                 '}\n'
                 'Repo make() => Repo();\n'
                 'class Outside extends External { void go() { field.run(); run(); } }\n')
        self.index()
        for owner in ('Holder.shadow','Holder.listed','Outside.go'):
            self.assertEqual(self.linked(owner),set(),owner)
        # Each block keeps its own declaration of v: only the Repo one links.
        self.assertEqual(self.linked('Holder.twice'),{('Repo','high'),('Repo.run','high')})
        self.assertEqual(self.rows('''SELECT c.line FROM edges e JOIN calls c ON c.id=e.call_id JOIN symbols s ON s.id=e.callee_id
                                      JOIN symbols o ON o.id=e.caller_id WHERE s.qname='Repo.run' AND o.qname='Holder.twice' '''),[(6,)])
        # make() declares Repo as its return type: the untyped variable takes it.
        self.assertEqual(self.linked('Holder.untyped'),{('make','high'),('Repo.run','high')})

    def test_cascades_if_null_closure_parameters_and_loop_elements(self):
        self.put('a.dart','class Log { void record(int e) {} void clear() {} }\n'
                 'class Row { Row touch() => this; }\n'
                 'void update(int n, Row Function(Row row) change) {}\n'
                 'void use(Log? given, List<Row> rows) {\n'
                 '  final log = Log()..record(1)..clear();\n'
                 '  final other = given ?? Log();\n'
                 '  other.record(2);\n'
                 '  update(1, (row) => row.touch());\n'
                 '  for (final r in rows) { r.touch(); }\n'
                 '}\n')
        self.index()
        self.assertEqual(self.linked('use'),{('Log','high'),('Log.record','high'),('Log.clear','high'),('update','high'),('Row.touch','high')})
        self.assertEqual(sorted(self.rows('''SELECT c.line FROM edges e JOIN calls c ON c.id=e.call_id JOIN symbols s ON s.id=e.callee_id
                                             WHERE s.qname IN ('Row.touch','Log.record')''')),[(5,),(7,),(8,),(9,)])

    def test_local_functions_are_symbols_with_their_own_calls(self):
        self.put('a.dart','int leaf()=>1;\n'
                 'class W { int build() { int paint(int p) => leaf(); int twice() { return paint(1) + paint(2); } return paint(0) + twice(); } }\n'
                 'void shadow() { var paint = (int p) => 0; paint(1); }\n')
        self.index()
        self.assertEqual(self.linked('W.build'),{('W.build.paint','high'),('W.build.twice','high')})
        self.assertEqual(self.linked('W.build.twice'),{('W.build.paint','high')})
        self.assertEqual(self.linked('W.build.paint'),{('leaf','high')})
        self.assertEqual(self.linked('shadow'),set())

    def test_output_folder_names_inside_source_roots_are_indexed(self):
        # lib/infrastructure/storage was silently skipped as if it were Laravel's storage folder.
        self.put('lib/infrastructure/storage/dirs.dart','int dirs()=>1;')
        self.put('lib/use.dart',"import 'infrastructure/storage/dirs.dart'; int use()=>dirs();")
        self.put('storage/logs/x.dart','int x()=>1;')
        self.put('build/gen.dart','int gen()=>1;')
        self.index()
        paths={p for (p,) in self.rows('SELECT path FROM files')}
        self.assertIn('lib/infrastructure/storage/dirs.dart',paths)
        self.assertFalse({'storage/logs/x.dart','build/gen.dart'} & paths)
        self.assertEqual(self.targets('use'),{('lib/infrastructure/storage/dirs.dart','dirs')})
        self.assertTrue(cg.skip_dir(['node_modules']) and cg.skip_dir(['lib','node_modules']))
        self.assertFalse(cg.skip_dir(['src','main','java','com','acme','build']))

    def test_local_function_in_another_block_does_not_hide_the_global_one(self):
        # Found on Flutter's own tests by comparing with the Dart analyzer.
        self.put('a.dart','int build() => 1;\n'
                 'void main() {\n'
                 '  group(() { build(); });\n'
                 '  group(() { int build() => 2; build(); });\n'
                 '}\n'
                 'void group(Function f) {}\n')
        self.index()
        rows=set(self.rows('''SELECT c.line,s.qname FROM edges e JOIN calls c ON c.id=e.call_id JOIN symbols s ON s.id=e.callee_id
                              WHERE c.name='build' '''))
        self.assertEqual(rows,{(3,'build'),(4,'main.build')})

    def test_unknown_mixin_stops_member_lookup(self):
        # Found on Flutter: `extends Base with OutsideMixin` must not send super.x() to Base.
        self.put('a.dart','class Base { void fill() {} }\n'
                 'class Item extends Base with OutsideMixin { void fill() { super.fill(); } void other() { fill2(); } }\n'
                 'void fill2() {}\n')
        self.index()
        self.assertEqual(self.linked('Item.fill'),set())
        self.assertEqual(self.linked('Item.other'),{('fill2','medium')})

    def test_return_types_typedef_records_aliases_and_loop_values(self):
        self.put('a.dart','class Repo { void run() {} }\n'
                 'class L { static L of(Object c) => L(); void hi() {} }\n'
                 'typedef Ports = ({Repo repo, L? labels});\n'
                 'typedef Same = Repo;\n'
                 'List<int> items() => [];\n'
                 'void use(Ports p, Same s) { final l = L.of(1); l.hi(); p.repo.run(); p.labels?.hi(); s.run();\n'
                 '  for (final i in items()) {} }\n')
        self.index()
        self.assertEqual(self.linked('use'),{('L.of','high'),('L.hi','high'),('Repo.run','high'),('items','high')})

    def test_calls_on_external_types_are_not_reported_as_gaps(self):
        self.put('lib/a.dart',"import 'package:flutter/material.dart';\n"
                 "class Repo { void save() {} void add(int x) {} }\n"
                 "class Page extends StatelessWidget {\n"
                 "  Widget build(BuildContext context) { Theme.of(context); final names = <int>[]; return Text(''); }\n"
                 "  void use(List<int> xs, Repo repo, dynamic any) { xs.add(1); repo.add(1); any.save(); }\n"
                 "}\n")
        self.index()
        with contextlib.closing(sqlite3.connect(self.root/'.code-graph/graph.db')) as db:
            external=dict(db.execute("SELECT c.recv_name,c.name FROM external_calls x JOIN calls c ON c.id=x.call_id").fetchall())
            coverage=cg.unlinked_by_language(db)['dart']
        self.assertEqual(external.get('xs'),'add');self.assertEqual(external.get('Theme'),'of')
        self.assertNotIn('repo',external);self.assertNotIn('any',external)
        self.assertEqual(coverage['unlinked_project_names'],1)   # any.save(): dynamic stays a gap

    def test_unlinked_calls_are_reported_by_index_and_impact(self):
        self.put('a.dart','class Repo { void save() {} }\n'
                 + ''.join(f'void use{i}(dynamic r) {{ r.save(); }}\n' for i in range(25)))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cg.cmd_index(argparse.Namespace(root=str(self.root),full=False))
        self.assertIn('warning: dart: 25 call sites use the name of a project function or method but are not linked',out.getvalue())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cg.cmd_impact(argparse.Namespace(root=str(self.root),target='Repo.save',file=False,depth=2,min_conf='medium',limit=40,json=False))
        self.assertIn('unlinked: 25 call sites use the same name',out.getvalue())
        self.assertIn('? a.dart:2 r.save  in use0',out.getvalue())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cg.cmd_impact(argparse.Namespace(root=str(self.root),target='Repo.save',file=False,depth=2,min_conf='medium',limit=40,json=True))
        self.assertEqual(json.loads(out.getvalue())['unlinked_same_name']['total'],25)

    def test_partial_import_target_and_duplicate_declarations_do_not_guess(self):
        self.put('bad.dart','int leaf()=>1; class Broken {')
        self.put('a.dart',"import 'bad.dart'; int use()=>leaf();")
        self.put('b.dart','int leaf()=>1; int leaf()=>2; int duplicate()=>leaf();')
        self.index()
        self.assertEqual(self.edges(),set())

    def test_outside_homonyms_and_generated_files_are_not_gaps(self):
        self.put('lib/a.dart',"import 'dart:io';\nimport 'package:flutter/material.dart';\nimport 'package:riverpod/riverpod.dart';\n"
                 "import 'package:sqlite3/sqlite3.dart';\n"
                 "class Repo { void watch() {} void create() {} void open() {} void initState() {} void record() {} }\n"
                 "final repoProvider = Provider<Repo>((ref) { ref.watch(otherProvider); return Repo(); });\n"
                 "class Page extends StatefulWidget { State<Page> createState() => _PageState(); }\n"
                 "class _PageState extends State<Page> {\n"
                 "  @override void initState() { super.initState(); }\n"
                 "  Widget build(BuildContext context) { final theme = Theme.of(context); theme.textTheme.labelSmall!.copyWith(); return Text(''); }\n"
                 "}\n"
                 "void files(Uri uri) { Directory.fromUri(uri).create(); sqlite3.open('x'); }\n"
                 "void outer(Repo log) { void inner() { log.record(); } inner(); }\n")
        self.put('lib/a.g.dart',"part of 'a.dart';\nvoid generated(dynamic d) { d.record(); }\n")
        self.index()
        self.assertEqual(self.linked('outer.inner'),{('Repo.record','high')})
        with contextlib.closing(sqlite3.connect(self.root/'.code-graph/graph.db')) as db:
            external={(r,n) for r,n in db.execute("SELECT c.recv_name,c.name FROM external_calls x JOIN calls c ON c.id=x.call_id")}
            coverage=cg.unlinked_by_language(db)['dart']
            generated=db.execute("SELECT f.path FROM generated_files g JOIN files f ON f.id=g.file_id").fetchall()
        for site in (('ref','watch'),('super','initState'),('Directory.fromUri()','create'),('sqlite3','open')):
            self.assertIn(site,external)
        self.assertEqual(generated,[('lib/a.g.dart',)])
        self.assertEqual((coverage['unlinked_project_names'],coverage['unlinked_in_generated']),(0,1))

    def test_generic_call_with_one_type_and_one_argument_is_a_call(self):
        # The grammar reads `x.m<T>(a)` as `(x.m < T) > (a)`; Dart has no chained comparison, so it is a call.
        self.put('lib/a.dart',"class Repo { T load<T>(int x) => throw 1; }\n"
                 "Future<void> f(Repo r) async { final a = await r.load<String>(1); final b = r.load<int>(2); final c = 1 < 2; }\n")
        self.index()
        with contextlib.closing(sqlite3.connect(self.root/'.code-graph/graph.db')) as db:
            loads=db.execute("SELECT count(*) FROM edges e JOIN calls c ON c.id=e.call_id WHERE c.name='load'").fetchone()[0]
        self.assertEqual(loads,2)

    def test_shared_exports_large_imports_and_null_aware_map_values(self):
        self.put('widgets.dart',"export 'text.dart';\n")
        self.put('material.dart',"export 'text.dart';\n")
        self.put('text.dart','class Text {\n  const Text(String s);\n}\n')
        self.put('huge.dart','class Huge {}\n' + '// padding\n' * 100_000)
        self.put('screen.dart',"import 'widgets.dart';\nimport 'material.dart';\nimport 'huge.dart';\n"
                 "Object build(String? name) {\n  final m = {'name': ?name};\n  return Text('x');\n}\n")
        self.index()
        found = {(caller,target,conf) for _,caller,_,target,conf in self.edges()}
        # one declaration exported by two imports; huge.dart (over 1 MB) is unread, not missing; `?name` is read
        self.assertIn(('build','Text.Text','high'),found)

    def test_dot_shorthands_and_null_aware_elements_are_read(self):
        source=("enum Status { idle, done }\n"
                "class Repo { void save() {} }\n"
                "class Box { Box({Object? radius, Object? align, List<Object>? items}); }\n"
                "Status first(Repo r, Object? maybe) {\n"
                "  r.save();\n"
                "  Box(radius: .circular(8), align: const .all(1), items: [?maybe, '.not ${.inner}']);\n"
                "  final ok = r!.toString() == '.x' ? .idle : .done; // .comment\n"
                "  return .idle;\n"
                "}\n")
        self.put('lib/a.dart',source)
        self.index()
        self.assertEqual(self.linked('first'),{('Repo.save','high'),('Box.Box','high')})
        with contextlib.closing(sqlite3.connect(self.root/'.code-graph/graph.db')) as db:
            shorthand=sorted(db.execute("SELECT name FROM calls WHERE recv='dart_shorthand'").fetchall())
            excluded=json.loads(db.execute("SELECT value FROM observations WHERE kind='dart.file'").fetchone()[0])['excluded']
        self.assertFalse(excluded)
        self.assertEqual(shorthand,[('all',),('circular',)])
        self.assertEqual(cg.LANGUAGE_ADAPTERS['dart']['shorthands'](b"a?.b; x!.y; [..xs]; f(1.5); g(.e); 'h(.s)'"),[b"a?.b; x!.y; [..xs]; f(1.5); g(.e); 'h(.s)'".index(b'.e)')])

    def test_parser_errors_report_partial_and_exclude_callers_targets_and_refs(self):
        # SDK 3.6 forms rejected by the pinned grammar. Test our error boundary,
        # not the parser bugs: a future grammar may accept any of these forms.
        forms={
            'library':'library;',
            'labels':'void probe(){outer:{break outer;} loop:while(true){break loop;}}',
            'abstract':'abstract class C { abstract void Function()? callback; }',
            'external':'class C { external int value; } external int value;',
            'named':'dynamic probe(dynamic f)=>f(get:1,set:2);',
            'record':'dynamic probe()=>();',
            'identifier':'void probe(){int set=1;}',
            'empty_for':'void probe(){for(int i=0;i<2;i++);}',
        }
        common='int leaf()=>1; int use()=>leaf(); dynamic ref()=>leaf;\n'
        self.put('control.dart',common)
        self.put('broken.dart',common+'class Broken {')
        for name in forms:
            self.put(f'import_{name}.dart',f"import '{name}.dart' as api; "
                     'int imported()=>api.leaf(); dynamic importedRef()=>api.leaf;')
        def facts():
            return [self.rows(sql+' ORDER BY 1,2,3,4') for sql in (
                '''SELECT f.path,s.qname,s.kind,s.sig,s.line,s.end_line FROM symbols s
                   JOIN files f ON f.id=s.file_id''',
                '''SELECT f.path,s.qname,c.name,c.line,c.recv,c.recv_name,c.nargs,c.dynamic
                   FROM calls c JOIN files f ON f.id=c.file_id JOIN symbols s ON s.id=c.caller_id''',
                '''SELECT f.path,s.qname,r.name,r.line,r.kind,r.receiver,g.path,t.qname
                   FROM symbol_refs r JOIN files f ON f.id=r.file_id JOIN symbols s ON s.id=r.owner_id
                   LEFT JOIN symbols t ON t.id=r.target_id LEFT JOIN files g ON g.id=t.file_id''',
                '''SELECT f.path,s.qname,o.kind,o.line,o.value FROM observations o
                   JOIN files f ON f.id=o.file_id JOIN symbols s ON s.id=o.owner_id''')]
        for include_forms in (True,False,True):
            with self.subTest(include_forms=include_forms):
                for name,form in forms.items():
                    source=(form+'\n'+common if name=='library' else common+form) if include_forms else common
                    self.put(name+'.dart',source)
                partial={p.name for p in self.root.glob('*.dart')
                         if cg.get_parser_for('dart').parse(p.read_bytes()).root_node.has_error}
                self.index()
                self.assertEqual(set(json.loads(dict(self.rows('SELECT k,v FROM meta'))['partial_paths'])),partial)
                # `library;` is a parse error the grammar recovers exactly: that file is still read.
                readable={name for name in forms if name+'.dart' not in partial or (name=='library' and include_forms)}
                eligible={'control.dart'}|{name+'.dart' for name in readable}
                expected={(path,'use',path,'leaf','high') for path in eligible}
                expected|={(f'import_{name}.dart','imported',name+'.dart','leaf','high')
                           for name in readable}
                self.assertEqual(self.edges(),expected)
                refs=set(self.rows('''SELECT f.path,s.qname,g.path,t.qname FROM symbol_refs r
                    JOIN symbols s ON s.id=r.owner_id JOIN symbols t ON t.id=r.target_id
                    JOIN files f ON f.id=s.file_id JOIN files g ON g.id=t.file_id'''))
                expected_refs={(path,'ref',path,'leaf') for path in eligible}
                expected_refs|={(f'import_{name}.dart','importedRef',name+'.dart','leaf')
                                for name in readable}
                self.assertEqual(refs,expected_refs)
                before=facts()
                self.index(full=True)
                self.assertEqual(facts(),before)
                self.assertEqual(self.edges(),expected)
                self.assertEqual(set(json.loads(dict(self.rows('SELECT k,v FROM meta'))['partial_paths'])),partial)

    def test_escape_symlink_and_uri_variants_do_not_read_external_targets(self):
        self.put('lib.dart','int leaf()=>1;')
        (self.root/'linked.dart').symlink_to(self.root/'lib.dart')
        for i,uri in enumerate(['../outside.dart','/absolute.dart','lib.dart?x','lib%2edart','linked.dart']):
            self.put(f'a{i}.dart',f"import '{uri}'; int use{i}()=>leaf();")
        self.index()
        self.assertEqual(self.edges(),set())
        self.assertNotIn(('linked.dart',),self.rows('SELECT path FROM files'))

    def test_incremental_import_changes_deletion_and_full_rebuild_agree(self):
        path=self.put('lib.dart','int leaf()=>1;')
        self.put('a.dart',"import 'lib.dart'; int use()=>leaf();")
        self.index();self.assertEqual(self.targets('use'),{('lib.dart','leaf')})
        self.put('a.dart',"import 'lib.dart' hide leaf; int use()=>leaf();")
        self.index();self.assertEqual(self.targets('use'),set())
        self.put('a.dart',"import 'lib.dart'; int use()=>leaf();")
        path.unlink();self.index();self.assertEqual(self.targets('use'),set())
        before=self.edges();self.index(full=True);self.assertEqual(self.edges(),before)

    def test_cli_mcp_search_source_spans_and_readonly(self):
        self.put('a.dart','int leaf()=>1;\nint use(){\n return leaf(); // dartneedle\n}\n')
        self.put('same.dart','int unrelated()=>1; String matched() /* doc */ =>"dartneedle";')
        self.index()
        with ProjectData(cg,self.root) as project:
            result=cg.search_module()['search'](project,'dartneedle',mode='lexical')
            self.assertIn('use',[item['symbol']['name'] for item in result['items']])
            self.assertNotIn('leaf',[item['symbol']['name'] for item in result['items']])
            self.assertIn('matched',[item['symbol']['name'] for item in result['items']])
            self.assertNotIn('unrelated',[item['symbol']['name'] for item in result['items']])
        path=self.root/'.code-graph/graph.db';before=path.read_bytes()
        request=dict(jsonrpc='2.0',id=1,method='tools/call',params=dict(name='cg_search',arguments=dict(query='dartneedle',mode='lexical')))
        command=[sys.executable,'-I',str(REPO/'scripts/cg.py'),'--root',str(self.root)]
        run=subprocess.run(command+['mcp'],input=json.dumps(request)+'\n',capture_output=True,text=True,timeout=20)
        self.assertEqual(run.returncode,0,run.stderr)
        result=json.loads(run.stdout)['result'];self.assertFalse(result['isError'])
        cli=subprocess.run(command+['search','dartneedle','--mode','lexical'],capture_output=True,text=True,timeout=20)
        self.assertEqual(cli.returncode,0,cli.stderr)
        self.assertEqual(json.loads(cli.stdout),json.loads(result['content'][0]['text']))
        self.assertEqual(before,path.read_bytes())

    def test_dart_resolution_error_rolls_back_graph_and_fts(self):
        self.put('a.dart','int leaf()=>1; int use()=>leaf();');self.index();before=self.edges()
        self.put('a.dart','int replacement()=>2;')
        caught=None
        with patch.dict(cg.LANGUAGE_ADAPTERS['dart'],DartLibraries=lambda db:(_ for _ in ()).throw(sqlite3.OperationalError('synthetic Dart error'))):
            try:self.index()
            except sqlite3.OperationalError as error:caught=error
        self.assertIsNotNone(caught)
        self.assertEqual(self.edges(),before)
        with contextlib.closing(sqlite3.connect(self.root/'.code-graph/graph.db',timeout=0)) as db:
            db.execute('BEGIN IMMEDIATE')
            self.assertEqual(db.execute("SELECT count(*) FROM search_fts WHERE search_fts MATCH 'replacement'").fetchone()[0],0)
            db.rollback()

    def test_engine_copy_isolation_and_dart_fingerprint_invalidation(self):
        engine=self.root.parent/'engine'
        shutil.copytree(REPO/'scripts',engine,ignore=shutil.ignore_patterns('__pycache__'))
        def load(path,name):
            spec=importlib.util.spec_from_file_location(name,path)
            module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            return module
        a=load(engine/'cg.py','dart_copy_a')
        self.put('a.dart','int leaf()=>1; int use()=>leaf();')
        with contextlib.redirect_stdout(io.StringIO()):a.cmd_index(argparse.Namespace(root=str(self.root),full=False))
        before=dict(self.rows('SELECT k,v FROM meta'))['analysis_fingerprint']
        adapter=engine/'language_dart.py'
        adapter.write_text(adapter.read_text()+"\nEXTENSIONS['.dartprobe']='dart'\n")
        b=load(engine/'cg.py','dart_copy_b')
        self.assertNotIn('.dartprobe',a.LANG_BY_EXT)
        self.assertIn('.dartprobe',b.LANG_BY_EXT)
        self.assertNotIn('.dartprobe',cg.LANG_BY_EXT)
        with contextlib.redirect_stdout(io.StringIO()):b.cmd_index(argparse.Namespace(root=str(self.root),full=False))
        self.assertNotEqual(before,dict(self.rows('SELECT k,v FROM meta'))['analysis_fingerprint'])
        self.assertEqual(self.targets('use'),{('a.dart','leaf')})


if __name__=='__main__':unittest.main()
