# gh-evidence

A fast, zero-dependency CLI and Agent Skill for **GitHub project analysis and verifiable engineering evidence**.

Instead of relying on stale training knowledge or wasting 5–10 tool calls running raw `gh` commands, `gh-evidence` gives AI agents two focused, low-token modes in a single command:

1. **`repos` mode (Project Discovery & Horizontal Analysis)**
   - Searches active repositories (`fork:false archived:false`, default `stars >= 100`, `pushed >= 6m`).
   - Automatically filters out `awesome-*` lists, paper catalogs, roadmaps, and pure book repos (by name, description, and GitHub topics), with 1-page cursor backfill.
   - Concurrently extracts each repo's **root layout (prioritizing build/stack manifests like `pyproject.toml`/`package.json`)**, **cleaned README excerpt**, **latest release**, and **recent non-bot merged PRs**.
2. **`prs` mode (Merged PR & PR-Closed Issue Drill-Down)**
   - Keeps only **Merged PRs** (`is:pr is:merged`) and **Closed Issues** explicitly verified via GraphQL `closedByPullRequestsReferences` to be closed by a same-repo merged PR.
   - Extracts **maintainer notes/reviews** (`OWNER`/`MEMBER`/`COLLABORATOR`, bots/commands filtered) and **compact core diff snippets** (auto-skipping lockfiles, `.jsonl`/data blobs, migrations, and leading import blocks).

## Requirements

- Python 3.10+ (standard library only — zero `pip install` needed)
- [GitHub CLI (`gh`)](https://cli.github.com/) authenticated via `gh auth login`

## Install / Quick Start

```bash
# Run directly without installation
python gh_evidence.py repos "agent harness" --since 6m --top 5

# Optional Windows PATH wrapper (e.g. gh-evidence.cmd on PATH)
# @echo off
# python "<path-to-repo>\gh_evidence.py" %*

# Optional Agent Skill installation
# Copy SKILL.md and gh_evidence.py (or a thin wrapper) into ~/.agents/skills/gh-evidence/

# Run offline unit tests (stdlib unittest, zero dependencies)
python -m unittest discover -s tests -v
```

## Usage & Key Flags

```bash
# 1. Mature active engineering repos (excludes awesome-lists/books/forks)
gh-evidence repos "agent harness" --since 6m --top 5

# 2. Newly emerging repos created in the last 6 months, sorted by stars
gh-evidence repos "agent harness" --created-since 6m --min-stars 50 --sort stars --lang Python --top 5

# 3. Drill into merged PRs inside a specific repository
gh-evidence prs "structured output" --repo pydantic/pydantic-ai --top 5

# 4. Cross-repo PR implementation cross-check (Windows-safe exact phrase)
gh-evidence prs --phrase "llm-as-a-judge" rubric --since 18m --top 5
```

- **Shared flags**: `--phrase` (Windows-safe exact phrase, repeatable), `--org`, `--min-stars` (default `100` globally, `0` with `--repo`/`--org`), `--since` (`YYYY-MM-DD` / `90d` / `6m` / `18m` / `all`), `--top` (default `5`), `--sort`, `--format md|json`.
- **`repos` extras**: `--created-since`, `--lang`, `--include-lists`, `--sort relevance|stars|updated` (explicit `--sort` preserves GitHub order).
- **`prs` extras**: `--repo`, `--kind all|pr|issue`, `--match-in title-body|title|all`, `--max-diff-lines`, `--no-diff`.

> Backward compatibility: omitting `repos`/`prs` defaults to `prs` mode.
