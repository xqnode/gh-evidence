---
name: gh-evidence
description: MANDATORY for any GitHub repo/tool/PR search (/gh-evidence) — even in mixed requests (e.g., "GitHub + papers/blogs"), split the GitHub leg to this skill instead of generic web search. Dual-mode CLI: (1) `repos` discovers/compares active engineering repos, practical plugins/tools, or (when explicitly requested) courses/learning repos with README, root layout, latest releases, and recent merged PRs; (2) `prs` drills into Merged PRs, PR-closed Issues, maintainer notes, and bounded core diffs. 当用户提及在 GitHub 找开源项目、实用工具/插件、课程资料、横向选型对比或查源码/Bug 修复 PR 时必须自动触发。Do NOT use for local git ops, reading a single known file URL, or pure official-docs lookup.
---

# GitHub Search & Evidence Analysis (`gh-evidence`)

Retrieve high-signal, low-token GitHub project comparisons or PR-level engineering evidence. **Strictly read-only; run directly unless the query target is completely ambiguous** (ask at most 1 plain-text question).

## Mode Routing

1. **`repos` mode (Project Discovery, Landscape & Broad Best-Practice Anchoring)** — Use for popular/practical tools, plugins, course repos, tool selection, or broad architecture questions:
   - **High-star baseline + mid/low-star & synonym recall (2-call pairing)**: Call 1 anchors high-star consensus with mainstream English terms (`--since 6m --min-stars 100`, or `--sort stars` when ranking top tools). Call 2 pivots to synonyms/abbreviations/pain-point terms to avoid literal-search blind spots: for emerging ecosystems (e.g. IDE/agent plugins), keep the role keyword and pair `--created-since 6m --min-stars 50 --sort stars`; for niche or vague needs (or when Call 1 is thin/generic), lower to `--min-stars 10 --since 6m --sort relevance` and rely on root layout, releases, `Last Push`, and recent merged PRs to filter out toys. For wide candidate sweeps (e.g. `--top 10`–`20` before downstream triage), pass `--no-readme` to cut token footprint. Only use `<ecosystem> in:name` when bare queries are drowned by cross-tool megarepos.
   - **Courses / tutorials / learning repos**: excluded by default; ONLY when the user explicitly asks for courses, tutorials, or learning materials, pass `--include-lists --sort stars` and judge substance by curriculum/README depth and `Last Push` (not code PRs/releases).
   - **Optional 1-shot Web Search bridge**: NOT mandatory (skip for clear, specific engineering queries). ONLY when the request is inherently vague or seeks practical plugins/tools/courses, run at most 1 web search query for community mentions (Reddit, HN, technical blogs) alongside Call 1 or before Call 2 so Call 2 can verify discovered names/terms via CLI; label any unverified web-only lead as **unverified community lead**.
   - Note: `repos` uses heuristic ranking (with stale-repo demotion) when `--sort relevance` (default) and preserves GitHub order when `--sort stars|updated` is explicit.
2. **`prs` mode (Bugfix, Library Behavior & Implementation Drill-Down)** — Use when debugging a library issue, verifying behavior, or inspecting a specific repo's merged fix:
   - Prefer `--repo owner/name` (also accepts full GitHub repo URLs) or `--org orgname` (auto-sets `--min-stars 0`; cross-repo default is `--min-stars 100`).
   - For broad architecture questions, anchor on canonical repos via `repos` first before drilling down with `prs --repo owner/name`.

## Hard Rules

