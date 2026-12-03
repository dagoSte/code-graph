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


if __name__ == '__main__':
    unittest.main()
