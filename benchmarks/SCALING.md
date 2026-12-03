# Static indexing at scale

This experiment measures the current engine (index format 1.7.0, with calls resolved
from declared types in all eight languages). Inputs are copied and hashed before
measurement; analyzed sources are never imported, compiled or executed. SDK source coverage is not a language conformance or precision score.

The runner is [`scale.py`](scale.py). Each workload gets a separate Python worker,
one full index, one unchanged index and one index after appending a comment to one
file. Constructor instrumentation counts parsed files. Query measurements include
a fresh readonly reader, freshness checks, search and close; three samples use the
warm OS cache and exclude HTTP. Peak RSS covers the worker's lifetime, including
engine loading, all index phases and queries. It is not the memory of the desktop
app or total system memory. No cache flush, repeated indexing average or statistical
significance is claimed. Every worker has a 600-second deadline; failures and missing
measurements remain in the receipt.

Generated inputs alternate Python, PHP, TypeScript, Go, Dart, Java, Swift and SQLite
SQL. They contain simple declarations and same-file calls, not realistic dependency
or type complexity. SQL contributes declarations and resource observations, not call
edges. Swift contributes function declarations and local variables. Exact declaration
and call counts are fixed by the generator. The recorded target audit additionally
compares caller file/name, target file/name and confidence as a multiset, after the
incremental phase. This checks the generated pattern only; it does not establish
accuracy on SDK sources or arbitrary code.

## Results, 3 December 2026

Host: macOS 27.2, ARM64, Python 3.13.14. Times are single observations on a running
desktop; background activity is not controlled. Query columns are medians of three
samples of one deterministic symbol query, not a query-distribution study.

| Input (source lines) | Indexed files | Full s | Unchanged s | One-file change s | Peak MiB | Lexical / hybrid ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Generated 10,000 | 62 | 0.3598 | 0.0886 | 0.1333 | 64.3 | 26.362 / 26.220 |
| Generated 100,110 | 623 | 2.6742 | 0.2450 | 0.5461 | 137.0 | 44.978 / 49.002 |
| Dart SDK 208,759 | 433 | 5.7700 | 0.2215 | 1.0004 | 192.3 | 66.056 / 71.176 |
| Generated 1,000,091 | 6,226 | 28.8541 | 1.6157 | 5.1585 | 876.4 | 235.467 / 250.352 |
| Go SDK 2,242,676 | 7,078 | 55.3416 | 3.3364 | 9.5167 | 1,267.8 | 777.713 / 995.989 |

Every workload parsed zero files on the unchanged index and one file after the comment
change; unchanged content revisions remained stable. The three generated workloads had
zero partial files and exact expected declaration/call counts. The post-incremental
audit found respectively 2,145, 21,294 and 212,472 expected call relationships, with
zero missing/unexpected target tuples. SQL has no call edges.

The Dart capture contains 425 Dart and 8 JavaScript files, with 29 partial files; the
Go capture 7,077 Go files and one Python file, with 65 partial files. Their query
samples report `partial`. The resolved callsites (13,157 of 34,934 registered Dart
calls, 189,664 of 602,555 Go calls) are coverage counts of SDK sources, which call
mostly outside themselves and into runtime intrinsics; precision and recall are
measured separately against each compiler (see the README).

The [receipt](scaling.json) contains every sample, the source snapshot hashes, the
engine script hashes and the target audit. The two real-source captures use the
public SDK archives:

| Capture | Version | Archive SHA-256 | License |
| --- | --- | --- | --- |
| Go `src` | go1.27.4, darwin/arm64 | `91a44a2b8a716600ad94a4f143e156116620db8828086a6e3602291be9bd0bb4` | Go BSD license |
| Dart `lib` | 3.6.2, macOS/arm64 | `453bbfa3d73f28e090b644268e2c809b899d11a3a6507874715e1a4042166295` | Dart BSD license |

