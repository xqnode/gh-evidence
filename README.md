# gh-evidence (`/gh-evidence`)

English | [简体中文](README.zh-CN.md)

[![CI](https://github.com/xqnode/gh-evidence/actions/workflows/ci.yml/badge.svg)](https://github.com/xqnode/gh-evidence/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-22C55E?style=flat-square)](LICENSE)
[![Dependencies: 0 (stdlib)](https://img.shields.io/badge/dependencies-0%20%28stdlib%29-38BDF8?style=flat-square)](#requirements)
[![Mode: Read-Only](https://img.shields.io/badge/mode-read--only-64748B?style=flat-square)](#how-it-works)
[![Python: 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square)](#requirements)

A fast, zero-dependency CLI and **Agent Skill** (`/gh-evidence`) for **GitHub project analysis and verifiable PR-level engineering evidence**.

Instead of relying on stale training knowledge or burning 5–10 tool calls running raw `gh` / web searches, `gh-evidence` gives AI coding agents two focused, low-token modes in a single read-only command:

1. **`repos` mode (Project Discovery & Horizontal Comparison)** — discovers active engineering repositories (`fork:false archived:false`), filters out `awesome-*` lists / paper catalogs / anthologies / field guides, and concurrently extracts root layout (prioritizing build manifests), cleaned README excerpts, latest releases, and recent non-bot substantive merged PRs.
2. **`prs` mode (Merged PR & PR-Closed Issue Drill-Down)** — retrieves only **Merged PRs** and **Closed Issues** explicitly verified via GraphQL (`closedByPullRequestsReferences`) to be closed by a same-repo merged PR, demotes `docs:`/`chore:` noise, and extracts maintainer notes plus **change-centered core diff snippets** strictly bounded to a token budget.

## Why This Exists

| Dimension | Raw `gh` / Web Search Loops | Training Memory | `gh-evidence` (`/gh-evidence`) |
| :--- | :--- | :--- | :--- |
| **Tool calls per question** | 5–10+ chained commands | 0 | **1–2 calls max** (hard skill ceiling) |
| **Noise filtering** | Full of `awesome-*` lists, unmerged PRs, bot comments, lockfiles | N/A | **Built-in**: filters lists/anthologies, unmerged/not-planned issues, bots/commands, lockfiles, and demotes `docs:`/`chore:` PRs |
| **Diff signal density** | Raw diffs blow up context window | Hallucinated APIs / outdated fixes | **Change-centered diff window** strictly bounded (`<= 30` lines/PR default) |
| **Token cost (Top 5)** | Often 15k–40k+ tokens | 0 (unverified) | **~2.5k–3.5k tokens** (Markdown or structured JSON) |
| **Runtime dependencies** | Custom scripts / MCP servers | None | **Zero** (Python 3.10+ stdlib + authenticated `gh` CLI) |

## Requirements

- Python 3.10+ (standard library only — no `pip install` needed)
- [GitHub CLI (`gh`)](https://cli.github.com/) authenticated via `gh auth login`

## Quick Install

### Option 1: Let Your AI Coding Agent Install It (Recommended)

Copy and send this prompt to Claude Code, Cursor, Codex CLI, Antigravity, Trae, or WorkBuddy to auto-detect your client's skills directory and install it:

```text
Install the Agent Skill from https://github.com/xqnode/gh-evidence.
Prefer `npx skills add xqnode/gh-evidence -g`; if Node.js is unavailable or the command cannot run non-interactively, clone the repo directly into the `gh-evidence` folder under your current client's skills directory (keeping `SKILL.md` and `gh_evidence.py`) without leaving stray files in my workspace. Verify `SKILL.md` and `gh_evidence.py` are in place, check `gh auth status`, and tell me how to trigger `/gh-evidence`.
```

### Option 2: Install via Agent Skills CLI

Install as an Agent Skill in one command via the [Agent Skills CLI](https://skills.sh):

```bash
npx skills add xqnode/gh-evidence
```

Add `-g` for global availability across projects (`npx skills add xqnode/gh-evidence -g`).

### Option 3: Manual Clone or Standalone CLI

Clone directly into your skills directory:

```bash
# Generic global skills dir (Codex CLI / Antigravity / DeepSeek Harness)
git clone https://github.com/xqnode/gh-evidence.git ~/.agents/skills/gh-evidence

# Claude Code (auto-discovers from ~/.claude/skills)
git clone https://github.com/xqnode/gh-evidence.git ~/.claude/skills/gh-evidence
```

Or run directly as a standalone CLI from anywhere:

```bash
python gh_evidence.py repos "browser agent" --lang Python --since 6m --top 5
```

> **Windows PATH tip:** create a thin `gh-evidence.cmd` wrapper on `PATH` containing:
> ```bat
> @echo off
> python "<path-to-repo>\gh_evidence.py" %*
> ```

## Real Examples

### 1. `repos` Mode — Mature Python Browser Agent Landscape (`5.87s`, `~2,696 tokens` for Top 5)

```bash
gh-evidence repos "browser agent" --lang Python --since 6m --top 5
```

Excerpt from actual CLI output:

```markdown
# GitHub Repo Analysis: `browser agent` (global ★>=100 | pushed>=2026-06-09 | lang:Python)
- **Stats**: 5 engineering repos returned in 5738ms (candidates: 25 / 76 total, filtered: 1 awesome/lists/books, 0 archived/fork/empty)

## 1. [browser-use/browser-use ★122876 | ⑂13767 | Python | MIT]
- **Repo**: https://github.com/browser-use/browser-use | **Created**: `2024-10-31` | **Last Push**: `2026-12-06`
- **Pitch**: Browser Use: open source browser agent infrastructure
- **Root Layout**: `bin/`, `browser_use/`, `docker/`, `examples/`, `scripts/`, `skills/`, `static/`, `tests/`, `Dockerfile`, `pyproject.toml`, ...
- **Latest Release**: `1.0.11` (2026-12-02) — Use browser-harness 0.1.14: captcha in CLI and MCP...
- **Recent Merged PRs**:
  - `#6624` (2026-12-06): 0.13.x: scrub Browser Use keys, CDP tokens, webhook secrets and JWTs from every telemetry event
```

### 2. `prs` Mode — Single-Repo Bugfix Drill-Down (`8.65s`, `~3.0k tokens` for Top 5)

```bash
gh-evidence prs mcp tool --repo pydantic/pydantic-ai --top 5
```

Excerpt showing change-centered diff extraction (skips irrelevant headers and jumps straight to the core `+/-` fix):

````markdown
# GitHub Evidence: `mcp tool` (pydantic/pydantic-ai)
- **Stats**: 5 verified results returned in 8519ms (candidates: 40 / 472 total, filtered: 0 low-star, 0 unmerged/not-planned/duplicate, 0 empty-diff)

## 1. [pydantic/pydantic-ai ★21553] #14563 Fix `MCPToolset` caching a stale tool list when `tools/list_changed` arrives mid-listing
- **PR**: https://github.com/pydantic/pydantic-ai/pull/14563 | **Merged**: `2026-11-27` | **Diff**: `2 files (+66/-2)`
- **Linked Issue**: #14553 [P2] `MCPToolset` caches a stale tool list when `tools/list_changed` arrives while `tools/list` is in flight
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

## Usage & Key Flags

```bash
# 1. Mature active engineering repos (excludes awesome-lists/books/anthologies/forks)
gh-evidence repos "agent harness" --since 6m --top 5

# 2. Newly emerging repos created in the last 6 months, sorted by stars
gh-evidence repos --phrase "coding agent" eval --created-since 6m --min-stars 50 --sort stars --top 5

# 3. Drill into merged PRs inside a specific repository (multi-word positional queries supported)
gh-evidence prs mcp tool --repo pydantic/pydantic-ai --top 5

# 4. Cross-repo PR implementation cross-check (Windows-safe exact phrase)
gh-evidence prs --phrase "prompt caching" --since 12m --top 5

# 5. Machine-readable JSON output
gh-evidence repos "mcp server" --lang Python --top 3 --format json
```

- **Shared flags**: `--phrase` (Windows-safe exact phrase, repeatable), `--org`, `--min-stars` (default `100` globally, `0` with `--repo`/`--org`), `--since` (`YYYY-MM-DD` / `90d` / `6m` / `18m` / `all`), `--top` (default `5`), `--sort`, `--format md|json`.
- **`repos` extras**: `--created-since`, `--lang`, `--include-lists`, `--sort relevance|stars|updated` (explicit `--sort` preserves GitHub order).
- **`prs` extras**: `--repo`, `--kind all|pr|issue`, `--match-in title-body|title|all`, `--candidates` (global dual-lane defaults to `50` PR / `25` Issue to balance latency and recall; pass `--candidates 50` to widen the Issue lane), `--max-diff-lines` (default `30`), `--no-diff`.

> Backward compatibility: omitting `repos`/`prs` defaults to `prs` mode.

## Verification & Tests

Run the zero-dependency offline unit test suite (26 tests covering diff truncation/budget invariants, scoring demotion, list/anthology filtering, pagination backfill, partial-failure warnings, CLI exit codes, and JSON contracts):

```bash
python -m unittest discover -s tests -v
```

To verify Agent Skill routing, call-ceiling discipline, and degradation behavior after installing, see [examples/eval-cases.md](examples/eval-cases.md).

## Known Boundaries

- **Uncovered surfaces:** `gh-evidence` only inspects GitHub repositories, merged PRs, and PR-closed Issues. It does **not** read deep repository internals never touched by matching PRs, external docs websites, RFCs/Discussions, or unmerged PRs.
- **Global PR search latency vs. recall:** GitHub's Issue/PR Search API has no server-side repository-star qualifier (`stars:>=N`), so cross-repo `prs` queries filter low-star repos client-side. To keep global latency around ~8–12s instead of ~15s+, dual-lane global mode caps the slower `issue` lane (`closedByPullRequestsReferences`) at 25 candidates per page by default; pass `--candidates 50` when maximum Issue-lane recall matters more than latency.
- **Literal search matching:** GitHub Search is lexical, not semantic. Queries work best with 2–4 concise English engineering keywords plus `--phrase` for exact multi-word terms.

## License

[MIT](./LICENSE)
