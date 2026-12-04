"""Searching by name (what ctags-style tools and repo maps do) against code-graph, on the compiler's answers.

Usage: python3 -I benchmarks/name_search.py PROJECT_ROOT COMPILER_TSV

PROJECT_ROOT holds a code-graph index (`cg index`). COMPILER_TSV lists the calls the compiler binds to project
code, one per line: caller file, line, column, called name, target file, target line[, target name, kind]
(the format the measurement tools in docs/JAVA.md, DART.md, GO.md and SWIFT.md write).

For every such call the name rule proposes every project function, method or class (and its constructor) with
the called name in the caller's language. code-graph's edges on the same call are compared with the same answer.
Nothing in the project is run. Results for the measured projects: benchmarks/name-search-comparison.json.
"""
import collections
import sqlite3
import sys

CTORS = ('constructor', '__init__', '__construct', 'init')


def main(root, truth_path):
    db = sqlite3.connect(f"{root}/.code-graph/graph.db")
    syms = db.execute("SELECT s.id,f.path,s.name,s.line,s.end_line,s.kind,s.parent_id FROM symbols s "
                      "JOIN files f ON f.id=s.file_id").fetchall()
    by_file = collections.defaultdict(list)
    for row in syms:
        by_file[row[1]].append(row)
    kind_of = {r[0]: r[5] for r in syms}
    parent = {r[0]: r[6] for r in syms}

    def symbol_at(path, line, name, kind):
        rows = [r for r in by_file[path] if r[3] <= line <= r[4] and r[5] != 'module']
        named = [r for r in rows if r[2] == name and r[5] in ('method', 'function')] if kind else [r for r in rows if r[2] == name]
        if not named and name == '':   # an arrow function held by a property: `static create = (...) => ...`
            named = [r for r in by_file[path] if r[3] == line and r[5] in ('method', 'function')]
        if not named and not kind:
            named = [r for r in rows if r[5] == 'class']
        return min(named, key=lambda r: r[4] - r[3])[0] if named else None

    truth = collections.defaultdict(set)
    for raw in open(truth_path, encoding='utf-8'):
        parts = raw.rstrip('\n').split('\t')
        if len(parts) < 6 or parts[3].endswith('::ref'):
            continue
        path, line, _, name, target_path, target_line = parts[:6]
        target_name = parts[6] if len(parts) > 6 else name
        sid = symbol_at(target_path, int(target_line), target_name, len(parts) > 6)
        if sid is None and name == 'constructor' and target_name:   # a class without its own constructor
            classes = [r[0] for r in syms if r[2] == target_name and r[5] == 'class']
            sid = classes[0] if len(classes) == 1 else None
        if sid is not None:
            truth[(path, int(line), name)].add(sid)

    edges = collections.defaultdict(dict)
    for path, line, name, callee, conf in db.execute(
            "SELECT f.path,c.line,c.name,e.callee_id,e.conf FROM edges e JOIN calls c ON c.id=e.call_id "
            "JOIN files f ON f.id=c.file_id"):
        edges[(path, line, name)][callee] = conf
    lang = dict(db.execute("SELECT path, lang FROM files"))
    family = lambda value: 'js' if value in ('javascript', 'typescript', 'tsx') else value
    by_name = collections.defaultdict(list)
    for sid, path, name, _, _, kind, _ in syms:
        if kind in ('function', 'method', 'class', 'constructor', 'init'):
            by_name[(family(lang[path]), name)].append(sid)
    constructors = collections.defaultdict(list)
    for sid, path, name, *_ in syms:
        if name in CTORS and parent.get(sid) is not None:
            constructors[parent[sid]].append(sid)
    written = {(p, l, n): (rn.split('.')[-1] if recv == 'new' and rn else n) for p, l, n, recv, rn in db.execute(
        "SELECT f.path,c.line,c.name,c.recv,c.recv_name FROM calls c JOIN files f ON f.id=c.file_id")}

    calls = len(truth)
    found = unique = with_wrong = candidates = linked = certain = wrong_high = 0
    for key, right in truth.items():
        path, _, name = key
        cands = set(by_name.get((family(lang.get(path, '')), written.get(key, name)), []))
        cands |= {c for k in list(cands) if kind_of.get(k) == 'class' for c in constructors[k]}
        is_right = lambda c: c in right or (kind_of.get(c) == 'class' and bool(set(constructors[c]) & right))
        hit = any(is_right(c) for c in cands)
        wrong = {c for c in cands if not is_right(c)
                 and not (kind_of.get(parent.get(c)) == 'class' and parent.get(c) in cands)}
        candidates += len(cands)
        found += hit
        unique += hit and not wrong
        with_wrong += bool(wrong)
        got = edges.get(key, {})
        linked += any(t in right and c in ('high', 'medium') for t, c in got.items())
        certain += any(t in right and c == 'high' for t, c in got.items())
        wrong_high += sum(1 for t, c in got.items() if c == 'high' and t not in right)

    pct = lambda n: f"{100 * n / calls:.1f}%" if calls else "-"
    print(f"calls the compiler binds to project code\t{calls}")
    print(f"name: right target among candidates\t{pct(found)}")
    print(f"name: only the right target\t{pct(unique)}")
    print(f"name: calls with a wrong candidate\t{pct(with_wrong)}")
    print(f"name: candidates per call\t{candidates / calls:.2f}" if calls else "name: candidates per call\t-")
    print(f"code-graph: right target linked (high or medium)\t{pct(linked)}")
    print(f"code-graph: right target linked high\t{pct(certain)}")
    print(f"code-graph: wrong high edges\t{wrong_high}")


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
