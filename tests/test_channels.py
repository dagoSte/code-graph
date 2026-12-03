"""Flutter platform channels: Dart invokeMethod linked to Swift, Kotlin and Java handlers; Kotlin declarations."""
import argparse
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('cg_channel_tests', REPO/'scripts/cg.py')
cg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cg)

DART = """import 'package:flutter/services.dart';
class Speech {
  static const _channel = MethodChannel('app/speech');
  Future<bool> available() async => await _channel.invokeMethod<bool>('availability') ?? false;
  Future<void> listen() async {
    await _channel
        .invokeMapMethod<String, Object?>('listen', {'mode': 'x'});
  }
  Future<void> stop(String method) => _channel.invokeMethod<void>(method);
  Future<void> once() => const MethodChannel('app/other').invokeMethod('ping');
}
"""
SWIFT = """import Flutter
final class SpeechEntry {
  func register(with messenger: FlutterBinaryMessenger) {
    let channel = FlutterMethodChannel(name: "app/speech", binaryMessenger: messenger)
    channel.setMethodCallHandler { call, result in
      switch call.method {
      case "availability":
        result(true)
      case "listen":
        listen(result)
      case "stop", "cancel":
        result(nil)
      default:
        result(FlutterMethodNotImplemented)
      }
    }
  }
  private func listen(_ result: @escaping FlutterResult) {}
}
"""
KOTLIN = """package app
import io.flutter.plugin.common.MethodChannel
class SpeechEntry(messenger: BinaryMessenger) {
    private val channel = MethodChannel(messenger, "app/speech")
    fun register() {
        channel.setMethodCallHandler { call, result ->
            when (call.method) {
                "availability" -> availability(result)
                "listen" -> {
                    listen(result)
                }
                else -> result.notImplemented()
            }
        }
    }
    fun unregister() { channel.setMethodCallHandler(null) }
    private fun availability(result: MethodChannel.Result) {}
    private fun listen(result: MethodChannel.Result) {}
    companion object { fun make() = 1 }
}
"""
JAVA = """package app;
import io.flutter.plugin.common.MethodChannel;
public class Other {
  void register(BinaryMessenger messenger) {
    new MethodChannel(messenger, "app/other").setMethodCallHandler((call, result) -> {
      if (call.method.equals("ping")) { pong(result); }
    });
  }
  private void pong(MethodChannel.Result result) {}
}
"""