Archive origins: [Go](https://go.dev/dl/go1.27.4.darwin-arm64.tar.gz) and
[Dart](https://storage.googleapis.com/dart-archive/channels/stable/release/3.6.2/sdk/dartsdk-macos-arm64-release.zip).
The benchmark neither downloads nor runs an SDK. Only eligible source/configuration
files are copied, preserving the indexer's size, ignore and path rules.

## Reproduce

```sh
.venv/bin/python -I benchmarks/scale.py --skill-root . \
  --output /tmp/scale.json --work-dir /tmp/new-scale-run \
  --lines 10000 100000 1000000 \
  --real-project go-stdlib /path/to/go/src \
  --real-project dart-sdk /path/to/dart-sdk/lib --timeout 600
```

The work directory must be new. It preserves input hash maps, per-worker receipts
and indexed copies, including failed workloads. A fresh run measures the current
machine/engine, so compare engine and input hashes before comparing times. Sources
and local absolute paths are not part of the published result.

The generated target audit can be reproduced against each retained generated copy
(replace the path with its retained directory). This compares identities, not only totals:

```python
from collections import Counter
from pathlib import Path
import sqlite3

root = Path('/tmp/new-scale-run/0').resolve()
expected = Counter()
for path in root.rglob('unit*'):
    if not path.is_file() or path.suffix == '.sql':
        continue
    unit = int(path.stem.removeprefix('unit'))
    file = path.relative_to(root).as_posix()
    expected.update((file, f'bench{unit*40+i}', file, f'bench{unit*40+i-1}', 'high')
                    for i in range(1, 40))
with sqlite3.connect((root / '.code-graph/graph.db').as_uri() + '?mode=ro', uri=True) as db:
    actual = Counter(db.execute('''SELECT cf.path,c.name,tf.path,t.name,e.conf
        FROM edges e JOIN symbols c ON c.id=e.caller_id
        JOIN symbols t ON t.id=e.callee_id JOIN files cf ON cf.id=c.file_id
        JOIN files tf ON tf.id=t.file_id'''))
assert actual == expected, (expected-actual, actual-expected)
```

## Grammar investigation (13 November 2026)

The package update was investigated on the original captured source bytes in a
separate environment. The table describes **raw parser coverage**, not a new
performance run, compiler validation, or a new production benchmark. These parsed
sets contain 425 Dart sources and 7,034 Go sources respectively; auxiliary
JavaScript/Python files in the earlier index workloads are not counted here.

| Candidate | Source files | Partial, shipped grammar | Partial with candidate | Disposition |
|---|---:|---:|---:|---|
| `tree-sitter-go` 0.25.0 | 7,034 | 65 | 65 | All 7,034 named trees identical; no dependency added |
| `tree-sitter-dart` 0.1.0 | 425 | 29 | 0 | Rejected: call extraction regresses on previously complete input |
| `tree-sitter-language-pack` 1.25.0 | Not run | — | — | Excluded: parser downloads at runtime and Python 3.11+ requirement |

The per-source SHA-256 maps match before and after. Their JSON map fingerprints
(sorted keys, standard separators) are
`021255ec27a277f9a3f62b790a231b75cbd8ecb9ab42bffc5bec207307db2b86`
for Go and
`88768dca529310b05da9cda1ec155cbcbf22ff6a7bfdfe5d0b1f07bd8336f760`
for Dart. They identify these parsed source sets, not the larger workload manifests.

The Dart wheel was verified against an independent build of upstream commit
`a9bdfa3db2fbc9b9f12c93450d04a671f33a5102`: complete trees, positions and fields
match on all 425 SDK sources, static/oracle fixtures, and inputs generated by the
51 Dart/package tests. Nevertheless, two callsites disappear from previously
complete SDK files. A minimal `leaf<()>` example loses its resolved call while
remaining syntactically complete. See [Dart provenance and per-file deltas](../docs/DART.md#candidate-grammar-rejected-after-source-verification).
The [65-file Go diagnosis](../docs/GO.md#sdk-grammar-investigation-13-november-2026)
distinguishes parser gaps, negative test fixtures and non-source templates.

Production remains on language-pack 0.13.0 and tree-sitter 0.25.2; the reduction to
zero Dart parser errors is **not shipped** and must not be presented as production
coverage. No SDK
source was executed and no source byte was normalized for adoption.