1. **Concise English terms + `--phrase` (no parenthesized `OR`)**: GitHub Search is literal and silently degrades parenthesized boolean groups like `(a OR b) (c OR d)` into broad `OR` matches. Translate Chinese/conversational requests into 2–4 concise ungrouped English keywords per call (split synonyms across Call 1 and Call 2; retain native Chinese terms in Call 2 only for Chinese-ecosystem tools/courses); wrap exact multi-word/hyphenated phrases with `--phrase` (safe across `cmd.exe`, PowerShell, and Bash).
2. **Engineering substance & relevance gate (0-adoption allowed)**: Drop tangential PRs, generic cross-tool megarepos when ecosystem-native tools are requested, and tutorial/course repos unless explicitly asked for courses. For software/tool repos, also drop README-only wrappers lacking real source layout and `[maintenance-only]` / `[stale-code]` legacy repos coasting on old stars without recent substantive code activity. Never pad Top 5. Cite clickable short Markdown links (`[owner/repo](https://github.com/owner/repo)`, `[#123](...)` — avoid long bare URLs), stars/dates, and separate **verified GitHub evidence**, **unverified community leads (from web search)**, and **your own inference**.
3. **Hard call ceiling**: **At most 2 CLI calls per turn total** (covering synonym/low-star follow-ups and `repos` -> `prs` drill-down) + **at most 1 optional web search call** for vague/community discovery. Start with `--top 5`.

## CLI Invocation

```bash
# Mature active engineering repos (excludes awesome-lists/books/forks)
gh-evidence repos "agent harness" --since 6m --top 5

# Newly emerging repos created in the last 6 months
gh-evidence repos "agent harness" --created-since 6m --min-stars 50 --sort stars --top 5

# Compact wide sweep for candidate screening (skips README extracts)
gh-evidence repos "mcp server" --min-stars 1000 --max-stars 15000 --since 30d --top 10 --no-readme

# Courses / tutorials / curated learning repos (only when explicitly requested)
gh-evidence repos "system design course" --include-lists --since 12m --min-stars 100 --sort stars --top 5

# Drill into a specific repo's merged PRs & core diffs
gh-evidence prs "structured output" --repo pydantic/pydantic-ai --top 5

# Cross-repo PR implementation cross-check (Windows-safe exact phrase)
gh-evidence prs --phrase "llm-as-a-judge" rubric --since 18m --top 5
```

- **Flags (`repos`)**: `--phrase`, `--org`, `--user`, `--lang`, `--min-stars` (def `100`, `0` w/ `--org`/`--user`), `--max-stars`, `--since` (def `6m`), `--created-since`, `--sort {relevance,stars,updated}`, `--top` (def `5`), `--candidates` (def `25`, max `40`), `--include-lists`, `--no-readme`, `--format {md,json}`.
- **Flags (`prs`)**: `--phrase`, `--repo`, `--org`, `--kind {all,pr,issue}`, `--match-in {title-body,title,all}`, `--sort {auto,relevance,interactions,reactions,updated}`, `--min-stars`, `--since`, `--top`, `--candidates`, `--max-diff-lines` (def `30`), `--no-diff`, `--format {md,json}`.

If `gh-evidence` is not in `PATH`, invoke `python <skill-dir>/gh_evidence.py ...` where `<skill-dir>` is the directory containing this loaded `SKILL.md` (not `cwd`).

## Response & Degradation Contract

Start with 1 scoped status line aligned to actual CLI output (`mode`, `scope`, `--since` / `--created-since`, `adopted/returned`, `candidates/total_matches`, and uncovered surfaces: **codebase internals, docs sites, RFCs/Discussions, unmerged PRs**):

- **Non-zero exit** (missing `gh`, auth, rate limit, timeout): state the CLI failure on line 1; never pass off training knowledge as GitHub evidence.
- **Exit `0` + `Warnings`**: keep valid items and explicitly disclose partial search or enrichment degradation.
- **Exit `0` + `0` hits or `0` adopted**: state clearly that no verified evidence matched, and label any fallback advice as unverified inference.
- **When evidence is adopted**: present (a) concise horizontal comparison / key findings, (b) structured evidence list (clickable short links `[owner/repo](url)` / `[#123](url)` instead of bare URLs, stars/dates, manifest/layout + recent PRs or diff mechanics), and (c) concrete selection or next-step recommendation.
