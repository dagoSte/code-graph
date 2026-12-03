"""Declared Java source subset, real indexing and public readonly consumers."""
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

REPO=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('cg_java_tests',REPO/'scripts/cg.py')
cg=importlib.util.module_from_spec(spec);spec.loader.exec_module(cg)
ProjectData=runpy.run_path(str(REPO/'scripts/project_data.py'))['ProjectData']


class Java(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory(prefix='cg-java-');self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name)/'project';self.root.mkdir()

    def put(self,path,source):
        target=self.root/path;target.parent.mkdir(parents=True,exist_ok=True);target.write_text(source);return target

    def index(self,full=False):
        with contextlib.redirect_stdout(io.StringIO()):cg.cmd_index(argparse.Namespace(root=str(self.root),full=full))

    def rows(self,sql):
        with contextlib.closing(sqlite3.connect(self.root/'.code-graph/graph.db')) as db:return db.execute(sql).fetchall()

    def edges(self):
        return set(self.rows('''SELECT f.path,a.qname,g.path,b.qname,e.conf FROM edges e
             JOIN symbols a ON a.id=e.caller_id JOIN symbols b ON b.id=e.callee_id
             JOIN files f ON f.id=a.file_id JOIN files g ON g.id=b.file_id'''))

    def targets(self,caller):
        return {(path,name) for _,owner,path,name,_ in self.edges() if owner==caller}

    def conf(self,caller):
        return {(name,conf) for _,owner,_,name,conf in self.edges() if owner==caller}

    def test_same_class_calls_and_overridden_methods_are_medium(self):
        self.put('App.java','class App {static int leaf(){return 1;} private int hidden(){return leaf();} '
                 'final int fixed(){return 1;} int virtual(){return 1;} '
                 'int drive(){return this.hidden()+fixed()+virtual();}} class Sub extends App {int virtual(){return 2;}}')
        self.index()
        self.assertEqual(self.conf('App.drive'),{('App.hidden','high'),('App.fixed','high'),('App.virtual','medium'),('Sub.virtual','medium')})
        self.assertEqual(self.targets('App.hidden'),{('App.java','App.leaf')})

    def test_typed_receivers_parameters_locals_fields_returns_casts_and_chains(self):
        self.put('app/Repo.java','package app; public class Repo {public Item load(int id){return new Item();} public void save(Item item){}}')
        self.put('app/Item.java','package app; public class Item {public Item next(){return this;} public int size(){return 1;}}')
        self.put('app/Service.java','package app; import java.util.List; class Service {private final Repo repo=new Repo(); '
                 'int run(Repo param, Object any, List<Item> items){Item local=param.load(1); var inferred=repo.load(2); '
                 'repo.save(local); return local.next().size()+inferred.size()+((Item)any).size()+items.get(0).size()+this.repo.load(3).size();} '
                 'int untyped(Object any){return any.hashCode();}}')
        self.index()
        self.assertEqual(self.conf('Service.run'),{('Repo.load','high'),('Repo.save','high'),('Item.next','high'),('Item.size','high')})
        self.assertEqual(self.rows("SELECT count(*) FROM edges e JOIN symbols b ON b.id=e.callee_id WHERE b.qname='Item.size'"),[(5,)])
        self.assertEqual(self.targets('Service.untyped'),set())

    def test_imports_fully_qualified_and_same_package_type_resolution(self):
        self.put('app/App.java','package app; import lib.Ops; class App {static int drive(){return Ops.leaf()+lib.Ops.leaf()+Local.leaf();}}')
        self.put('app/Local.java','package app; class Local {static int leaf(){return 1;}}')
        self.put('lib/Ops.java','package lib; public class Ops {public static int leaf(){return 2;}}')
        self.index()
        self.assertEqual(self.targets('App.drive'),{('lib/Ops.java','Ops.leaf'),('app/Local.java','Local.leaf')})
        self.assertEqual(self.rows('SELECT count(*) FROM edges'),[(3,)])

    def test_private_package_and_type_visibility(self):
        self.put('app/App.java','package app; import lib.Ops; import lib.Hidden; class App {static int drive(){return Ops.publicLeaf()+Ops.privateLeaf()+Ops.packageLeaf()+Hidden.leaf();}}')
        self.put('lib/Ops.java','package lib; public class Ops {public static int publicLeaf(){return 1;} private static int privateLeaf(){return 1;} static int packageLeaf(){return 1;}}')
        self.put('lib/Hidden.java','package lib; class Hidden {public static int leaf(){return 1;}}')
        self.index()
        self.assertEqual(self.targets('App.drive'),{('lib/Ops.java','Ops.publicLeaf')})

    def test_explicit_static_imports_and_external_or_wildcard_imports(self):
        self.put('lib/Ops.java','package lib; public class Ops {public static int leaf(){return 1;}}')
        self.put('app/Good.java','package app; import static lib.Ops.leaf; class Good {static int drive(){return leaf();}}')
        self.put('app/Unknown.java','package app; import static lib.Ops.leaf; import static external.Other.leaf; class Unknown {static int drive(){return leaf();}}')
        self.put('app/Wild.java','package app; import static lib.Ops.*; class Wild {static int drive(){return leaf();}}')
        self.index()
        self.assertEqual(self.conf('Good.drive'),{('Ops.leaf','high')})
        self.assertEqual(self.conf('Unknown.drive'),{('Ops.leaf','medium')})   # the external import may add an overload
        self.assertEqual(self.conf('Wild.drive'),{('Ops.leaf','high')})

    def test_overloads_follow_the_three_java_phases_and_unknown_arguments_stay_medium(self):
        self.put('App.java','class App {static int leaf(int x){return 1;} static int leaf(String x){return 2;} '
                 'static int drive(){return leaf(1);} static int count(){return 1;} static int count(int x){return 2;} static int use(){return count();} '
                 'static int box(long x){return 1;} static int box(Integer x){return 2;} static int boxing(){return box(1);} '
                 'static int many(Object x){return 1;} static int many(Object... x){return 2;} static int spread(){return many(1,2);} '
                 'static int nulls(){return leaf(null);} static int unknown(Object any){return leaf(mystery());}}')
        self.index()
        self.assertEqual(self.conf('App.drive'),{('App.leaf','high')})
        self.assertEqual(self.rows("SELECT b.line FROM edges e JOIN symbols a ON a.id=e.caller_id JOIN symbols b ON b.id=e.callee_id WHERE a.qname='App.drive'"),[(1,)])
        self.assertEqual(self.conf('App.use'),{('App.count','high')})
        self.assertEqual(self.conf('App.boxing'),{('App.box','high')})   # widening to long wins over boxing
        self.assertEqual(self.conf('App.spread'),{('App.many','high')})
        self.assertEqual(self.conf('App.nulls'),{('App.leaf','high')})   # null cannot become an int
        self.assertEqual(self.conf('App.unknown'),{('App.leaf','medium')})

    def test_inheritance_interfaces_and_implementations(self):
        self.put('App.java','class Base {static int leaf(){return 1;} int shared(){return 1;}} class App extends Base {static int own(){return 1;} int drive(){return own()+Base.leaf()+shared()+super.shared();}} '
                 'interface Contract {int leaf();} class Impl implements Contract {public int leaf(){return 2;} int self(){return leaf();}} '
                 'class Other {static int leaf(){return 1;} static int run(Contract x){return x.leaf();}}')
        self.index()
        self.assertEqual(self.conf('App.drive'),{('App.own','high'),('Base.leaf','high'),('Base.shared','high')})
        self.assertEqual(self.conf('Other.run'),{('Contract.leaf','medium'),('Impl.leaf','medium')})   # the object decides
        self.assertEqual(self.conf('Impl.self'),{('Impl.leaf','high')})

    def test_qualifier_shadowing_fields_parameters_locals_type_parameters_and_patterns(self):
        self.put('Ops.java','class Ops {static int leaf(){return 1;}}')
        self.put('App.java','class App {static int direct(){return Ops.leaf();} '
                 'static int param(Object Ops){return Ops.leaf();} '
                 'static int local(){Object Ops=null;return Ops.leaf();} '
                 'static <Ops> int generic(){return Ops.leaf();} '
                 'static int patterned(Object value){if(value instanceof String Ops){return Ops.leaf();}return 0;} '
                 'static int catching(){try{}catch(Exception Ops){return Ops.leaf();}return 0;}} '
                 'class Fields {Object Ops; int run(){return Ops.leaf();}}')
        self.index()
        self.assertEqual(self.targets('App.direct'),{('Ops.java','Ops.leaf')})
        for caller in ('App.param','App.local','App.generic','App.patterned','App.catching','Fields.run'):
            self.assertEqual(self.targets(caller),set(),caller)

    def test_variables_do_not_shadow_the_method_namespace(self):
        self.put('App.java','class App {static int leaf(){return 1;} static int drive(){int leaf=42;return leaf();}}')
        self.index();self.assertEqual(self.targets('App.drive'),{('App.java','App.leaf')})

    def test_nested_local_anonymous_and_lambda_scopes(self):
        self.put('Ops.java','class Ops {static int leaf(){return 1;}}')
        self.put('Mode.java','enum Mode {A {int run(){return Ops.leaf();}};}')
        self.put('App.java','class App {class Nested {int run(){return Ops.leaf();}} '
                 'static int local(){class Local {int run(){return Ops.leaf();}} return Ops.leaf();} '
                 'static void anonymous(){Object x=new Object(){int run(){return Ops.leaf();}};} '
                 'static void lambda(){java.util.function.Function<Object,Integer> f=(Ops)->Ops.leaf();}}')
        self.index()
        callers={owner for _,owner,_,name,_ in self.edges() if name=='Ops.leaf'}
        self.assertEqual(callers,{'App.Nested.run','App.local.Local.run','App.local','App.anonymous.<anonymous@1:172>.run','Mode.<anonymous@1:11>.run'})
        self.assertTrue(any('anonymous@' in q for q, in self.rows("SELECT qname FROM symbols WHERE kind='class'")))

    def test_method_references_are_not_calls_and_overloads_stay_unlinked(self):
        self.put('lib/Ops.java','package lib; public class Ops{public static int leaf(){return 1;}}')
        self.put('App.java','class App {static int leaf(){return 1;} private int hidden(){return 1;} '
                 'static int many(int x){return 1;} static int many(String x){return 2;} '
                 'void refs(){java.util.function.IntSupplier a=App::leaf; java.util.function.IntSupplier b=this::hidden; java.util.function.IntFunction<Integer> c=App::many; '
                 'java.util.function.IntSupplier d=new Other()::leaf; java.util.function.IntSupplier e=lib.Ops::leaf;}} class Other{int leaf(){return 1;}}')
        self.index()
        self.assertEqual(self.edges(),set())
        refs=self.rows('''SELECT a.qname,b.qname FROM symbol_refs r JOIN symbols a ON a.id=r.owner_id JOIN symbols b ON b.id=r.target_id''')
        self.assertEqual(set(refs),{('App.refs','App.leaf'),('App.refs','App.hidden'),('App.refs','Ops.leaf'),('App.refs','Other.leaf')})
        self.assertEqual(len(refs),4)

    def test_fields_static_and_instance_initializers_constructors_and_argument_calls(self):
        self.put('App.java','class App {static int leaf(){return 1;} static int seed=leaf(); static {leaf();} {leaf();} '
                 'App(){this(leaf());} App(int x){super();leaf();} static Object make(){return new App(leaf());}}')
        for full in (False,True):
            self.index(full=full)
            self.assertEqual(self.targets('App'),{('App.java','App.leaf')})
            self.assertEqual(self.targets('App.make'),{('App.java','App.leaf'),('App.java','App.App')})
            self.assertEqual(self.rows("SELECT count(*) FROM calls WHERE recv LIKE 'java_constructor %'"),[(3,)])
            self.assertEqual(self.rows("SELECT count(*) FROM calls WHERE name='leaf'"),[(6,)])

    def test_initializer_qualifiers_respect_local_shadowing(self):
        self.put('Ops.java','class Ops {static int leaf(){return 1;}}')
        self.put('App.java','class App {static {Object Ops=null; Ops.leaf();}}')
        self.index();self.assertEqual(self.edges(),set())

    def test_static_imported_values_obscure_same_file_types(self):
        self.put('app/App.java','package app; import static other.Holder.Ops; class Ops{static int leaf(){return 1001;}} '
                 'public class App{static int run(){return Ops.leaf();} public static void main(String[]args){System.out.println(run());}}')
        self.put('other/Holder.java','package other; public class Holder{public static final Node Ops=new Node(); '
                 'public static final class Node{public int leaf(){return 2;}}}')
        for full in (False,True):
            self.index(full=full);self.assertEqual(self.targets('App.run'),{('other/Holder.java','Holder.Node.leaf')})
            self.assertEqual(self.targets('App.main'),{('app/App.java','App.run')})

    def test_enum_constant_argument_lambdas_keep_their_parameter_bindings(self):
        self.put('App.java','class Ops{static int leaf(){return 1001;}} class Node{int leaf(){return 2;}} '
                 'enum E{A(Ops -> Ops.leaf()); final java.util.function.ToIntFunction<Node> fn; '
                 'E(java.util.function.ToIntFunction<Node> fn){this.fn=fn;} static int run(){return A.fn.applyAsInt(new Node());}} '
                 'public class App{public static void main(String[]args){System.out.println(E.run());}}')
        for full in (False,True):
            self.index(full=full);self.assertEqual(self.targets('E'),{('App.java','E.E')})   # the constant runs the constructor
            self.assertEqual(self.targets('App.main'),{('App.java','E.run')})

    def test_records_enums_interfaces_and_annotations_are_searchable(self):
        self.put('Shapes.java','record Row(int n){static int leaf(){return 1;}} '
                 'enum Mode{A; static int leaf(){return 1;}} '
                 'interface Api{static int leaf(){return 1;}} @interface Mark{int value();} '
                 'class Shapes{static int run(){return Row.leaf()+Mode.leaf()+Api.leaf();}}')
        self.index()
        self.assertEqual(self.targets('Shapes.run'),{('Shapes.java','Row.leaf'),('Shapes.java','Mode.leaf'),('Shapes.java','Api.leaf')})

    def test_implicit_record_accessors_and_constructor_references_pick_constructors(self):
        self.put('R.java','record R(int value) {static int value(int x){return 99;} int run(){return value();}}')
        self.put('C.java','class C{C(){} static int C(){return 99;} void refs(){java.util.function.Supplier<C> make=C::new;}}')
        self.index();self.assertEqual(self.edges(),set())
        self.assertEqual(self.rows("SELECT b.qname,b.line FROM symbol_refs r JOIN symbols b ON b.id=r.target_id"),[('C.C',1)])
        self.assertEqual(self.rows("SELECT count(*) FROM symbols WHERE qname='C.C'"),[(2,)])

    def test_source_roots_modules_duplicates_and_other_languages(self):
        self.put('main/app/App.java','package app; import lib.Ops; class App{static int drive(){return Ops.leaf();}}')
        self.put('other/lib/Ops.java','package lib; public class Ops{public static int leaf(){return 1;}}')
        self.put('leaf.py','def leaf():return 1')
        self.index();self.assertEqual(self.conf('App.drive'),{('Ops.leaf','medium')})   # another source root: maybe not this build
        self.put('main/lib/Ops.java','package lib; public class Ops{public static int leaf(){return 1;}}')
        self.index();self.assertEqual(self.targets('App.drive'),{('main/lib/Ops.java','Ops.leaf')})
        self.put('main/lib/Duplicate.java','package lib; class Ops{static int leaf(){return 2;}}')
        self.index();self.assertEqual(self.edges(),set())

    def test_tests_reach_main_sources_of_the_same_module(self):
        self.put('core/src/main/java/lib/Ops.java','package lib; public class Ops{public int leaf(){return 1;}}')
        self.put('core/src/test/java/lib/OpsTest.java','package lib; class OpsTest{void check(){new Ops().leaf();}}')
        self.put('web/src/main/java/app/App.java','package app; import lib.Ops; class App{int run(Ops ops){return ops.leaf();}}')
        self.index()
        self.assertEqual(self.conf('OpsTest.check'),{('Ops.leaf','high')})
        self.assertEqual(self.conf('App.run'),{('Ops.leaf','medium')})

    def test_generics_type_arguments_and_jdk_containers(self):
        self.put('Box.java','import java.util.*; class Item{int size(){return 1;}} class Box<T>{T value; T get(){return value;} '
                 'static <U> U same(U value){return value;} static <U> Box<U> of(U value){return new Box<>();} '
                 'int run(Box<Item> box, Map<String,Item> map, Optional<Item> opt, Box raw){return box.get().size()+box.value.size()+same(new Item()).size()'
                 '+map.get("k").size()+opt.get().size()+of(new Item()).get().hashCode()+((Item)raw.get()).size();} '
                 'int each(List<Item> items, Item[] array){int n=0;\n for(var item:items)n+=item.size();\n for(Item item:array)n+=item.size(); return n;}}')
        self.index()
        self.assertEqual(self.rows("SELECT count(*) FROM edges e JOIN symbols a ON a.id=e.caller_id JOIN symbols b ON b.id=e.callee_id WHERE a.qname='Box.run' AND b.qname='Item.size' AND e.conf='high'"),[(6,)])
        self.assertEqual(self.rows("SELECT count(*) FROM edges e JOIN symbols a ON a.id=e.caller_id JOIN symbols b ON b.id=e.callee_id WHERE a.qname='Box.each' AND b.qname='Item.size'"),[(2,)])

    def test_implicit_super_constructors_and_anonymous_types(self):
        self.put('App.java','class Base{Base(){}} class Child extends Base{Child(int x){}} class Plain extends Base{} '
                 'interface Job{int go();} class App{int run(){return new Job(){public int go(){return 1;} public int extra(){return 2;}}.extra();}}')
        self.index()
        self.assertEqual(self.conf('Child.Child'),{('Base.Base','high')})
        self.assertEqual(self.conf('Plain'),{('Base.Base','high')})
        self.assertEqual(self.conf('App.run'),{('App.run.<anonymous@1:141>.extra','high')})

    def test_unlinked_unless_the_receiver_is_typed(self):
        self.put('App.java','import java.util.function.Function; class Item{int size(){return 1;}} class App{'
                 'int run(Function<Item,Item> f, Item item){return f.apply(item).size();} '
                 'int lambda(java.util.List<Item> items){return items.stream().mapToInt(x -> x.size()).sum();}}')
        self.index()
        self.assertEqual(self.targets('App.run'),set());self.assertEqual(self.targets('App.lambda'),set())

    def test_calls_on_external_types_are_counted_apart_from_gaps(self):
        self.put('App.java','import java.util.*; class Item{int size(){return 1;}} class App{'
                 'int run(List<String> names, Object any){names.add("x"); new ArrayList<String>().size(); return names.size()+any.hashCode()+mystery.size();}}')
        self.index()
        external={name for name, in self.rows("SELECT c.name FROM external_calls x JOIN calls c ON c.id=x.call_id")}
        self.assertEqual(external,{'add','size','<init>','hashCode'})
        coverage=cg.unlinked_by_language(sqlite3.connect(self.root/'.code-graph/graph.db'))['java']
        self.assertEqual((coverage['external_receivers'],coverage['unlinked_project_names']),(5,1))   # mystery.size() is a gap

    def test_type_names_and_static_type_imports_obscure_package_qualifiers(self):
        self.put('lib/Ops.java','package lib; public class Ops{public static int leaf(){return 1;}}')
        self.put('app/App.java','package app; class lib{static class Ops{static int leaf(){return 2;}}} class App{static int run(){return lib.Ops.leaf();}}')
        self.put('app/Local.java','package app; class Local{static int leaf(){return 1;}}')
        self.put('app/Imported.java','package app; import static external.Outer.Local; class Imported{static int run(){return Local.leaf();}}')
        self.index()
        self.assertEqual(self.targets('App.run'),{('app/App.java','lib.Ops.leaf')})   # the type lib obscures the package lib
        self.assertEqual(self.targets('Imported.run'),set())

    def test_module_boundaries_invalidate_freshness_even_when_ignored_or_symlinked(self):
        subprocess.run(['git','init','-q',str(self.root)],check=True,capture_output=True)
        self.put('.gitignore','src/module-info.java\n')
        self.put('src/app/App.java','package app; import lib.Ops; class App{static int drive(){return Ops.leaf();}}')
        self.put('src/lib/Ops.java','package lib; public class Ops{public static int leaf(){return 1;}}')
        self.index();self.assertEqual(self.targets('App.drive'),{('src/lib/Ops.java','Ops.leaf')})
        boundary=self.put('src/module-info.java','module app {}')
        with self.assertRaisesRegex(ValueError,'Configurations'):
            with ProjectData(cg,self.root):pass
        self.index();self.assertEqual(self.targets('App.drive'),{('src/lib/Ops.java','Ops.leaf')})   # one module: same binding
        boundary.unlink();self.index();self.assertTrue(self.edges())
        outside=self.root.parent/'outside.java';outside.write_text('module app {}');boundary.symlink_to(outside)
        with self.assertRaisesRegex(ValueError,'Configurations'):
            with ProjectData(cg,self.root):pass

    def test_unicode_escapes_partial_files_and_symlinks_never_supply_targets(self):
        self.put('App.java','class App{static int run(){return Ops.leaf();}}')
        self.put('Ops.java','class Ops{static int leaf(){return 1;} String value="\\u0041";}')
        self.index();self.assertEqual(self.targets('App.run'),{('Ops.java','Ops.leaf')})   # a letter escape changes no syntax
        self.put('Ops.java','class Ops{static int leaf(){return 1;} // \\u000a int broken(){}\n}')
        self.index();self.assertEqual(self.edges(),set())
        self.put('Ops.java','class Ops{static int leaf(){return 1;} class Broken{')
        self.index();self.assertEqual(self.edges(),set())
        (self.root/'Ops.java').unlink();(self.root/'Ops.java').symlink_to(self.root/'App.java');self.index();self.assertEqual(self.edges(),set())

    def test_incremental_target_delete_and_full_rebuild_agree(self):
        self.put('App.java','class App{static int drive(){return Ops.leaf();}}')
        path=self.put('Ops.java','class Ops{static int leaf(){return 1;}}');self.index();self.assertTrue(self.edges())
        path.write_text('class Ops{static int changed(){return 2;}}');self.index();self.assertEqual(self.edges(),set())
        path.unlink();self.index();before=self.edges();self.index(full=True);self.assertEqual(before,self.edges())

    def test_cli_mcp_search_complete_spans_and_readonly(self):
        self.put('App.java','class App {static int unrelated(){return 1;} static int matched(){\n return 2; // javaneedle\n}}')
        self.index()
        with ProjectData(cg,self.root) as project:
            result=cg.search_module()['search'](project,'javaneedle',mode='lexical')
            names=[item['symbol']['name'] for item in result['items']]
            self.assertIn('App.matched',names);self.assertNotIn('App.unrelated',names)
        path=self.root/'.code-graph/graph.db';before=path.read_bytes()
        command=[sys.executable,'-I',str(REPO/'scripts/cg.py'),'--root',str(self.root)]
        request=dict(jsonrpc='2.0',id=1,method='tools/call',params=dict(name='cg_search',arguments=dict(query='javaneedle',mode='lexical')))
        run=subprocess.run(command+['mcp'],input=json.dumps(request)+'\n',text=True,capture_output=True,timeout=20)
        self.assertEqual(run.returncode,0,run.stderr);result=json.loads(run.stdout)['result'];self.assertFalse(result['isError'])
        cli=subprocess.run(command+['search','javaneedle','--mode','lexical'],text=True,capture_output=True,timeout=20)
        self.assertEqual(cli.returncode,0,cli.stderr);self.assertEqual(json.loads(cli.stdout),json.loads(result['content'][0]['text']))
        self.assertEqual(before,path.read_bytes())

    def test_config_failure_rolls_back_graph_and_fts_and_releases_writer(self):
        self.put('App.java','class App{static int leaf(){return 1;} static int run(){return leaf();}}');self.index();before=self.edges()
        self.put('App.java','class App{static int replacement(){return 1;}}')
        def fail(db,*args):raise sqlite3.OperationalError('synthetic Java config failure')
        with patch.dict(cg.LANGUAGE_ADAPTERS['java'],store_config=fail):
            with self.assertRaisesRegex(sqlite3.Error,'synthetic'):self.index()
        self.assertEqual(before,self.edges())
        with contextlib.closing(sqlite3.connect(self.root/'.code-graph/graph.db',timeout=0)) as db:
            db.execute('BEGIN IMMEDIATE');self.assertEqual(db.execute("SELECT count(*) FROM search_fts WHERE search_fts MATCH 'replacement'").fetchone()[0],0);db.rollback()

    def test_engine_copy_isolation_and_java_fingerprint_invalidation(self):
        engine=self.root.parent/'engine';shutil.copytree(REPO/'scripts',engine,ignore=shutil.ignore_patterns('__pycache__'))
        def load(name):
            spec=importlib.util.spec_from_file_location(name,engine/'cg.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
        a=load('java_copy_a');self.put('App.java','class App{static int leaf(){return 1;} static int run(){return leaf();}}')
        with contextlib.redirect_stdout(io.StringIO()):a.cmd_index(argparse.Namespace(root=str(self.root),full=False))
        before=dict(self.rows('SELECT k,v FROM meta'))['analysis_fingerprint']
        path=engine/'language_java.py';path.write_text(path.read_text()+"\nEXTENSIONS['.javaprobe']='java'\n")
        b=load('java_copy_b');self.assertNotIn('.javaprobe',a.LANG_BY_EXT);self.assertIn('.javaprobe',b.LANG_BY_EXT);self.assertNotIn('.javaprobe',cg.LANG_BY_EXT)
        with contextlib.redirect_stdout(io.StringIO()):b.cmd_index(argparse.Namespace(root=str(self.root),full=False))
        self.assertNotEqual(before,dict(self.rows('SELECT k,v FROM meta'))['analysis_fingerprint'])
        self.assertEqual(self.targets('App.run'),{('App.java','App.leaf')})


if __name__=='__main__':unittest.main()
