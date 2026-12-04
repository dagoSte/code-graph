<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/logo/code-graph-logo-dark.svg">
  <img src="assets/logo/code-graph-logo-light.svg" alt="code-graph" height="96">
</picture>

# code-graph

[![Sponsor on Ko-fi](https://img.shields.io/badge/Sponsor-Ko--fi-FF6433?logo=kofi&logoColor=white&style=for-the-badge)](https://ko-fi.com/J3K52ADG60)

**Local code intelligence for 8 languages and SQLite SQL.**<br>
Ask your coding agent where to change the code, what the change could affect and which tests to run.

[![Latest release](https://img.shields.io/github/v/release/dagoSte/code-graph?label=release&color=2ea44f)](https://github.com/dagoSte/code-graph/releases/latest) [![License: FSL-1.1-MIT](https://img.shields.io/badge/license-FSL--1.1--MIT-blue)](LICENSE.md) [![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)](#install) [![MCP server](https://img.shields.io/badge/MCP-15%20tools-5A67D8)](#mcp) [![Claude Code skill](https://img.shields.io/badge/Claude%20Code-skill-D97757?logo=claude&logoColor=white)](#install) [![Codex skill](https://img.shields.io/badge/Codex-skill-412991?logo=openai&logoColor=white)](#install)

**English** · [Italiano](README.it.md) · [Privacy](PRIVACY.md)

[Install](#install) · [Use with your coding agent](#start-here) · [Guide](docs/guide/README.md) · [When to use it](#when) · [How it works](#how-it-works) · [Hybrid search](#hybrid-search) · [Benchmarks](#benchmarks) · [Dashboard](#dashboard) · [Two maps](#two-maps) · [Change with an agent](#change-flow) · [CLI](#cli) · [MCP](#mcp) · [Languages](#languages) · [Limits](#limits) · [What's new](#news) · [Sponsor](#support)

</div>

<a id="install"></a>
## 1. Install code-graph

Paste this into the chat in **Codex** or **Claude Code**:

```text
Install code-graph by following https://github.com/dagoSte/code-graph/blob/main/SETUP.md: show me the plan first, wait for my yes, then install it and check that it works.
```

Review the setup plan and approve it. Once setup passes its checks, open a new agent session in the repository you want to work on.

[Connect an MCP client](docs/guide/guides/agents-and-mcp.md#as-an-mcp-server) if you prefer to use code-graph through MCP.

<details>
<summary><strong>Manual installation and updating</strong></summary>

**Requirements:** Git, Bash and Python 3.10+ with `venv`. Verified on macOS arm64; CI runs the full suite on Linux and macOS with Python 3.12 and 3.13. The change flow also needs `codex` and/or `claude` installed and signed in.

```bash
git clone https://github.com/dagoSte/code-graph.git "$HOME/code-graph"
cd "$HOME/code-graph"
CG_PYTHON=python3.12 bash scripts/setup.sh
CG="$HOME/code-graph/scripts/cg"
```

`setup.sh` creates `.venv` inside the skill folder, installs the pinned dependencies from [requirements.txt](requirements.txt) (binary wheels only) and runs `cg selftest`. Nothing is installed in the system Python. If no wheel exists for your interpreter, choose another one with `CG_PYTHON`.

Link the whole folder as a skill (the destination must not exist yet):

```bash
mkdir -p "$HOME/.codex/skills" "$HOME/.claude/skills"
ln -s "$HOME/code-graph" "$HOME/.codex/skills/code-graph"    # Codex
ln -s "$HOME/code-graph" "$HOME/.claude/skills/code-graph"   # Claude Code
```

Do not copy `SKILL.md` alone: the skill needs its scripts and environment. If the agent does not see the skill, start a new session.

**Updating:** `git pull`, then `bash scripts/setup.sh` again. The index is a cache: an index from an older version is rebuilt at the next `index`.

The grammars ship inside the pinned `tree-sitter-language-pack` wheel, so indexing works offline. The launcher runs Python with `-I`, so modules from your project or `PYTHONPATH` are never imported.

</details>

<a id="start-here"></a>
## 2. Ask your coding agent in plain language

After setup, you can use code-graph entirely from your coding agent’s chat. The agent uses the skill or the project’s configured MCP connection. Paste this example:

```text
Use code-graph to investigate this change: cancelling an order should also
refund partial payments. Show me where to intervene with file and line
references, what could be affected and which tests to run.
Show me the plan before editing.
```

The agent can build or refresh the index, find likely code, trace callers and propose tests. You get an answer in the same chat. This also works for questions such as “Use code-graph to explain this stack trace” or “Use code-graph to review what my change touched.”

The [agent guide](docs/guide/guides/agents-and-mcp.md) has more prompts and setup options. The [dashboard](#dashboard) and [command line](#cli) are also available for direct use.

<a href="https://github.com/dagoSte/code-graph/releases/download/v1.9.0/code-graph-launch-30s.mp4"><img src="docs/images/launch-preview.gif" width="100%" alt="code-graph in 30 seconds: where do I change, what breaks, which tests; real answers from Prometheus, then the dashboard and the numbers"></a>

[Watch the 30-second film with sound · MP4](https://github.com/dagoSte/code-graph/releases/download/v1.9.0/code-graph-launch-30s.mp4)

**Benchmark.** With the same 4,000-character answer budget, the historical fix file appeared in the first five candidates for **28 of 44** scorable bugs, up from **17 of 44**. [Benchmark methods and results](#benchmarks)

<img src="docs/images/overview-dark.png" alt="The code-graph dashboard analysing its own repository: indexed files, definitions, resolved callsites, registered references and areas found with evidence">

## Why code-graph

Coding agents spend most of their effort *finding* the right code: they grep, open files one by one and guess what a change will break. code-graph builds a static graph of your project once, keeps it fresh incrementally, and answers the questions an agent actually needs:

- **Where is the code for this request?** Hybrid search ranks declarations by text relevance (SQLite FTS5/BM25) and then follows calls and references to bring in the functions that matter but never mention your words. → [Hybrid search](#hybrid-search)
- **What breaks if I change it?** Callers up to the depth you choose, with a callsite for each, and the tests that reach the symbol.
- **What exactly should the agent read?** Bounded source windows with SHA-256 hashes, a character budget and an explicit list of what was left out.
- **Did the change do what it said?** After the edit, signatures, calls and findings are compared with a baseline, so new problems are not confused with old ones.

Indexing and search run on your machine: analysis never imports your modules, never runs your code, never calls a model and never sends source anywhere. What your agent then reads goes to that agent's provider, as with any agent session; see [PRIVACY.md](PRIVACY.md). The graph is a guide for reading, not a proof of behaviour: the agent still reads the source, and your tests still decide.

| | |
|---|---|
| **8 languages + SQL** | PHP, Python, JavaScript, TypeScript, Go, Dart, Java and Swift, each [measured call by call against its compiler](#languages) with no wrong high-confidence edge; Kotlin declarations for Flutter apps; SQLite SQL resource maps |
| **4 ways in** | `cg` command line, local dashboard, MCP server (15 tools), Claude Code / Codex skill |
| **Scale** | The real Go SDK (2.2 million lines, 7,078 files) indexes in 55 s; a one-file change re-indexes in 10 s ([measurements](benchmarks/SCALING.md)) |
| **Zero services** | Free to use ([FSL-1.1-MIT](LICENSE.md)), no account, pinned dependencies, works offline once installed |

<a id="when"></a>
## When it is worth it — and when it is not

| Use it | Skip it |
|---|---|
| Hundreds of files or more, or code you did not write | Small projects: about ten files are as quick to read directly |
| A change whose reach you are unsure of: shared helpers, public functions | A one-line fix in a file you already know |
| You need to know which tests to run before and after | Code driven mostly by reflection, string-registered routes or dependency injection, where static edges are missing |
| An agent session with repeated *where is X / who calls Y* lookups | Questions a single `grep` answers |

The graph helps you go from a request to file and line references, see who calls the code, and choose which tests to run. In the synthetic retrieval benchmark, the graph surfaced relevant functions that text search missed. [Hybrid search results](#hybrid-search)

<a id="how-it-works"></a>
## How it works

```mermaid
flowchart LR
    P["Your source files<br/>parsed by tree-sitter<br/>(bundled, offline)"] --> A["Language adapters<br/>declarations · calls<br/>references"]
    A --> G["Call & reference graph<br/>static confidence"]
    A --> F["FTS5 full-text index<br/>names · signatures · bodies"]
    G --> Q{{"search · impact · context<br/>verify · review"}}
    F --> Q
    Q --> E["Evidence for your agent<br/>CLI · MCP · dashboard<br/>source windows · SHA-256"]
```

1. **Index.** Each file is parsed with the bundled tree-sitter grammars. Language adapters extract declarations, callsites and references, and resolve them with explicit rules per language. Unresolved or ambiguous cases are recorded as such instead of being guessed.
2. **Store.** Graph and full-text index live in one SQLite file, `.code-graph/graph.db`, updated in the same transaction. Re-indexing parses only files whose hash changed.
3. **Ask.** Search and source reads check that the source files they cite still match their recorded hashes and refuse stale evidence until you re-index. Run `index` after every change: name lookups such as `find` and `show` answer from the last index.
4. **Hand over.** Results come back as bounded JSON: the source to read, why it was selected, and what was omitted.

<a id="hybrid-search"></a>
## Hybrid search: BM25 + call graph, fused with RRF

Text search alone finds the function whose *name* matches your words. It misses the function it calls to do the real work, and the test that exercises it, because those rarely repeat the same words. code-graph's search combines both signals, entirely inside SQLite, with no embeddings and no model:

```mermaid
flowchart LR
    Q["Query<br/>“cancel order”"] --> L["① FTS5 / BM25<br/>weighted columns:<br/>name 8 · signature 3 · path 2 · body 1"]
    L -->|"top 50 by text"| R
    L -->|"top 3 seeds"| X["② Graph expansion<br/>callers + callees, depth ≤ 3<br/>confidence filter, hard limits"]
    X -->|"ranked by distance,<br/>support, confidence"| R["③ Reciprocal Rank Fusion<br/>score = Σ 1 / (60 + rank)"]
    R --> O["④ Evidence within budget<br/>source window + SHA-256<br/>BM25 rank · graph rank · witness edge<br/>explicit omissions"]
```

1. **Lexical ranking.** FTS5 scores each declaration with BM25 over its name, signature, path and the first 2,000 characters of its body. Identifiers are split at `snake_case` and `camelCase` boundaries, so `startHTTPServer` matches *HTTP server*. When exact words leave room, the query is widened with word roots (*cancelling* → `cancel*`) and common programming synonyms (*abort* → `cancel`); those results come after the exact ones and are marked `expanded`.
2. **Graph expansion.** The three best text matches become seeds. code-graph walks resolved calls and references in both directions (default depth 2), within fixed limits of 500 nodes and 1,000 edges per query, and reports when a limit is reached.
3. **Fusion.** [Reciprocal Rank Fusion](https://cormack.uwaterloo.ca/cormacksigir09-rrf.pdf) merges the two rankings using positions only, so a BM25 score and a graph distance never have to be put on the same scale. Each symbol counts once per channel; ties break on path and line, so results are deterministic.
4. **Evidence, not just names.** Every result says *why* it is there: its text rank and BM25 score, or the exact call edge (file, line, direction, confidence) that connected it to a seed. Source windows carry hashes, and the whole response respects your character budget.

**A worked example.** In a small checkout project, the query `cancel order` returns four results (real `cg search` output, abridged):

| Result | Why it was returned |
|---|---|
| `checkout.py: void_purchase` | text match: its docstring says *Cancel order* (BM25 rank 2) |
| `preview.py: obsolete_cancel_order` | text match on the name (BM25 rank 1) — a decoy that does nothing |
| `ledger.py: record_adjustment` | **graph:** called by `void_purchase` at `checkout.py:4`, confidence high |
| `tests/test_checkout.py: test_reversal` | **graph:** calls `void_purchase` at line 2, confidence high |

Neither `record_adjustment` nor `test_reversal` contains the word *cancel* or *order*: text search alone cannot find them, yet they are exactly what an agent must read and run before changing the cancel flow.

**Measured on the retrieval benchmark.** Seven synthetic queries across Python, TypeScript and PHP, each with declared relevant symbols ([cases](benchmarks/search-retrieval.json), [results](benchmarks/search-retrieval-results.json)):

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/retrieval-dark.svg">
  <img src="docs/images/retrieval-light.svg" alt="Per-query chart: text matching alone finds 9 of 15 relevant symbols in the top five; hybrid search finds 15 of 15">
</picture>

| Mode | Relevant symbols in the top 5 | Mean reciprocal rank | Median query time¹ |
|---|---:|---:|---:|
| Text only (`--mode lexical`) | 9 of 15 (mean recall@5 0.62) | 0.93 | 28 ms |
| Hybrid text + graph RRF (default) | **15 of 15 (mean recall@5 1.00)** | **1.00** | 28 ms |

¹ Median per query on one laptop, including opening the index. These cases are small and built by hand to exercise the mechanism; they are not a general accuracy claim. On real repositories, graph expansion is only as good as the resolved edges for each language ([coverage](#languages)). Rebuild the figures with `python3 -I benchmarks/search_retrieval.py --output …` and `python3 -I tools/readme_charts.py`.

```bash
cg --root . search "cancel order"                   # hybrid, JSON evidence (default)
cg --root . search "cancel order" --mode lexical    # BM25 only, for comparison
```

The same engine is available as the MCP tool `cg_search` and in the dashboard search bar (**Text + graph**). Full contract: [docs/SEARCH.md](docs/SEARCH.md).

![Search evidence in the dashboard: hybrid results with text rank, BM25 score, graph rank, confidence, RRF score and a hashed source window](docs/images/hybrid-search.png)

<a id="benchmarks"></a>
## Benchmarks

Every figure below comes from a receipt committed in [`benchmarks/`](benchmarks/) and the charts are regenerated from those files by [`tools/readme_charts.py`](tools/readme_charts.py). Failures and negative results are published with the rest.

**Indexing scales to real SDKs, and staying current is cheap.** After the first index, code-graph re-parses only files whose content changed: on the 2.2-million-line Go SDK a full index takes 55 s, a one-file change is re-indexed in 10 s and an unchanged project is re-checked in 3 s, with calls resolved from declared types in all eight languages ([details](benchmarks/SCALING.md)).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/scale-dark.svg">
  <img src="docs/images/scale-light.svg" alt="Indexing time: full index from 0.4 s for 10,000 lines to 55.3 s for the 2.2-million-line Go SDK; re-index after a one-file change from 0.13 s to 9.5 s">
</picture>

| Project | Lines | Files | Full index | Unchanged | One-file change | Peak memory | Query, text / hybrid |
|---|---:|---:|---:|---:|---:|---:|---:|
| Generated, 8 languages | 10,000 | 62 | 0.36 s | 0.09 s | 0.13 s | 64 MiB | 26 / 26 ms |
| Generated, 8 languages | 100,110 | 623 | 2.67 s | 0.25 s | 0.55 s | 137 MiB | 45 / 49 ms |
| Dart SDK 3.6 | 208,759 | 433 | 5.77 s | 0.22 s | 1.00 s | 192 MiB | 66 / 71 ms |
| Generated, 8 languages | 1,000,091 | 6,226 | 28.85 s | 1.62 s | 5.16 s | 876 MiB | 235 / 250 ms |
| Go SDK go1.27.4 | 2,242,676 | 7,078 | 55.34 s | 3.34 s | 9.52 s | 1,268 MiB | 778 / 996 ms |

Single observations on macOS ARM64 with Python 3.13 on a running desktop; queries are medians of three warm samples of one query. The Dart SDK has 29 and the Go SDK 65 files the parser cannot fully read; code-graph marks them partial and abstains on them ([Dart](docs/DART.md#sdk-362-partial-file-diagnosis), [Go](docs/GO.md#sdk-grammar-investigation-13-november-2026)).

**The graph finds code that text search misses.** On the retrieval benchmark, hybrid search puts all 15 relevant symbols in the top five against 9 of 15 for text matching alone, at the same query time ([chart and caveats](#hybrid-search)). On ten paraphrased queries whose words differ from the code (*cancelling orders*, *free the mutex*), it now finds 22 of 22 relevant symbols, against 11 of 22 before word roots and synonyms were added ([cases](benchmarks/search-paraphrase.json): development cases written by the implementer, not an independent test). The cases are small and synthetic: they show the mechanism, not a general accuracy figure.

The improved `locate` was then frozen and measured once on 45 historical bugs from Django, typescript-eslint and Prometheus, chosen by a rule fixed before any run: a file of the historical fix is the first candidate in 23 of 44 cases (main before the change: 10) and among the first five in 30 (main: 17); the changed function is among the first five in 16 of 41 (main: 7). At the same 4,000-character budget it is 28 of 44, so most of the gain comes from ranking, not from the longer answer. A fix made after that freeze cost 7 first-place hits on the same cases; release 1.9.0 restores the evaluated order and scores 23 of 44, 30 of 44 and 18 of 41 there, a re-run made after seeing the results and therefore not blind. This measures localization only, not agents. [benchmarks/locate-bench/RESULTS.md](benchmarks/locate-bench/RESULTS.md#after-the-freeze-the-released-engine).

The [coding-agent studies](benchmarks/LIVE_RESULTS.md) report outcomes, token counts, costs and failed calls, with a breakdown by task.

<a id="dashboard"></a>
## Dashboard

```bash
"$CG" explore                                          # opens the browser
"$CG" explore --workspace /path/to/projects --no-open  # prints the address instead
```

A local web app on `127.0.0.1` with a random port and a session token; browsing and search never start a model. English or Italian, light, dark or system theme. Press **⌘K / Ctrl+K** to search.

**Ask your agent.** A column on the right stays on screen in every view. Write your own question about the project, or start from a ready request built from what you are looking at (the project, an area, the selected function, your search); a **Question | Change** switch says which kind it is. **Run with the agent** starts it with Codex or Claude after your consent for the session. A question runs read-only and opens a run window: every step as it happens (code-graph searches and reads, files, commands, token usage), the elapsed time, **Stop**, and then the answer, formatted, with a copy button. Minimise the window and the agent keeps working; the column lists the last 20 runs, one line each, and reopens any of them. When you select a function the request folds to its title, so the function's code and tests stay in view; **Write a request** opens it again. A change is created in an isolated copy and its plan starts; files change only after you approve the plan in **Change with an agent**. You can also copy any request into the agent chat.

![The run window over the dashboard: a read-only question and its formatted answer, with the agent's steps folded below (recorded with the test fixture client)](docs/images/agent-run.png)

**Symbol neighbourhood, impact and tests.** Click any function to see its callers and callees as a graph, the source with registered references, every callsite in both directions, and the tests reached through caller chains (listed, never run). The **Agent context** tab builds a packet for that symbol within a character budget.

![prepare with its callers and callees on the map, the Ask your agent request folded to its title, and the Impact and tests tab listing the connected test cases](docs/images/symbol-impact.png)

<details>
<summary><strong>More views: project guide, architecture and resources, efficiency</strong></summary>

**Project guide.** Where to start in this project, the six steps an agent follows, and your first task: **Ask the agent** (read only) or **Make the change with the agent** runs it from the dashboard; the task can also be copied or downloaded for another chat.

![Project guide: the six steps the agent follows and where to start in this project](docs/images/project-guide.png)

**Architecture and resources.** File reads and writes, database connections and process starts found in the source, kept apart from calls: a path written in the code does not prove a link between two processes. SQLite SQL has its own section with declarations, explicit reads/writes, bounded same-script candidates and hashed source windows. SQL is never executed.

![Architecture and resources: SQLite declarations, reads and writes, and other resource observations](docs/images/architecture.png)

**Features.** Start from a declared feature card or a candidate entry point; follow its flow, contracts and recognised tests; ask the agent or make the change from **Prepare the change** (a context packet is still available for another chat), then compare signatures, code and callsites after the change.

**Read efficiency** (under Architecture and resources, *Advanced*). Measures each dashboard read: payload, latency, and the source tab against reading every section. Tokens are estimated as Unicode characters / 4, and negative savings stay visible.

If a source you looked at, a configuration or the index changes, the dashboard asks you to refresh before mixing old coordinates with new code.

</details>

<a id="two-maps"></a>
## Two maps, one path to the code

Keep the **Technical map** for functions, files and static calls. Open the **Functional map** to start
from a name such as **Payment** or **Orders**, then drill into the referenced code, impact and proposed
tests. Names and membership are project declarations; arrows require direct static call witnesses.
Technical candidates stay separate when no purpose is declared.

The same overview is available to the engine and agents: `cg flows "Payment" --json` or MCP
`cg_flows`, followed by `cg_prepare` for the selected declared ID. It avoids expanding every feature
just to choose one; this is not a measured claim of lower LLM token use. See the [two-map guide](docs/guide/guides/two-maps.md)
for declarations, limits and examples. Open **User guide** in the dashboard header for a visual walkthrough and shortcuts to these views.

![Functional overview of a declared example shop: Orders, Payment, Inventory and Notifications, with direct-call witnesses and a planned Refunds feature](docs/images/functional-map.png)

<a id="change-flow"></a>
## Change with an agent

Hand a change to Codex or Claude and follow it to integration. One model writes, the other reviews, and the two decisive steps stay with you:

**Analyze → Understand → Plan (you approve) → Change → Verify → Review and integrate (you decide)**

![Change with an agent: the six steps, the impact map, the change description with author and reviewer, and the agent panel](docs/images/change-flow.png)

1. **Understand.** Ask read-only questions, also about a symbol picked on the map. Describe the change and choose author and reviewer (normally the other model).
2. **Plan.** The author proposes files, affected parts, tests, risks and open questions. code-graph checks every symbol against the index, adds the impact computed from the graph and lists what is *not visible to the graph*. You choose the scope and the test command, then approve.
3. **Change.** code-graph runs the approved tests first; the author edits an isolated Git worktree, never your checkout.
4. **Verify.** code-graph re-indexes the copy and runs the tests again. New failures, errors, timeouts or files outside the scope block the change.
5. **Review and integrate.** The other model answers *accept*, *request changes* or *reject*, with findings. Send it back (up to three rounds), discard it or integrate it.

<details>
<summary><strong>Safety boundaries, integration and terminal commands</strong></summary>

- **Consent.** No agent starts without your consent for the session; it is checked again right before every start. On the command line, `cg change plan`, `edit` and `review` ask for confirmation (or `--yes`) and refuse without a terminal.
- **Read-only steps.** Questions, plan and review cannot write: Codex runs in its `read-only` sandbox; Claude runs in plan mode with only `Read`, `Grep`, `Glob` and the code-graph MCP tools.
- **Writing only in the isolated copy** `<project>/.code-graph/worktrees/<id>`, on branch `cg/change-<id>`. Codex: `workspace-write`, no shell. Claude: `acceptEdits`, no `Bash`.
- **No project configuration.** Claude loads no hooks or settings from the analysed project and gets only the code-graph MCP server. Codex starts with `--ignore-user-config --ignore-rules`, so your `config.toml` (provider, profile, default model) is not used.
- **Only code-graph runs tests**, with the approved command, without a shell, within 600 seconds. code-graph never runs `git push`.
- **Cost.** Each run is time-limited and uses your installed client's account. A Claude spending cap in USD can be set per change (`--budget-usd`) and for questions; Codex has no such flag.
- **Integration.** Leave the change on its branch (default) or merge it into a clean checkout with `git merge --no-ff`, without Git hooks or signing; on a conflict the merge is aborted. Integration needs a verdict other than *reject* and no verification blockers, unless you give a reason that stays in the history. **Discard** removes the copy and branch; the archive in `.code-graph/changes/<id>/` stays.
- **Test output** is kept in that archive: a test that prints a secret leaves it there.

```bash
"$CG" --root /path/to/project change new --intent "Rename work to compute" --author codex --reviewer claude
"$CG" --root /path/to/project change plan <id> --yes
"$CG" --root /path/to/project change approve <id> --test-argv '["python3","-m","unittest"]'
"$CG" --root /path/to/project change edit <id>        # --feedback "…" for a new round
"$CG" --root /path/to/project change verify <id>
"$CG" --root /path/to/project change review <id>
"$CG" --root /path/to/project change integrate <id>   # --merge, --force-reason "…"
```

Each command waits for its step and prints JSON; `list`, `show`, `discard` and `cancel` are also available.

</details>

<a id="cli"></a>
## Command line

### Quick tour from the terminal

From the code-graph installation folder, run this to index a project and get an example of what to ask:

```bash
scripts/cg --root /path/to/project start
```

On code-graph's own repository it prints (paths shortened):

```text
472 source files: too many to read one by one. This is what code-graph is meant for:
finding the code for a request, the impact of a change and the tests to run.

1. What breaks if I change it, and which tests should I run?
   prepare is called from 13 places; 13 tests reach it through those calls.
   $ cg --root . impact scripts/features.py:prepare --depth 3
   $ cg --root . verify scripts/features.py:prepare --plan
2. Where is the code for a request?
   $ cg --root . search prepare
3. Did my change touch anything I did not intend?
   $ cg --root . review --base HEAD
```

The same three questions open the dashboard (`cg explore`), each with a button that takes you to the right view.

| You want to know | Command | What you get |
|---|---|---|
| Where to change for a request, in one answer | `locate "request text"` | The likely places to change with their code, callers and tests, plus how much reading it saved (no model call; it refreshes the index first) |
| What breaks if I change this, and which tests to run | `impact <symbol>` · `verify <symbol> --plan` | Callers up to the depth you choose, each with its callsite, and the tests reached through them (listed, never run) |
| Where the code for a request is, in a project you do not know | `search "words"` | Matching declarations plus the functions they call or are called by, with hashed source windows |
| Whether a change touched something unintended | `review --base HEAD` | Signatures, calls and findings compared with the last commit, and a test plan |

Every command takes `--root <project>` **before** the command name. Run `index` first and after each change; it re-parses only changed files.

```bash
"$CG" --root /path/to/project index
"$CG" --root /path/to/project search "cancel order" --max-chars 9000
"$CG" --root /path/to/project impact 'OrderService.cancel' --depth 3
"$CG" --root /path/to/project context 'OrderService.cancel' --profile change --max-chars 4000
"$CG" --root /path/to/project verify 'OrderService.cancel' --plan --json
"$CG" --root /path/to/project review --base HEAD --json
```

<details>
<summary><strong>All commands</strong></summary>

| Command | What you get |
|---|---|
| `start [--lang en\|it] [--json]` | Indexes the project and shows three questions to ask it, with a real example and ready commands. |
| `index [--full]` | Builds or refreshes `.code-graph/graph.db`; reports exclusions and partial parsing. |
| `locate TEXT [--limit 5] [--max-chars 5000]` | From the text of a request to the places to change, with their code, callers and tests, and the reading it saved. No model calls. |
| `search QUERY [--mode hybrid\|lexical] [--max-chars 9000]` | JSON evidence ranked by FTS5/BM25 and graph RRF. |
| `map [--depth 2] [--limit 25]` | Module sizes, dependencies, hotspots and likely entry points. |
| `find <pattern> [--kind class\|method\|function]` | Symbols by name or `*` pattern. |
| `show <sym>` | Signature, members, bases and neighbour counts. |
| `callers <sym>` / `callees <sym>` | Neighbours with confidence and a callsite each; `callees` also lists external and dynamic calls. |
| `impact <sym> [--depth 3] [--min-conf medium]` | Transitive callers and the tests found; callbacks and decorator registrations appear as references. `impact <file> --file` works on a whole file. |
| `path <A> <B>` | The shortest call path found between two symbols. |
| `context <sym> [--max-chars 4000] [--profile understand\|change\|debug\|review]` | Context for an agent within a character budget, with omissions stated. |
| `source <file> [--line N] [--max-chars 1200]` | A bounded source window with Unicode columns and a hash. |
| `features [--query words]` / `prepare [card] …` | Feature cards, entry points and a context packet for a feature change. |
| `verify <sym> --plan` | Readable test plan with per-test and aggregate argv; `--json` keeps structured evidence. A proposal: nothing is run. |
| `review [--base REF] [--staged]` | Readable baseline, findings and test summary; `--json` keeps the full structured diff analysis. |
| `check` / `dead [--all]` | Candidates: arity, missing methods, duplicates, cycles, security (hardcoded keys, secrets named for the browser, unverified Stripe webhooks); symbols without known callers. |
| `routes [--unlinked]` | HTTP routes (Express/Hono, Next.js, Flask, FastAPI, Django, Laravel, Go, Spring) and the requests that reach them (`fetch`, axios, `requests`/`httpx`, Go `net/http`, Dart `http`/dio); each match becomes a graph edge, so `impact` on a handler shows the frontend code that calls it. Also Flutter platform channels (a Dart `invokeMethod('m')` and the Swift, Kotlin or Java handler of `m` on the same channel) and Flutter named routes (who opens `/x` and the screen registered for it) ([CHANNELS](docs/CHANNELS.md)). |
| `architecture` / `stats` | Resource observations kept apart from calls; index coverage. |
| `export [--symbol <sym>] [--depth 2]` | A self-contained offline HTML graph (no server, network or CDN). |
| `explore` / `mcp` | The dashboard; the MCP server on stdio. |
| `change …` | The change flow from the terminal. |
| `selftest` | 25 checks on fixtures: `TRUST` or `DISTRUST`. |

`<sym>` can be `name`, `Class.method`, `Class::method`, `path/file.php:name` or `path/file.php:123`; repeat an ambiguous name with its path or class. Most commands accept `--json`; the full syntax is in [SKILL.md](SKILL.md).

</details>

<a id="mcp"></a>
## MCP server

```bash
"$CG" --root /path/to/project mcp
```

A stdio MCP server with fifteen tools: `cg_locate`, `cg_search`, `cg_flows`, `cg_find`, `cg_show`, `cg_callers`, `cg_callees`, `cg_impact`, `cg_verify_plan`, `cg_prepare`, `cg_source`, `cg_read`, `cg_review`, `cg_check` and `cg_index`. No tool changes your sources or runs the analysed code; `cg_index` only refreshes the `.code-graph` cache. Responses stop at 40,000 characters with an explicit marker. The change flow passes this server to Codex and Claude automatically.

<details>
<summary><strong>Example prompts</strong></summary>

```text
If I change OrderService.cancel, which parts may be affected? List the tests that reach it.
```

```text
Prepare the context to fix this error: [error]. Show me the references in the code.
```

```text
Trace the flow from CheckoutController.submit to OrderRepository.save and list the steps the graph could not resolve.
```

```text
Compare before and after this change: what changed, and which checks are still needed?
```

```text
Use the code-graph change flow on this project: Codex writes, Claude reviews. Show me the plan and the test command before anything is approved: [description].
```

</details>

<a id="languages"></a>
## Languages

Each language has a written contract: what is resolved, and where the analysis deliberately abstains rather than guess. No compiler, SDK or language server is needed.

| Language | What is resolved | Contract |
|---|---|---|
| Python | Imports and re-exports, typed receivers, callbacks and decorators, modules loaded with `importlib`/`runpy`, FastAPI/Flask routes | [LANGUAGES](docs/LANGUAGES.md) |
| JavaScript / TypeScript | ES and CommonJS modules, barrels, `tsconfig` paths, workspace packages, JSX components | [LANGUAGES](docs/LANGUAGES.md) |
| PHP | Namespaces, function and class imports, callbacks, WordPress hooks | [LANGUAGES](docs/LANGUAGES.md) |
| Go | Package/import calls; receivers typed from declarations, call results, fields and `range`, with block scopes; promoted methods; interfaces as medium; platform-dependent build variants abstain | [GO](docs/GO.md) |
| Dart | Libraries, parts, exports, local `package:` imports; calls on typed objects, constructors, Flutter `widget`, Riverpod providers | [DART](docs/DART.md) |
| Java | Packages, imports and modules (tests reach main code); calls on typed objects, inheritance, overloads with Java's three phases, generics, overrides as medium | [JAVA](docs/JAVA.md) |
| Swift | Types and extensions across a module; calls on typed objects, overloads by argument labels, protocols and overrides as medium; newer syntax (`@unchecked`, `any`, `#if` in types) read | [SWIFT](docs/SWIFT.md) |
| Kotlin | Declarations only (classes, objects, functions) for search, maps and Flutter platform channels; calls are not resolved | [CHANNELS](docs/CHANNELS.md) |
| SQLite SQL | Tables, views and queries with read/write observations, separate from calls | [SQL](docs/SQL.md) |

### How far call linking goes

An edge links a call to the definition it reaches. Where a compiler was available, the edges
were compared with what the compiler itself binds, call by call, on real projects:

| Language | Measured on | Calls found | Found with `high` | Wrong `high` edges | What stays unlinked |
|---|---|---:|---:|---:|---|
| Java | Apache Commons Lang, 656 files, against `javac` | 99.0% | 87.3% | 0 of 38,706 | untyped lambda parameters, generic results inferred from the call's target, reflection |
| Java | jsoup, 216 files, against `javac` | 99.1% | 87.9% | 0 of 19,904 | as above |
| Dart | a Flutter app with Riverpod and Drift, 225 files, against the Dart analyzer | 98.7% | 84.7% | 0 of 2,998 | generic inference (`List<T>.where((r) => r.x())`), `dynamic` |
| Dart | the Flutter framework, 2,900 files | 88.8% | 85.0% | 0 of 182,065 | generic inference, dot shorthands (`.circular(8)`: the type comes from the context), 12 files the parser cannot read, `icons.dart` over 1 MB |
| Swift | Alamofire, 41 files, against `swiftc` | 84.5% | 56.2% | 0 of 687 | closures passed to generic parameters, `.member` shorthands, generic results |
| Go | go-chi/chi and spf13/cobra with tests, against `go/types` | 97.4% / 94.3% | 87.9% / 94.3% | 0 of 3,262 | function values, map and channel elements, generic results |
| TypeScript | hono and zod with tests, against `tsc` | 87.9% / 87.1% | 80.9% / 86.4% | 0 of 10,707 | callback parameters typed by inference (`app.get('/', (c) => c.text())`), results of generic functions |
| Python | rich and httpx with tests, against mypy | 94.6% / 97.3% | 94.6% / 97.3% | 0 of 5,698 | generic containers, module constants, values without a declared return type |
| PHP | monolog and Slim with tests, against PHPStan | 94.4% / 97.5% | 93.3% / 91.7% | 0 of 4,877 | methods narrowed by `instanceof` to a sub-interface, values typed only by PHPDoc |
| JavaScript | express and axios with tests, against `tsc --checkJs` | 97.6% / 90.2% | 97.3% / 89.2% | 0 of 4,366 | values built by factories and callbacks, objects extended at run time |
| Dart ↔ Swift/Kotlin/Java | Flutter platform channels, matched by channel and method name | every literal `invokeMethod` with a handler | — (medium) | — | a channel or method name built at run time |
| Dart navigation | Flutter named routes (`pushNamed`, `routes:`, `GoRoute`) | every literal route or route constant with a registered screen | — (medium) | — | a route name built at run time |

How to read an edge:

- **`high`**: the one definition the call can reach in this project (the method the compiler binds, with no override in the project).
- **`medium`**: one of several candidates, all listed: overrides of a method (the object decides at run time), overloads when an argument type is unknown, a type found in another module.
- **unlinked**: the analysis could not tell. `cg index` and `cg stats` count, per language, the calls that use the name of a project function but have no edge; `impact` and `callers` list them by file and line. Calls on values of an outside type (`List`, `BuildContext`, `String`) are counted apart as external: they leave the project. Unlinked calls in generated files (`*.g.dart`, `Code generated ... DO NOT EDIT`) are counted apart too.

<a id="name-search"></a>
### Compared with searching by name

code-graph is clearly better than searching by name, that is ctags and the repo maps agents use today. It is never wrong when it is certain and, in most projects, it is certain for more than 80% of the calls. Searching by name finds the right function among a list of up to 25 candidates per call.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/name-search-dark.svg">
  <img src="docs/images/name-search-light.svg" alt="One right answer per call: code-graph's certain edge is right for 55.8% to 97.3% of the calls in each of 15 projects, against 0% to 89.4% for searching by name proposing only the right function">
</picture>

On the same calls and the same compiler answers as the table above, the name rule proposes every project function, method or class with the called name. 🟢 and **bold** mark the better value of each pair: the first two columns compare finding the right function at all, the next two compare giving it as the one certain answer.

| Project | Name: right one among candidates | code-graph: right one linked | Name: only the right one | code-graph: certain (`high`) | Name: candidates per call | code-graph: wrong certain edges |
|---|---:|---:|---:|---:|---:|---:|
| Apache Commons Lang (Java) | 91.2% | 🟢 **99.2%** | 48.4% | 🟢 **87.0%** | 19.9 | 🟢 **0** |
| jsoup (Java) | 94.4% | 🟢 **99.2%** | 33.0% | 🟢 **87.7%** | 7.2 | 🟢 **0** |
| Flutter app (Dart) | 🟢 **100.0%** | 98.7% | 33.4% | 🟢 **84.7%** | 3.5 | 🟢 **0** |
| Flutter framework (Dart) | 🟢 **95.6%** | 88.8% | 14.4% | 🟢 **85.0%** | 25.4 | 🟢 **0** |
| express (JavaScript) | 37.0% | 🟢 **97.6%** | 17.3% | 🟢 **97.3%** | 1.9 | 🟢 **0** |
| axios (JavaScript) | 🟢 **95.7%** | 90.2% | 60.6% | 🟢 **89.2%** | 2.9 | 🟢 **0** |
| hono (TypeScript) | 🟢 **98.3%** | 87.9% | 46.1% | 🟢 **80.9%** | 5.2 | 🟢 **0** |
| zod (TypeScript) | 65.8% | 🟢 **87.1%** | 0.0% | 🟢 **86.4%** | 3.1 | 🟢 **0** |
| Slim (PHP) | 🟢 **98.5%** | 97.5% | 41.0% | 🟢 **91.7%** | 3.3 | 🟢 **0** |
| monolog (PHP) | 93.8% | 🟢 **94.4%** | 61.4% | 🟢 **93.3%** | 6.9 | 🟢 **0** |
| chi (Go) | 🟢 **100.0%** | 97.4% | 46.7% | 🟢 **87.9%** | 1.9 | 🟢 **0** |
| cobra (Go) | 🟢 **100.0%** | 94.3% | 89.4% | 🟢 **94.3%** | 1.1 | 🟢 **0** |
| httpx (Python) | 🟢 **99.1%** | 97.3% | 71.8% | 🟢 **97.3%** | 2.9 | 🟢 **0** |
| rich (Python) | 🟢 **99.5%** | 94.6% | 73.3% | 🟢 **94.6%** | 3.2 | 🟢 **0** |
| Alamofire (Swift) | 🟢 **98.1%** | 84.5% | 51.9% | 🟢 **55.8%** | 19.7 | 🟢 **0** |

**Final comparison:**

- **One certain answer, and the right one:** code-graph is ahead in **every one of the 15 projects**, often by far: express 97.3% against 17.3%, the Flutter framework 85.0% against 14.4%, zod 86.4% against 0%. The closest are cobra (94.3% against 89.4%) and Alamofire (55.8% against 51.9%).
- **Wrong certain answers:** **none** for code-graph in any project. Searching by name puts at least one wrong function in the list for 10.6% to 88.3% of the calls.
- **The right function somewhere in a list:** here the name is ahead in 10 projects and code-graph in 5, at the price of 1.1 to 25.4 candidates per call. Where the called name differs from the definition, code-graph finds it and the name does not: `express()` reaches `createApplication` (97.6% against 37.0%), `z.string()` reaches `ZodString.create` (zod: 87.1% against 65.8%).
- Tools that build the project (SCIP indexers, language servers) give the compiler's own answers, at the cost of a build, installed dependencies and a server per language; code-graph needs none of these.

Measured on 4 December 2026 with [`benchmarks/name_search.py`](benchmarks/name_search.py); results in [`benchmarks/name-search-comparison.json`](benchmarks/name-search-comparison.json).

<a id="limits"></a>
## Limits

- **Coverage differs by language.** Java, Dart, Swift, Go, TypeScript, JavaScript, Python and PHP are measured against their compilers (table above); the other languages have written contracts but no such measurement yet. Every index states how many calls stayed unlinked.
- **A guide, not a proof.** Confidence `high`, `medium` and `low` describe how a call was resolved, not that it runs. Dynamic dispatch, reflection, dependency injection and string-registered routes can leave edges missing or wrong.
- **Lexical, not semantic.** Search matches the words you use, their roots and a small list of common programming synonyms; it does not translate a question or use embeddings. Ask the agent to reformulate a request into code terms — the [agent search guide](docs/AGENT_SEARCH.md) does this.
- **HTTP links are matched, not resolved.** A request and a route are linked by method and path: `medium` for an exact path, `low` when only the end of the path matches (unknown base URL or mount prefix). Requests sent through your own wrapper (`api(path)`), URLs built far from the call, hand-written dispatch and routes in separate repositories are not linked.
- **Candidates only.** `check` and `dead` produce candidates to confirm; `VERIFIED_DEAD` does not authorise a deletion.
- **What is indexed.** Vendored dependencies, build folders, Git-ignored files, symlinks, files over 1 MB and minified files are skipped; add globs to `.cgignore`.
- **Local data.** `.code-graph/graph.db` contains metadata and source excerpts. It excludes itself from Git; do not publish it. See [PRIVACY.md](PRIVACY.md).
- **Measurements.** The [scale results](benchmarks/SCALING.md) describe the tested repositories and hardware. The [agent study](benchmarks/LIVE_RESULTS.md) covers 23 historical bugs from three repositories, with one run per variant.
- **Interface language.** The command line, the engine's messages and the [guide](docs/guide/README.md) are in English; the dashboard, `cg start` and this README are in English and Italian. JSON keys are in English.

```bash
scripts/cg selftest
.venv/bin/python -I tools/parallel_tests.py   # the whole suite in parallel processes
```

<a id="news"></a>
## What's new

**Next version (on main) — calls on objects resolved from declared types in all eight languages, measured against their compilers; Flutter across languages**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/news-coverage-dark.svg">
  <img alt="Share of calls linked, per measured project" src="docs/images/news-coverage-light.svg" width="760">
</picture>

- **Calls on objects.** Receivers are typed from parameters, locals, fields, constructors, casts and declared return types, through inheritance, mixins, extensions and protocols, with overloads chosen as the compiler does: Java's three phases, Swift's argument labels. Each language is measured call by call against its compiler or type checker, with no wrong high-confidence edge in any project ([JAVA](docs/JAVA.md), [DART](docs/DART.md), [SWIFT](docs/SWIFT.md), [GO](docs/GO.md)).
- **`high` means one possible target.** A call through an interface, or to a method overridden in the project, gives medium edges to the declaration and every implementation.
- **Values returned by calls keep their class** in Python and TypeScript (`t = Text().join(...)`, `Color.parse(...)`, `open().load()`), and `with Client() as client` types `client`.
- **Newer syntax is read.** Dart dot shorthands (`.circular(8)`) and null-aware elements (`[?a]`); Swift `@unchecked`, `any`, `nonisolated(unsafe)` and `#if` inside types.
- **Limits are stated.** `cg index` and `cg stats` count, per language, the calls with a project name that stay unlinked; `impact` and `callers` list them. Calls on outside types (`List`, `BuildContext`, Riverpod `ref`) and in generated files (`*.g.dart`) are counted apart, so what is left are real gaps.
- **Flutter platform channels.** `invokeMethod('m')` on a `MethodChannel` links to the Swift, Kotlin or Java code that answers `m`; Kotlin files are indexed for declarations ([CHANNELS](docs/CHANNELS.md)).
- **Flutter named routes.** `pushNamed(Screen.routeName)`, `Navigator.pushNamed(context, '/x')` or a helper fed a route constant link to the screen registered in `routes:` or a `GoRoute`, so `impact` on a screen shows who opens it.
- **Source folders named `storage`, `cache` or `build`** inside `lib/` or `src/` are indexed.
- The [table above](#languages) shows what each language links and what stays unlinked.

**1.9.0 — locate, tests to run, Django scale and measured localization**

- **`locate`.** One command from a request, an issue or a stack trace to the places to change, with their source, callers and tests, within a character budget and with the reading it saved. Requests up to 200,000 characters; on 45 historical bugs a file of the fix is the first candidate in 23 of 44 cases (main before: 10). [Results](benchmarks/locate-bench/RESULTS.md).
- **Tests to run.** `verify` and `review` propose ready commands for pytest, unittest, Go, Jest/Vitest and PHPUnit (with the project's own Python), and print a short readable summary; `review --summary --json` is a compact answer for agents.
- **Django scale.** Python import resolution is indexed: Django indexes in 18 s instead of 98 s, and `review --base` takes 40 s instead of more than 600 s, with identical facts ([receipt](benchmarks/django-scale.json)).
- **Documentation and language.** A full [guide](docs/guide/README.md) with real examples and a reference generated from the code; command line, engine messages and SKILL.md in English.
- **Benchmark results.** The localization benchmark and the study of 23 historical bugs include the protocols and per-case results. [Benchmarks](#benchmarks)
- **Fixes from the field.** PHP enum methods are no longer reported as missing; `cg start` no longer exits silently when its example function has an ambiguous name. License [FSL-1.1-MIT](LICENSE.md).

<details>
<summary><strong>Earlier versions</strong></summary>

- **1.8.0** — Guided start (`cg start` and the dashboard's Start here), Go at SDK scale (52 s for 2.2 million lines), a real-repository pilot on SymPy and benchmarks in the README.
- **1.7.0** — Local hybrid search (SQLite FTS5/BM25 with graph RRF), Go, Dart, Java and Swift adapters, SQLite SQL resource maps and retrieval guidance in the change flow.
- **1.6.5** — Local API catalog (`cg catalog`), more precise Python decorators and receivers, more FastAPI/Flask routes, JS/TS module and reference fixes, `relation` in JSON impact.
- **1.6.4** — More callers found through Python re-exports and typed receivers, callbacks and registered commands as references, JS/TS barrels and path aliases, PHP function imports; fewer false dead-code candidates.
- **1.6.3** — Callers of modules loaded with `importlib` or `runpy`.
- **1.6.2** — Steadier change flow around invalid plan paths, links created by tests, MCP output and signals on macOS.
- **1.6.1** — Command-line confirmation before agent starts, a Claude spending cap, a steadier dashboard and a parallel test runner.
- **1.6.0** — Change with an agent: six steps, isolated worktree, tests before and after, review by the other model; the MCP server.
- **1.5** — Bounded source windows; Understand and change with feature cards and context packets.
- **1.4** — Context within a character budget, diff review with a test plan, the Efficiency panel, English/Italian and light/dark themes.

</details>

Full history: [CHANGELOG.md](CHANGELOG.md).

<a id="community"></a>
## Sponsors, supporters and contributors

code-graph is free to use, and it grows with the people who use it, report what the graph cannot see and talk about it.

<a id="support"></a>
### Support development

If code-graph helps you, [leave a star on GitHub](https://github.com/dagoSte/code-graph) and support my work with a contribution on Ko-fi.

[![ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/J3K52ADG60)

### Supporters and contributors

Code contributors appear on GitHub's [contributors page](https://github.com/dagoSte/code-graph/graphs/contributors). I welcome sponsorships from individuals and organisations that want to support code-graph's development: contribute on [Ko-fi](https://ko-fi.com/J3K52ADG60) or [open an issue](https://github.com/dagoSte/code-graph/issues) to discuss a collaboration.

### Get involved

- **Report a problem or suggest an idea** in the [issues](https://github.com/dagoSte/code-graph/issues). For a security problem, follow [SECURITY.md](SECURITY.md).
- **Contribute** with a [pull request](https://github.com/dagoSte/code-graph/pulls); run `selftest` and the test suite first. Contributions are accepted under the project's [license](LICENSE.md).
- **Tell us how it goes** on your projects: what helped the agent, what was missing, what the graph could not see.
- **Star the repository** and share it if it helps your team.

---

[FSL-1.1-MIT](LICENSE.md): free to use, modify and share for any purpose except a competing product or service; each version becomes MIT two years after release · Developed by Stefano D'Agostino · [GitHub](https://github.com/dagoSte/code-graph)
