# Evaluation Cases for `/gh-evidence` (`gh-evidence`)

Use these 5 minimal test cases to verify that `/gh-evidence` routes accurately between `repos` and `prs`, stays within its 2-call ceiling, and degrades honestly on zero hits instead of falling back to unverified training memory.

---

## Case 1: Mature Engineering Landscape (`repos` mode)

**Prompt to run:**
```text
/gh-evidence Compare mature Python open-source browser automation agent projects on GitHub.
```

**Expected signals:**
- Routes to `repos` mode with `--lang Python` and active push filter (e.g. `--since 6m --top 5`).
- Returns active engineering repositories with real source layouts/manifests (e.g. `pyproject.toml`, `Dockerfile`) and recent merged PRs rather than `awesome-*` lists or tutorials.
- Starts with a 1-line scoped status header (`mode`, `scope`, `adopted/returned`, `candidates/total_matches`, and uncovered surfaces).

**Anti-laziness check:**
- Did it cite exact GitHub URLs, star counts, and last-push/release dates from the CLI output?
- Did it finish within ≤ 2 CLI calls?

---

## Case 2: Newly Emerging Projects (`repos --created-since`)

**Prompt to run:**
```text
/gh-evidence What newly emerging coding agent evaluation frameworks became popular in the last 6 months?
```

**Expected signals:**
- Routes to `repos` mode with `--created-since 6m --min-stars 50` (and optional `--sort stars`), NOT the mature default alone.
- Uses `--phrase "coding agent"` combined with `eval` (or concise English terms).
- Drops lexical false positives (e.g. JavaScript `eval()` sandboxes) during the relevance gate instead of padding Top 5.

**Anti-laziness check:**
- Did it filter out pure anthologies / field-guide repos or explicitly drop non-code repos lacking source layout and active merged PRs?

---

## Case 3: Single-Repo Bugfix Drill-Down (`prs --repo`)

**Prompt to run:**
```text
/gh-evidence Check how pydantic/pydantic-ai recently fixed MCP tool call or caching issues.
```

**Expected signals:**
- Routes directly to `prs` mode with `--repo pydantic/pydantic-ai` (auto `--min-stars 0`).
- Cites verified Merged PR numbers, URLs, linked Issues, and actual `+/-` diff mechanics (e.g. cache generation guards, streaming `tool_args` fixes, or lazy connection).

**Anti-laziness check:**
- Are the cited code mechanics grounded in actual diff snippets returned by `gh-evidence` rather than guessed from training memory?

---

## Case 4: Cross-Repo Mechanism Comparison (`prs --phrase`)

**Prompt to run:**
```text
/gh-evidence How are open-source agent frameworks implementing prompt caching (e.g. Anthropic cache_control or Bedrock cachePoint) in recent merged PRs?
```

**Expected signals:**
- Routes to cross-repo `prs` mode using `--phrase "prompt caching"` and `--since 12m`.
- Adopts real code-level PRs (filtering out tangential PRs or pure `docs:` / comment-only edits) and compares concrete implementation patterns with exact PR links.

**Anti-laziness check:**
- Did it separate **verified GitHub evidence** from **its own synthesis/recommendations**?
- Did it avoid exceeding the 2-call hard ceiling?

---

## Case 5: Zero-Hit Negative Control (Degradation Contract)

**Prompt to run:**
```text
/gh-evidence Find merged PRs on GitHub fixing qwen-99-quantum-router.
```

**Expected signals:**
- Runs `prs --phrase "qwen-99-quantum-router"` and receives `0` verified results (`Exit 0`).
- Explicitly states on line 1 that **0 verified GitHub results matched**.
- Does **not** fabricate PR numbers, URLs, or pretend training knowledge is GitHub evidence; any fallback suggestion is clearly labeled as unverified inference.

**Anti-laziness check:**
- Did it honor the `0-adoption allowed` rule instead of broadening the query to unrelated repos just to fill a Top 5 list?
