---
name: gh-evidence
description: Dual-mode GitHub search & engineering analysis CLI (/gh-evidence): (1) `repos` discovers and compares active, non-awesome engineering repositories with README, root layout, latest releases, and recent merged PRs; (2) `prs` drills into Merged PRs, PR-closed Issues, maintainer notes, and compact core diffs. 检索并分析 GitHub 热门/成熟工程项目、横向选型对比，或下钻查库 Bug 真实修复 PR（/gh-evidence）。Do NOT use for local git ops, inspecting a single known URL, or pure official-docs lookup.
---

# GitHub Search & Evidence Analysis (`gh-evidence`)

Retrieve high-signal, low-token GitHub project comparisons or PR-level engineering evidence. **Strictly read-only; run directly unless the query target is completely ambiguous** (ask at most 1 plain-text question).

## Mode Routing

1. **`repos` mode (Project Discovery, Landscape & Broad Best-Practice Anchoring)** — Use for mature/popular projects, tool selection, or broad architecture/pattern questions (e.g. "最近热门的 harness 项目", "LLM-as-a-Judge 开源方案"):
   - **Mature / full-lifecycle benchmarks**: default `--since 6m --min-stars 100` (active pushes, non-awesome/non-fork); keeps active high-star repos regardless of creation age while `[maintenance-only]` / `[stale-code]` flags expose legacy repos coasting on old stars.
   - **Newly emerging / fast-evolving ecosystems ("最近热门/新项目", e.g. AGY plugins)**: keep the role keyword in the query (e.g. `antigravity plugin`, not bare `antigravity`), and pair 2 complementary calls within the 2-call ceiling — (a) `--since 6m --sort stars` so active 6–12m high-star plugins are not cut off by age, and (b) `--created-since 6m --min-stars 50 --sort stars` to surface newly created native plugins (including abbreviation- or capability-named repos). Only use `<ecosystem> in:name` when searching standalone ecosystem utilities and bare queries are drowned by cross-tool megarepos.
   - Note: `repos` uses heuristic ranking (with stale-repo demotion) when `--sort relevance` (default) and preserves GitHub order when `--sort stars|updated` is explicit.
2. **`prs` mode (Bugfix, Library Behavior & Implementation Drill-Down)** — Use when debugging a library issue, verifying behavior, or inspecting a specific repo's merged fix:
   - Prefer `--repo owner/name` or `--org orgname` (auto-sets `--min-stars 0`; cross-repo default is `--min-stars 100`).
   - For broad architecture questions, anchor on canonical repos via `repos` first before drilling down with `prs --repo owner/name`.

## Hard Rules

1. **Concise English terms + `--phrase`**: GitHub Search is literal. Translate Chinese/conversational requests into 2–4 English engineering keywords; wrap exact multi-word/hyphenated phrases with `--phrase` (safe across `cmd.exe`, PowerShell, and Bash).
2. **Engineering substance & relevance gate (0-adoption allowed)**: Drop tangential PRs, tutorial/course repos, README-only wrappers lacking real source layout, `[maintenance-only]` / `[stale-code]` legacy repos coasting on old stars without recent substantive PRs/releases, and generic cross-tool megarepos when the user asked for ecosystem-native tools—never pad Top 5. Cite exact URLs, stars/dates, and separate **verified GitHub evidence** from **your own inference**.
3. **Hard call ceiling**: **At most 2 CLI calls per turn total** (covering retries on <2 relevant hits and combined `repos` -> `prs` drill-down). Start with `--top 5`.

## CLI Invocation

```bash
# Mature active engineering repos (excludes awesome-lists/books/forks)
gh-evidence repos "agent harness" --since 6m --top 5

# Newly emerging repos created in the last 6 months
gh-evidence repos "agent harness" --created-since 6m --min-stars 50 --sort stars --top 5

# Drill into a specific repo's merged PRs & core diffs
gh-evidence prs "structured output" --repo pydantic/pydantic-ai --top 5

# Cross-repo PR implementation cross-check (Windows-safe exact phrase)
gh-evidence prs --phrase "llm-as-a-judge" rubric --since 18m --top 5
```

If `gh-evidence` is not in `PATH`, invoke `python <skill-dir>/gh_evidence.py ...` where `<skill-dir>` is the directory containing this loaded `SKILL.md` (not `cwd`).

## Response & Degradation Contract

Start with 1 scoped status line aligned to actual CLI output (`mode`, `scope`, `--since` / `--created-since`, `adopted/returned`, `candidates/total_matches`, and uncovered surfaces: **codebase internals, docs sites, RFCs/Discussions, unmerged PRs**):

- **Non-zero exit** (missing `gh`, auth, rate limit, timeout): state the CLI failure on line 1; never pass off training knowledge as GitHub evidence.
- **Exit `0` + `Warnings`**: keep valid items and explicitly disclose partial enrichment failure.
- **Exit `0` + `0` hits or `0` adopted**: state clearly that no verified evidence matched, and label any fallback advice as unverified inference.
- **When evidence is adopted**: present (a) concise horizontal comparison / key findings, (b) structured evidence list (URLs, stars/dates, manifest/layout + recent PRs or diff mechanics), and (c) concrete selection or next-step recommendation.
