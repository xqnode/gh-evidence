# gh-evidence (`/gh-evidence`)

English | [简体中文](README.zh-CN.md)

[![CI](https://github.com/xqnode/gh-evidence/actions/workflows/ci.yml/badge.svg)](https://github.com/xqnode/gh-evidence/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-22C55E?style=flat-square)](LICENSE)
[![Dependencies: 0 (stdlib)](https://img.shields.io/badge/dependencies-0%20%28stdlib%29-38BDF8?style=flat-square)](#standalone-cli-usage)
[![Mode: Read-Only](https://img.shields.io/badge/mode-read--only-64748B?style=flat-square)](#how-it-works)
[![Python: 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square)](#quick-install)

A fast, zero-dependency CLI and **Agent Skill** (`/gh-evidence`) for **GitHub project analysis and verifiable PR-level engineering evidence**.

Instead of relying on stale training knowledge or burning 5–10 tool calls running raw `gh` / web searches, `gh-evidence` gives AI coding agents two focused, low-token modes in a single read-only command:

1. **`repos` mode (Project Discovery & Horizontal Comparison)** — discovers active engineering repositories (`fork:false archived:false`), filters out `awesome-*` lists / paper catalogs / anthologies / field guides, and concurrently extracts root layout (prioritizing build manifests), cleaned README excerpts, latest releases, and recent non-bot substantive merged PRs.
2. **`prs` mode (Merged PR & PR-Closed Issue Drill-Down)** — retrieves only **Merged PRs** and **Closed Issues** explicitly verified via GraphQL (`closedByPullRequestsReferences`) to be closed by a same-repo merged PR, demotes `docs:`/`chore:` noise, and extracts maintainer notes plus **change-centered core diff snippets** strictly bounded to a token budget.

## Quick Install

> Prerequisites: Any AI coding agent that supports Agent Skills, **Python 3.10+** (standard library only — no `pip install`), and [GitHub CLI (`gh`)](https://cli.github.com/) authenticated via `gh auth login` (check with `gh auth status`).

### Option 1: Let Your AI Coding Agent Install It (Recommended)

Copy and send this prompt to Claude Code, Cursor, Codex CLI, Antigravity, Trae, or WorkBuddy:

```text
Please install the Agent Skill: https://github.com/xqnode/gh-evidence
Then tell me how to use it.
```

### Option 2: Install via Agent Skills CLI

Install globally via [Agent Skills CLI](https://skills.sh) (requires Node.js; drop `-g` to install only for the current project):

```bash
npx skills add xqnode/gh-evidence -g
```

## How to Use After Installing

### 1. Confirm `gh` Auth and Trigger It

1. Make sure your GitHub CLI is logged in (`gh auth status`; if not, run `gh auth login`). `gh-evidence` is strictly read-only and never modifies local or remote repositories.
2. Type `/gh-evidence` followed by your question in chat; if your client does not autocomplete slash commands, send plain language such as `"Use gh-evidence to compare active Python browser agent repos on GitHub"`.
3. **How to confirm it is active:** the agent invokes `gh_evidence.py` (or `gh-evidence`) directly and starts its reply with a **1-line scoped status header** (`mode`, `scope`, `adopted/returned`, `candidates/total_matches`, and uncovered surfaces), followed by clickable GitHub links, star counts, dates, and real layout/PR/diff evidence within a **2-call ceiling per turn**. If `0` results match or `gh` is unauthenticated, it reports that upfront instead of falling back to training memory.

### 2. Copy-Paste Starter Prompts (Pick Your Scenario)

**Scenario A: Landscape & Tool Selection (`repos` mode)**

```text
/gh-evidence Compare mature Python open-source browser automation agent projects on GitHub, including core repo layouts and recent substantive updates.
```

**Scenario B: Newly Emerging Projects in the Last 6 Months (`repos --created-since`)**

```text
/gh-evidence What newly emerging coding agent evaluation frameworks became popular in the last 6 months? Exclude awesome-lists and pure doc repos.
```

**Scenario C: Single-Repo Bugfix & Implementation Drill-Down (`prs --repo`)**

```text
/gh-evidence Check how pydantic/pydantic-ai recently fixed MCP tool list caching or invocation bugs in merged PRs, and explain the core diff mechanics.
```

**Scenario D: Cross-Repo Mechanism Comparison (`prs --phrase`)**

```text
/gh-evidence How are open-source agent frameworks implementing prompt caching in recent merged PRs? Compare concrete implementations across repos.
```

> Tip: `awesome-*` lists, books, and course repositories are excluded by default. If you specifically want courses or curated learning repos (for example, `"Find high-star system design course repos on GitHub"`), state it explicitly and the skill will pass `--include-lists --sort stars`.

### 3. What Happens Next (Two Modes)

| Mode | When It Runs | What You Get Back |
| :--- | :--- | :--- |
| **`repos` mode** | Project discovery, practical tool/plugin selection, or landscape comparison | Runs 1–2 concise English queries (high-star baseline plus optional synonym or emerging-repo recall), filters out lists/books/stale wrappers, and returns verified `[owner/repo]` links, stars, last-push/release dates, root manifests, and recent merged PRs. |
| **`prs` mode** | Debugging a library issue, checking real behavior, or comparing code-level implementations | Searches merged PRs and GraphQL-verified PR-closed Issues (`--repo`/`--org` or cross-repo), demotes `docs:`/`chore:` noise, and cites exact PR numbers, linked Issues, maintainer verdicts, and bounded core `+/-` diff snippets. |

> For vague community tool/plugin discovery, the skill may run at most 1 optional web search to uncover names before verifying them on GitHub; any unverified web-only item is labeled as an **unverified community lead**.

## Real Examples

### 1. `repos` Mode — Mature Python Agentic RAG Landscape (`5.8s`, `~2.7k tokens` for Top 5; `~2.1k` with `--no-readme`)

```bash
python gh_evidence.py repos "agentic rag" --lang Python --since 6m --top 5
```

Excerpt from actual CLI output:

```markdown
# GitHub Repo Analysis: `agentic rag` (global ★>=100 | pushed>=2026-06-18 | lang:Python)
- **Stats**: 5 engineering repos returned in 5739ms (candidates: 25 / 236 total, filtered: 4 awesome/lists/books, 0 archived/fork/empty)

## 1. [volcengine/OpenViking](https://github.com/volcengine/OpenViking) (★43662 | ⑂3690 | Org | Python | AGPL-3.0)
- **Created**: `2026-01-05` | **Last Push**: `2026-12-14` | **Open**: 586 issues / 1315 PRs | **Topics**: `context-database, agentic-rag, agent-memory, self-evolving, agent-plugins, dsh-plugin`
- **Pitch**: Self-evolving Context Database for AI Agents. Unify Agent Memory, Knowledge RAG and Skills.
- **Root Layout**: `agent-plugins/`, `benchmark/`, `bot/`, `crates/`, `deploy/`, `docs/`, `examples/`, `frontend/`, `integrations/`, `Cargo.toml`, `Dockerfile`, `Makefile`, `docker-compose.yml`, `pyproject.toml`, `setup.py`
- **Latest Release**: `v0.5.9` (2026-12-14) — ...
- **Recent Merged PRs**:
  - [#9353](https://github.com/volcengine/OpenViking/pull/9353) (2026-12-14): feat(superagent): resume fresh sessions from SQLite and switch OpenViking from now on
```

### 2. `prs` Mode — Single-Repo Bugfix Drill-Down (`6.9s`, `~4.1k tokens` for Top 5 with diffs)

```bash
python gh_evidence.py prs mcp tool --repo pydantic/pydantic-ai --top 5
```

Excerpt showing source-first file prioritization and change-centered diff extraction (demotes tests/generated files, skips leading imports, and jumps straight to the core `+/-` fix):

````markdown
# GitHub Evidence: `mcp tool` (pydantic/pydantic-ai)
- **Stats**: 5 verified results returned in 6766ms (candidates: 40 / 544 total, filtered: 0 low-star, 0 unmerged/not-planned/duplicate, 0 empty-diff)

## 4. [pydantic/pydantic-ai](https://github.com/pydantic/pydantic-ai) (★21701) — [#14563](https://github.com/pydantic/pydantic-ai/pull/14563) Fix `MCPToolset` caching a stale tool list when `tools/list_changed` arrives mid-listing
- **Merged**: `2026-11-27` | **Diff**: `2 files (+66/-2)` | **Reactions**: `0`
- **Linked Issue**: [#14553](https://github.com/pydantic/pydantic-ai/issues/14553) [P2] `MCPToolset` caches a stale tool list when `tools/list_changed` arrives while `tools/list` is in flight
- **Key Files**: `pydantic_ai_slim/pydantic_ai/mcp.py` (+7/-1), `tests/test_mcp.py` (+59/-1)
```diff
# pydantic_ai_slim/pydantic_ai/mcp.py (modified)
@@ -1484,8 +1488,10 @@ async def list_tools(self) -> list[mcp_types.Tool]:
... (skipped 19 lines)
         if self.cache_tools and self._cached_tools is not None:
             return self._cached_tools
         async with self._connected():
+            generation = self._tools_cache_generation
             tools = await self.client.list_tools()
-            if self.cache_tools:
+            # A `list_changed` notification that arrived while the request was in flight makes this list stale.
+            if self.cache_tools and generation == self._tools_cache_generation:
                 self._cached_tools = tools
             return tools
```
````

## Why Not Raw `gh` Commands or Web Search?

| Dimension | Raw `gh` / Web Search Loops | Training Memory | `gh-evidence` (`/gh-evidence`) |
| :--- | :--- | :--- | :--- |
| **Tool calls per question** | 5–10+ chained commands | 0 | **1–2 calls max** (hard skill ceiling) |
| **Noise filtering** | Full of `awesome-*` lists, unmerged PRs, bot comments, lockfiles | N/A | **Built-in**: filters lists/anthologies, unmerged/not-planned issues, bots/commands, lockfiles, and demotes `docs:`/`chore:` PRs |
| **Diff signal density** | Raw diffs blow up context window | Hallucinated APIs / outdated fixes | **Change-centered diff window** strictly bounded (`<= 30` lines/PR default) |
| **Token cost (Top 5)** | Often 15k–40k+ tokens | 0 (unverified) | **~2.0k–4.2k tokens** (`repos` ~2.7k / ~2.1k w/ `--no-readme`; `prs` ~4.0k w/ diffs) |
| **Runtime dependencies** | Custom scripts / MCP servers | None | **Zero** (Python 3.10+ stdlib + authenticated `gh` CLI) |

## How It Works

```mermaid
flowchart TD
    U["User query or /gh-evidence"] --> R{"Route Mode"}
    R -- "Project discovery / landscape" --> M1["repos mode: GraphQL repo search"]
    M1 --> F1["Filter forks, archived, awesome lists, books & anthologies"]
    F1 --> E1["Concurrent enrich: root manifests, README, release, substantive PRs"]
    R -- "Bugfix / library behavior / impl" --> M2["prs mode: dual-lane GraphQL search"]
    M2 --> F2["Verify merged PRs & same-repo PR-closed Issues + star filter + demote docs/chore"]
    F2 --> E2["Bounded concurrent enrich: summaries, maintainer verdicts & change-centered diffs"]
    E1 --> O["Compact Markdown or JSON output + explicit degradation contract"]
    E2 --> O
```

## Standalone CLI Usage

Requires **Python 3.10+** (zero third-party packages) and authenticated `gh` CLI (`gh auth login`). **On macOS / Linux, use `python3` if `python` is not available.** Run from the root of a cloned `gh-evidence` repository (or replace `gh_evidence.py` with the script path under your installed skills folder):

```bash
# 1. Mature active engineering repos (excludes awesome-lists/books/anthologies/forks)
python gh_evidence.py repos "agent harness" --since 6m --top 5

# 2. Newly emerging repos created in the last 6 months, sorted by stars
python gh_evidence.py repos --phrase "coding agent" eval --created-since 6m --min-stars 50 --sort stars --top 5

# 3. Drill into merged PRs inside a specific repository (multi-word positional queries supported)
python gh_evidence.py prs mcp tool --repo pydantic/pydantic-ai --top 5

# 4. Cross-repo PR implementation cross-check (Windows-safe exact phrase)
python gh_evidence.py prs --phrase "prompt caching" --since 12m --top 5

# 5. Machine-readable JSON output
python gh_evidence.py repos "mcp server" --lang Python --top 3 --format json
```

- **Shared flags**: `--phrase` (Windows-safe exact phrase, repeatable), `--org`, `--min-stars` (default `100` globally, `0` with `--repo`/`--org`), `--since` (`YYYY-MM-DD` / `90d` / `6m` / `18m` / `2y`; in `repos` defaults to `6m` and also accepts `all`), `--top` (default `5`), `--sort`, `--format md|json`.
- **`repos` extras**: `--user`, `--max-stars`, `--created-since`, `--lang` (auto-quotes multi-word names like `"Jupyter Notebook"`), `--candidates` (default `25`, max `40`), `--include-lists`, `--no-readme` (skips README fetch/render for compact wide sweeps), `--sort relevance|stars|updated` (explicit `--sort` preserves GitHub order; output includes `User`/`Org` owner type, open issues/PRs load, and substantive recent PRs ordered by `mergedAt` DESC from the 20 most recently updated merged PRs, with chores/releases backfilled last).
- **`prs` extras**: `--repo` (accepts `owner/repo` or full GitHub repo URL), `--kind all|pr|issue` (with graceful partial degradation if one dual-lane query times out), `--match-in title-body|title|all`, `--sort auto|relevance|interactions|reactions|updated`, `--candidates` (global dual-lane defaults to `50` PR / `25` Issue to balance latency and recall; pass `--candidates 50` to widen the Issue lane; repo/org defaults to `20`), `--max-diff-lines` (default `30`), `--no-diff`.

> Backward compatibility: omitting `repos`/`prs` defaults to `prs` mode. On Windows, if you want a global `gh-evidence` shortcut on `PATH`, add a `gh-evidence.cmd` wrapper containing `@echo off` and `python "<path-to-repo>\gh_evidence.py" %*`.

### Verification & Tests

Run the zero-dependency offline unit test suite (43 tests total: 41 always-on offline tests covering source-first diff prioritization, added-file header skipping & budget invariants, GraphQL `Bot` filtering & `mergedAt` sorting, direct-push activity detection, dual-lane partial degradation, input normalization/typo guards, `--no-readme` / `--user` / `--max-stars`, pagination backfill, partial-failure warnings, CLI exit codes, and JSON contracts, plus 2 optional env-gated local install smoke tests):

```bash
python -m unittest discover -s tests -v
```

To verify Agent Skill routing, call-ceiling discipline, and degradation behavior after installing, see [examples/eval-cases.md](examples/eval-cases.md).

## Known Boundaries

- **Uncovered surfaces:** `gh-evidence` only inspects GitHub repositories, merged PRs, and PR-closed Issues. It does **not** read deep repository internals never touched by matching PRs, external docs websites, RFCs/Discussions, or unmerged PRs.
- **Global PR search latency vs. recall:** GitHub's Issue/PR Search API has no server-side repository-star qualifier (`stars:>=N`), so cross-repo `prs` queries filter low-star repos client-side. To keep global latency around ~8–12s instead of ~15s+, dual-lane global mode caps the slower `issue` lane (`closedByPullRequestsReferences`) at 25 candidates per page by default; pass `--candidates 50` when maximum Issue-lane recall matters more than latency.
- **Literal search matching:** GitHub Search is lexical, not semantic. Queries work best with 2–4 concise English engineering keywords plus `--phrase` for exact multi-word terms.

## Repository Layout

```text
gh-evidence/
├── SKILL.md                     # Agent Skill instructions (/gh-evidence)
├── gh_evidence.py               # Zero-dependency dual-mode GitHub search & evidence CLI
├── tests/
│   └── test_gh_evidence.py      # Offline unittest suite (43 tests: 41 offline + 2 env-gated)
├── examples/
│   └── eval-cases.md            # 5 post-install skill routing & degradation eval cases
├── llms.txt                     # Machine-readable index for AI retrieval / RAG
├── README.zh-CN.md              # 简体中文说明
└── LICENSE                      # MIT
```

## License

[MIT](LICENSE)