class Channels(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='cg-channels-'); self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for path, text in (('lib/speech.dart', DART), ('ios/Runner/SpeechEntry.swift', SWIFT),
                           ('android/app/src/main/kotlin/app/SpeechEntry.kt', KOTLIN), ('android/app/src/main/java/app/Other.java', JAVA)):
            target = self.root/path; target.parent.mkdir(parents=True, exist_ok=True); target.write_text(text)
        with contextlib.redirect_stdout(io.StringIO()):
            cg.cmd_index(argparse.Namespace(root=str(self.root), full=False))

    def rows(self, sql):
        with contextlib.closing(sqlite3.connect(self.root/'.code-graph/graph.db')) as db:
            return db.execute(sql).fetchall()

    def test_dart_calls_reach_the_native_function_that_answers(self):
        edges = set(self.rows("""SELECT a.qname,b.qname,g.lang,e.conf FROM edges e JOIN symbols a ON a.id=e.caller_id
            JOIN symbols b ON b.id=e.callee_id JOIN files f ON f.id=a.file_id JOIN files g ON g.id=b.file_id
            WHERE f.lang='dart' AND g.lang!='dart'"""))
        self.assertEqual(edges, {('Speech.available', 'SpeechEntry.register', 'swift', 'medium'),
                                 ('Speech.available', 'SpeechEntry.availability', 'kotlin', 'medium'),
                                 ('Speech.listen', 'SpeechEntry.listen', 'swift', 'medium'),
                                 ('Speech.listen', 'SpeechEntry.listen', 'kotlin', 'medium'),
                                 ('Speech.once', 'Other.pong', 'java', 'medium')})

    def test_routes_report_calls_and_handlers_nobody_calls(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cg.cmd_routes(argparse.Namespace(root=str(self.root), unlinked=False, json=True, limit=50))
        channels = json.loads(out.getvalue())['platform_channels']
        self.assertEqual(sorted(c['method'] for c in channels['calls']), ['availability', 'listen', 'ping'])
        self.assertEqual(sorted(h['method'] for h in channels['handlers_without_dart_call']), ['cancel', 'stop'])

    def test_kotlin_declarations_are_symbols_without_calls(self):
        self.assertEqual(sorted(self.rows("SELECT s.qname,s.kind FROM symbols s JOIN files f ON f.id=s.file_id WHERE f.lang='kotlin' AND s.kind!='module'")),
                         [('SpeechEntry', 'class'), ('SpeechEntry.Companion', 'class'), ('SpeechEntry.Companion.make', 'method'),
                          ('SpeechEntry.availability', 'method'), ('SpeechEntry.listen', 'method'), ('SpeechEntry.register', 'method'),
                          ('SpeechEntry.unregister', 'method')])
        self.assertEqual(self.rows("SELECT count(*) FROM calls c JOIN files f ON f.id=c.file_id WHERE f.lang='kotlin'"), [(0,)])


ROUTES_APP = """import 'package:flutter/material.dart';
class HomeScreen extends StatelessWidget {
  const HomeScreen({super.key});
  static const routeName = '/';
  void open(BuildContext context, String route) => Navigator.of(context).pushNamed<void>(route);
  Widget build(BuildContext context) => TextButton(onPressed: () => open(context, FormScreen.routeName), child: Text(Panel.panelRoute));
}
class FormScreen extends StatelessWidget {
  const FormScreen({super.key});
  static const routeName = '/form';
  Widget build(BuildContext context) => TextButton(onPressed: () => Navigator.pushNamed(context, '/about'), child: const Text('x'));
}
class AboutScreen extends StatelessWidget { Widget build(BuildContext context) => const Text('a'); }
class Panel { static const panelRoute = '/panel'; }
Widget panel(BuildContext c) => const Text('p');
class App extends StatelessWidget {
  final bool on = true;
  Widget build(BuildContext context) => MaterialApp(routes: {
    HomeScreen.routeName: (_) => const HomeScreen(),
    if (on) ...{
      FormScreen.routeName: (_) => const FormScreen(),
      '/about': (context) => MaterialPageRoute(builder: (_) => AboutScreen()).builder(context),
      Panel.panelRoute: (c) => panel(c),
    },
  });
}
"""


class Routes(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='cg-routes-'); self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        target = self.root/'lib/app.dart'; target.parent.mkdir(parents=True); target.write_text(ROUTES_APP)
        with contextlib.redirect_stdout(io.StringIO()):
            cg.cmd_index(argparse.Namespace(root=str(self.root), full=False))

    def test_opening_a_route_reaches_the_screen_registered_for_it(self):
        with contextlib.closing(sqlite3.connect(self.root/'.code-graph/graph.db')) as db:
            edges = set(db.execute("""SELECT a.qname,b.qname,e.conf FROM edges e JOIN symbols a ON a.id=e.caller_id
                JOIN symbols b ON b.id=e.callee_id WHERE b.qname IN ('FormScreen.FormScreen','AboutScreen','Panel','HomeScreen.HomeScreen')"""))
        self.assertIn(('HomeScreen.build', 'FormScreen.FormScreen', 'medium'), edges)
        self.assertIn(('FormScreen.build', 'AboutScreen', 'medium'), edges)
        self.assertIn(('HomeScreen.build', 'Panel', 'medium'), edges)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cg.cmd_routes(argparse.Namespace(root=str(self.root), unlinked=False, json=True, limit=50))
        routes = {r['route']: r['screens'] for r in json.loads(out.getvalue())['flutter_routes']}
        self.assertEqual(routes, {'/': ['HomeScreen'], '/form': ['FormScreen'], '/about': ['AboutScreen'], '/panel': ['Panel']})


if __name__ == '__main__':
    unittest.main()
