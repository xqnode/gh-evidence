#!/usr/bin/env python3
"""gh-evidence: Fast, zero-dependency GitHub search & engineering analysis CLI.

Dual-mode tool:
  1. `repos`: Discover and compare active, non-awesome engineering repositories
     (root layout with build manifests, cleaned README, latest release, recent merged PRs).
  2. `prs`: Drill into verifiable Merged PRs, Issues verified to be closed by a
     same-repo Merged PR, maintainer notes/reviews, and compact core diff snippets.

Requires: Python 3.10+ (stdlib only) and authenticated GitHub CLI (`gh`).
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import html
import json
import math
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from typing import Any

# Ensure UTF-8 stdout/stderr on Windows terminals
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

TRUSTED_ASSOCIATIONS = {"OWNER", "MEMBER", "COLLABORATOR"}

BOT_LOGIN_PATTERNS = (
    "[bot]",
    "bot",
    "github-actions",
    "dependabot",
    "renovate",
    "codecov",
    "sonarcloud",
    "vercel",
    "netlify",
    "claassistant",
    "changeset-bot",
    "coderabbitai",
    "cursor",
    "greptile",
    "copilot",
    "mergify",
    "release-please",
    "pre-commit-ci",
    "allcontributors",
    "sourcery-ai",
    "gemini-code-assist",
    "qodo-merge-pro",
    "ellipsis-dev",
    "devin-ai-integration",
    "sweep-ai",
    "greenkeeper",
    "imgbot",
    "snyk-bot",
)

NOISE_FILENAMES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "uv.lock",
    "poetry.lock",
    "cargo.lock",
    "go.sum",
    "gemfile.lock",
    "composer.lock",
    "pdm.lock",
    "bun.lockb",
    "bun.lock",
    "flake.lock",
}

NOISE_EXTENSIONS = (
    ".min.js",
    ".min.css",
    ".map",
    ".snap",
    ".svg",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".pdf",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".pyc",
    ".whl",
    ".jsonl",
    ".ndjson",
    ".csv",
    ".tsv",
    ".parquet",
    "_gen.go",
    ".pb.go",
    "_pb2.py",
    "_pb2.pyi",
    ".generated.ts",
    ".generated.js",
    ".gen.ts",
    ".g.dart",
)

NOISE_DIR_PARTS = ("/dist/", "/build/", "/vendor/", "/node_modules/", "/__snapshots__/")

PR_SEARCH_GRAPHQL = """
query SearchMergedPRs($q: String!, $limit: Int!, $after: String) {
  search(query: $q, type: ISSUE, first: $limit, after: $after) {
    issueCount
    pageInfo {
      hasNextPage
      endCursor
    }
    nodes {
      ... on PullRequest {
        number
        title
        url
        merged
        mergedAt
        changedFiles
        additions
        deletions
        reactions { totalCount }
        repository {
          nameWithOwner
          stargazerCount
        }
        closingIssuesReferences(first: 2) {
          nodes {
            number
            title
            url
            repository {
              nameWithOwner
            }
          }
        }
      }
    }
  }
}
"""

ISSUE_SEARCH_GRAPHQL = """
query SearchPRClosedIssues($q: String!, $limit: Int!, $after: String) {
  search(query: $q, type: ISSUE, first: $limit, after: $after) {
    issueCount
    pageInfo {
      hasNextPage
      endCursor
    }
    nodes {
      ... on Issue {
        number
        title
        url
        stateReason
        reactions { totalCount }
        repository {
          nameWithOwner
          stargazerCount
        }
        closedByPullRequestsReferences(first: 2, includeClosedPrs: false) {
          nodes {
            number
            title
            url
            merged
            mergedAt
            changedFiles
            additions
            deletions
            repository {
              nameWithOwner
            }
          }
        }
      }
    }
  }
}
"""

PR_ENRICH_GRAPHQL = """
query EnrichPR($owner: String!, $name: String!, $prNumber: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $prNumber) {
      bodyText
      comments(last: 10) {
        nodes {
          author { __typename login }
          authorAssociation
          bodyText
          createdAt
        }
      }
      reviews(last: 8) {
        nodes {
          author { __typename login }
          authorAssociation
          state
          bodyText
          submittedAt
        }
      }
    }
  }
}
"""

ISSUE_COMMENTS_GRAPHQL = """
query EnrichIssue($owner: String!, $name: String!, $issueNumber: Int!) {
  repository(owner: $owner, name: $name) {
    issue(number: $issueNumber) {
      bodyText
      comments(last: 10) {
        nodes {
          author { __typename login }
          authorAssociation
          bodyText
          createdAt
        }
      }
    }
  }
}
"""


@dataclass
class Verdict:
    author: str
    role: str
    source: str  # "comment" | "review"
    text: str
    date: str


@dataclass
class DiffFile:
    filename: str
    status: str
    additions: int
    deletions: int
    patch: str


@dataclass
class EvidenceItem:
    repo: str
    stars: int
    pr_number: int
    pr_title: str
    pr_url: str
    merged_at: str
    changed_files: int
    additions: int
    deletions: int
    reactions: int
    summary: str
    linked_issues: list[dict[str, Any]] = field(default_factory=list)
    verdicts: list[Verdict] = field(default_factory=list)
    diff_files: list[DiffFile] = field(default_factory=list)
    skipped_noise_files: int = 0
    search_rank: int = 0
    score: float = 0.0
    source_kind: str = "merged_pr"  # "merged_pr" | "issue_closed_by_pr" | "both"


class GhError(RuntimeError):
    """Raised when gh CLI execution fails."""


TRANSIENT_GH_ERRORS = (
    "http 502",
    "http 503",
    "http 504",
    "tls handshake timeout",
    "i/o timeout",
    "context deadline exceeded",
    "connection reset",
    "unexpected eof",
    "stream error",
)

GRAPHQL_RETRYABLE_SEARCH_ERRORS = (
    "timed out",
    "timeout",
    "http 502",
    "http 504",
    "something went wrong while executing your query",
)


def run_gh(
    args: list[str],
    timeout: int = 30,
    retries: int = 2,
    retry_timeout: bool = True,
) -> Any:
    """Invoke `gh` CLI and parse JSON response, retrying transient transport errors and at most one timeout."""
    last_err = ""
    retried_timeout = False
    for attempt in range(retries + 1):
        try:
            proc = subprocess.run(
                ["gh", *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
        except FileNotFoundError as exc:
            raise GhError("`gh` CLI not found in PATH. Install from https://cli.github.com/") from exc
        except subprocess.TimeoutExpired as exc:
            msg = f"`gh {' '.join(args[:3])}` timed out after {timeout}s"
            # Cap timeout retries at 1 so a dead connection cannot burn 3x timeout.
            if retry_timeout and not retried_timeout and attempt < retries:
                retried_timeout = True
                last_err = msg
                time.sleep(0.5)
                continue
            raise GhError(msg) from exc

        if proc.returncode == 0:
            raw = proc.stdout.strip()
            if not raw:
                return {}
            try:
                return json.loads(raw)
            except json.JSONDecodeError as exc:
                raise GhError(f"Failed to parse JSON from `gh`: {raw[:200]}") from exc

        err = (proc.stderr or proc.stdout or "").strip()
        last_err = err
        err_low = err.lower()
        if any(
            pat in err_low
            for pat in (
                "auth login",
                "not logged into",
                "bad credentials",
                "http 401",
                "requires authentication",
                "authentication failed",
            )
        ):
            raise GhError("GitHub CLI is not authenticated. Run `gh auth login` first.")
        if "rate limit" in err_low:
            raise GhError(f"GitHub API rate limit hit: {err}")
        if any(pat in err_low for pat in TRANSIENT_GH_ERRORS) and attempt < retries:
            time.sleep(0.8 * (attempt + 1))
            continue
        raise GhError(f"`gh` failed (exit {proc.returncode}): {err}")

    raise GhError(f"`gh` failed after retries: {last_err}")


def parse_since(since: str | None) -> str | None:
    """Convert YYYY-MM-DD or relative shorthand (e.g. 6m, 18m, 2y, 90d) to YYYY-MM-DD."""
    if not since:
        return None
    s = since.strip().lower()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return s
    m = re.fullmatch(r"(\d+)([dmy])", s)
    if not m:
        raise ValueError(f"Invalid --since value '{since}'. Use YYYY-MM-DD or e.g. 90d, 18m, 2y.")
    n = int(m.group(1))
    if n <= 0:
        raise ValueError(f"Invalid --since value '{since}'. Duration must be > 0.")
    unit = m.group(2)
    days = n if unit == "d" else (n * 30 if unit == "m" else n * 365)
    target = dt.date.today() - dt.timedelta(days=days)
    return target.isoformat()


_REPO_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_OWNER_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


def normalize_repo_slug(raw: str) -> str:
    """Accept `owner/repo` or a GitHub repo URL and return validated `owner/repo`."""
    s = raw.strip()
    s = re.sub(r"^https?://github\.com/", "", s, flags=re.IGNORECASE)
    s = s.strip("/")
    if s.lower().endswith(".git"):
        s = s[:-4]
    if not _REPO_SLUG_RE.fullmatch(s):
        raise ValueError(f"Invalid --repo value '{raw}'. Expected 'owner/repo' or GitHub repo URL.")
    return s


def normalize_owner_filter(raw: str | None, flag_name: str) -> str | None:
    """Validate and normalize --org or --user (strips optional leading `@`)."""
    if raw is None:
        return None
    val = raw.strip().lstrip("@").strip()
    if not val or not _OWNER_NAME_RE.fullmatch(val):
        raise ValueError(f"Invalid {flag_name} value '{raw}'. Expected a GitHub username or organization name.")
    return val


def is_bot(login: str | None, typename: str | None = None) -> bool:
    if typename == "Bot":
        return True
    if not login:
        return True
    low = login.lower()
    if low.endswith(("[bot]", "-bot")):
        return True
    return any(low == pat or low.startswith(pat + "-") for pat in BOT_LOGIN_PATTERNS)


BOT_COMMAND_PREFIXES = (
    "@codex",
    "@claude",
    "@copilot",
    "@coderabbit",
    "@cursor",
    "@greptile",
    "/review",
    "/approve",
    "/lgtm",
    "/merge",
    "/test",
    "/retest",
    "/run",
    "/ok-to-test",
)


BOT_MENTION_CMD_RE = re.compile(
    r"^@[\w-]+\s+(?:re-?review|review|approve|lgtm|merge|test|retest|run|check)\b",
    re.IGNORECASE,
)


def is_bot_command(text: str) -> bool:
    low = text.strip().lower()
    if low.startswith(BOT_COMMAND_PREFIXES):
        return True
    return len(low) < 80 and "\n" not in low and bool(BOT_MENTION_CMD_RE.match(low))


def _join_query(raw_query: str | list[str] | None) -> str:
    if not raw_query:
        return ""
    if isinstance(raw_query, str):
        return raw_query.strip()
    return " ".join(part.strip() for part in raw_query if part and part.strip()).strip()


def clean_text(text: str | None, max_chars: int = 280) -> str:
    """Strip noisy boilerplate, collapse whitespace, and truncate cleanly."""
    if not text:
        return ""
    lines: list[str] = []
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith((">", "<!--", "- [", "![", "[![", "|", "---", "🟡", "🟢", "🔴")):
            continue
        low = s.lower()
        if low.startswith((
            "signed-off-by:",
            "co-authored-by:",
            "live preview:",
            "what does this pr do?",
            "before submitting a pull request",
            "pr template",
            "pull request template",
        )):
            continue
        lines.append(s)
    joined = re.sub(r"\s+", " ", " ".join(lines)).strip()
    if len(joined) <= max_chars:
        return joined
    return joined[: max_chars - 1].rstrip() + "…"


def extract_verdicts(
    comments: list[dict[str, Any]] | None,
    reviews: list[dict[str, Any]] | None,
    max_items: int = 3,
) -> list[Verdict]:
    """Keep only substantive maintainer comments and reviews."""
    found: list[Verdict] = []
    seen_texts: set[str] = set()

    for rev in reversed(reviews or []):
        if not rev:
            continue
        assoc = rev.get("authorAssociation") or ""
        author_obj = rev.get("author") or {}
        login = author_obj.get("login")
        if assoc not in TRUSTED_ASSOCIATIONS or is_bot(login, author_obj.get("__typename")):
            continue
        body = clean_text(rev.get("bodyText"), max_chars=260)
        if len(body) < 20 or is_bot_command(body):
            continue
        key = body[:80].lower()
        if key in seen_texts:
            continue
        seen_texts.add(key)
        state = rev.get("state") or "REVIEW"
        found.append(
            Verdict(
                author=login or "maintainer",
                role=assoc,
                source=f"review:{state.lower()}",
                text=body,
                date=(rev.get("submittedAt") or "")[:10],
            )
        )

    for cmt in reversed(comments or []):
        if not cmt:
            continue
        assoc = cmt.get("authorAssociation") or ""
        author_obj = cmt.get("author") or {}
        login = author_obj.get("login")
        if assoc not in TRUSTED_ASSOCIATIONS or is_bot(login, author_obj.get("__typename")):
            continue
        body = clean_text(cmt.get("bodyText"), max_chars=260)
        if len(body) < 20 or is_bot_command(body):
            continue
        key = body[:80].lower()
        if key in seen_texts:
            continue
        seen_texts.add(key)
        found.append(
            Verdict(
                author=login or "maintainer",
                role=assoc,
                source="comment",
                text=body,
                date=(cmt.get("createdAt") or "")[:10],
            )
        )

    return found[:max_items]


def is_noise_file(filename: str) -> bool:
    low = filename.lower()
    base = low.rsplit("/", 1)[-1]
    if base in NOISE_FILENAMES:
        return True
    if any(low.endswith(ext) for ext in NOISE_EXTENSIONS):
        return True
    wrapped = "/" + low
    return any(part in wrapped for part in NOISE_DIR_PARTS)


_CAMEL_TEST_FILE_RE = re.compile(r"^Test[A-Z0-9_]|Tests?\.(?:java|kt|cs|swift|php|scala|cpp|cc|go)$")


def file_priority(filename: str) -> tuple[int, str]:
    """Prefer core source files over tests, docs, and DB migrations when picking diff hunks."""
    low = filename.lower()
    wrapped = "/" + low
    base_raw = filename.rsplit("/", 1)[-1]
    if any(tok in wrapped for tok in ("/migrations/", "/alembic/", "/db/migrate/", "/prisma/migrations/")):
        return (4, low)
    if _CAMEL_TEST_FILE_RE.search(base_raw) or any(
        tok in wrapped
        for tok in (
            "/test/",
            "/tests/",
            "/testing/",
            "/test_",
            "_test.",
            ".spec.",
            ".test.",
            ".clienttest.",
            ".e2e.",
            "/__tests__/",
            "/fixtures/",
            "/testdata/",
            "/conftest.py",
        )
    ):
        return (2, low)
    if low.endswith((".md", ".mdx", ".rst", ".txt")) or "/docs/" in wrapped:
        return (3, low)
    return (1, low)


def _is_import_or_header_line(line: str) -> bool:
    """Detect leading import/use/include/comment/blank lines inside unified diff hunks."""
    if not line:
        return True
    if line.startswith("@@"):
        return False
    body = line[1:].strip() if line[0] in "+- " else line.strip()
    if not body:
        return True
    if body.startswith((
        "import ",
        "from ",
        "use ",
        "#include",
        "package ",
        "using ",
        "require(",
        "export type ",
        "//",
        "/*",
        "*",
        "#",
        '"""',
        "'''",
    )):
        return True
    # Multi-line import continuations like `    Foo,` or `} from "...";`
    return body in ("(", ")", "{", "}", "};") or body.startswith("} from ")


def _cap_line(line: str, max_line_chars: int = 160) -> str:
    if len(line) <= max_line_chars:
        return line
    return line[: max_line_chars - 1] + "…"


def _is_change_line(line: str) -> bool:
    return bool(line) and line[0] in "+-" and not line.startswith(("+++", "---"))


def _parse_patch_hunks(lines: list[str]) -> list[tuple[int | None, int, int]]:
    """Split unified diff lines into (hunk_header_idx, body_start, body_end) tuples."""
    hunk_starts = [i for i, ln in enumerate(lines) if ln.startswith("@@")]
    if not hunk_starts:
        return [(None, 0, len(lines))]
    hunks: list[tuple[int | None, int, int]] = []
    for pos, h_idx in enumerate(hunk_starts):
        end = hunk_starts[pos + 1] if pos + 1 < len(hunk_starts) else len(lines)
        hunks.append((h_idx, h_idx + 1, end))
    return hunks


def truncate_patch(patch: str, max_lines: int, query_terms: list[str] | None = None) -> str:
    """Keep a change-centered window of a unified diff while strictly honoring max_lines."""
    if not patch or max_lines <= 0:
        return ""
    lines = [_cap_line(ln) for ln in patch.splitlines()]
    if len(lines) <= max_lines:
        return "\n".join(lines)

    if max_lines == 1:
        for ln in lines:
            if _is_change_line(ln):
                return ln
        return lines[0]

    # Collect contiguous +/- change clusters within each hunk
    clusters: list[tuple[int | None, int, int, int, int]] = []
    for h_idx, b_start, b_end in _parse_patch_hunks(lines):
        i = b_start
        while i < b_end:
            if _is_change_line(lines[i]):
                c_start = i
                while i < b_end and _is_change_line(lines[i]):
                    i += 1
                clusters.append((h_idx, b_start, b_end, c_start, i))
            else:
                i += 1

    if not clusters:
        kept = lines[: max_lines - 1]
        kept.append(f"... (+{len(lines) - len(kept)} lines truncated)")
        return "\n".join(kept)

    terms = [t.lower() for t in (query_terms or []) if t]

    def _cluster_rank(entry: tuple[int | None, int, int, int, int], order: int) -> tuple[int, int, int]:
        _h, b_start, b_end, c_start, c_end = entry
        term_hits = 0
        if terms:
            ctx_blob = "\n".join(lines[max(b_start, c_start - 2) : min(b_end, c_end + 2)]).lower()
            term_hits = sum(1 for t in terms if t in ctx_blob)
        non_header = 1 if any(not _is_import_or_header_line(lines[k]) for k in range(c_start, c_end)) else 0
        return (-term_hits, -non_header, order)

    best_idx = min(range(len(clusters)), key=lambda idx: _cluster_rank(clusters[idx], idx))
    h_idx, b_start, b_end, c_start, c_end = clusters[best_idx]

    header = lines[h_idx] if (h_idx is not None and max_lines >= 3) else ""
    body_budget = max_lines - (1 if header else 0)

    # First pick the core slice inside [c_start, c_end)
    # Reserve up to 2 lines for top/bottom ellipsis when budget permits so markers stay within max_lines
    reserve = 2 if body_budget >= 4 else (1 if body_budget >= 2 else 0)
    core_cap = max(1, body_budget - reserve)
    cluster_len = c_end - c_start
    if cluster_len <= core_cap:
        win_start, win_end = c_start, c_end
    else:
        # Prefer showing the -/+ transition boundary when a cluster has both deletions and additions
        transition = None
        for k in range(c_start + 1, c_end):
            if lines[k - 1][0] != lines[k][0]:
                transition = k
                break
        if transition is not None:
            if transition - c_start >= core_cap:
                before = max(1, core_cap // 2)
                win_start = max(c_start, transition - before)
                win_end = min(c_end, win_start + core_cap)
                win_start = max(c_start, win_end - core_cap)
            else:
                win_start = c_start
                win_end = c_start + core_cap
        else:
            # For large single-sign clusters (e.g. newly added files), skip leading
            # import/docstring/comment boilerplate and anchor on query-matching code if present.
            first_code = c_start
            in_triple: str | None = None
            in_import_parens = False
            for k in range(c_start, c_end):
                ln = lines[k]
                body = ln[1:].strip() if ln and ln[0] in "+- " else ln.strip()
                if in_triple is not None:
                    if in_triple in body:
                        in_triple = None
                    continue
                if in_import_parens:
                    if ")" in body:
                        in_import_parens = False
                    continue
                if body.startswith(('"""', "'''")):
                    quote = body[:3]
                    if body.count(quote) == 1:
                        in_triple = quote
                    continue
                if body.startswith(("import ", "from ")) and "(" in body and ")" not in body:
                    in_import_parens = True
                    continue
                if not _is_import_or_header_line(ln):
                    first_code = k
                    break

            anchor = first_code
            if terms:
                best_hits = 0
                for k in range(first_code, c_end):
                    if _is_import_or_header_line(lines[k]):
                        continue
                    low_ln = lines[k].lower()
                    hits = sum(1 for t in terms if t in low_ln)
                    if hits > best_hits:
                        best_hits = hits
                        # Under tight budgets (<4 body lines), start directly on the matching line
                        # so tail trimming for ellipsis markers cannot drop the matched line.
                        anchor = max(first_code, k - 1) if body_budget >= 4 else k
            win_start = anchor
            win_end = min(c_end, win_start + core_cap)
            win_start = max(c_start, win_end - core_cap)

    def _marker_count(ws: int, we: int) -> tuple[bool, bool]:
        need_top = (h_idx is not None and h_idx > 0) or (ws > b_start)
        need_bot = we < len(lines)
        return need_top, need_bot

    # Expand surrounding context symmetrically within the hunk while strictly respecting max_lines
    while True:
        need_top, need_bot = _marker_count(win_start, win_end)
        used = (1 if header else 0) + (1 if need_top else 0) + (win_end - win_start) + (1 if need_bot else 0)
        if used >= max_lines:
            break
        expanded = False
        if win_start > b_start:
            cand_top, cand_bot = _marker_count(win_start - 1, win_end)
            cand_used = (1 if header else 0) + (1 if cand_top else 0) + (win_end - (win_start - 1)) + (1 if cand_bot else 0)
            if cand_used <= max_lines:
                win_start -= 1
                expanded = True
        if win_end < b_end:
            cand_top, cand_bot = _marker_count(win_start, win_end + 1)
            cand_used = (1 if header else 0) + (1 if cand_top else 0) + ((win_end + 1) - win_start) + (1 if cand_bot else 0)
            if cand_used <= max_lines:
                win_end += 1
                expanded = True
        if not expanded:
            break

    need_top, need_bot = _marker_count(win_start, win_end)
    # Assemble markers without ever exceeding max_lines or dropping all change lines
    out: list[str] = []
    if header:
        out.append(header)
    avail_for_body_and_markers = max_lines - len(out)
    body_lines = lines[win_start:win_end]

    # Decide which markers fit alongside body_lines
    markers = (1 if need_top else 0) + (1 if need_bot else 0)
    while len(body_lines) + markers > avail_for_body_and_markers and len(body_lines) > 1:
        body_lines.pop()
        win_end -= 1
        need_top, need_bot = _marker_count(win_start, win_end)
        markers = (1 if need_top else 0) + (1 if need_bot else 0)

    if len(body_lines) + markers > avail_for_body_and_markers:
        # Tight budget (e.g. max_lines=2): keep only 1 marker (prefer bottom) or 0
        if need_top and need_bot and len(body_lines) + 1 <= avail_for_body_and_markers:
            need_top = False
        else:
            need_top = False
            need_bot = False

    if need_top:
        skipped_top = win_start - (1 if h_idx == 0 else 0)
        out.append(f"... (skipped {skipped_top} lines)")
    out.extend(body_lines)
    if need_bot:
        rem = len(lines) - win_end
        out.append(f"... (+{rem} lines truncated)")
    return "\n".join(out[:max_lines])


DIFF_QUERY_STOPWORDS = {
    "the",
    "and",
    "for",
    "with",
    "from",
    "that",
    "this",
    "not",
    "are",
    "was",
    "were",
    "have",
    "has",
    "had",
    "but",
    "into",
    "onto",
    "when",
    "where",
    "what",
    "which",
    "how",
    "why",
    "can",
    "could",
    "should",
    "would",
    "will",
    "fix",
    "fixed",
    "fixes",
    "add",
    "added",
    "use",
    "used",
    "using",
    "support",
    "never",
    "always",
    "gets",
    "get",
    "set",
    "make",
    "update",
    "change",
    "issue",
    "bug",
    "error",
}

LOW_SIGNAL_DOCS_RE = re.compile(r"^(?:docs?|documentation)(?:\([^)]*\))?!?:\s*", re.IGNORECASE)
LOW_SIGNAL_CHORE_RE = re.compile(
    r"^(?:chore|ci|build|style|i18n|l10n|revert|release)(?:\([^)]*\))?!?:\s*|^bump\s+|^release\s+v?\d",
    re.IGNORECASE,
)
RECENT_PR_NOISE_RE = re.compile(
    r"^(?:(?:chore|ci|build|release)(?:\([^)]*\))?!?:\s*|release\s+v?\d|bump\s+|merge\s+(?:branch|pull\s+request))|\bcodeowners\b",
    re.IGNORECASE,
)


def extract_query_terms(
    effective_query: str,
    linked_issues: list[dict[str, Any]] | None = None,
    max_terms: int = 12,
) -> list[str]:
    """Extract normalized search/issue terms for prioritizing relevant diff files."""
    sources = [effective_query]
    if linked_issues:
        for iss in linked_issues[:2]:
            title = iss.get("title") or ""
            if title:
                sources.append(title)
    terms: list[str] = []
    seen: set[str] = set()
    for text in sources:
        for raw in re.findall(r"[a-zA-Z0-9][a-zA-Z0-9_-]{2,}", text.lower()):
            parts = [raw]
            if "-" in raw or "_" in raw:
                parts.extend(p for p in re.split(r"[-_]+", raw) if len(p) >= 3)
            for tok in parts:
                if len(tok) < 3 or tok in DIFF_QUERY_STOPWORDS or tok in seen:
                    continue
                seen.add(tok)
                terms.append(tok)
                if len(terms) >= max_terms:
                    return terms
    return terms


def _file_query_relevance(filename: str, patch: str, query_terms: list[str] | None) -> int:
    if not query_terms:
        return 0
    fname_low = filename.lower()
    patch_low = patch.lower() if patch else ""
    hits = 0
    for term in query_terms:
        if term in fname_low:
            hits += 2
        elif patch_low and term in patch_low:
            hits += 1
    return hits


def fetch_pr_diff_files(
    repo: str,
    pr_number: int,
    max_diff_lines: int,
    max_files: int = 4,
    query_terms: list[str] | None = None,
    changed_files_hint: int = 0,
) -> tuple[list[DiffFile], int]:
    """Fetch changed files via REST API, filtering noise and bounding total diff lines."""
    per_page = 100 if (changed_files_hint > 30 and query_terms) else 30
    data = run_gh(["api", f"repos/{repo}/pulls/{pr_number}/files?per_page={per_page}"], timeout=20)
    if not isinstance(data, list):
        return [], 0

    useful: list[dict[str, Any]] = []
    skipped = 0
    for f in data:
        fname = f.get("filename") or ""
        if is_noise_file(fname):
            skipped += 1
            continue
        useful.append(f)

    scored: list[tuple[tuple[int, int, int], int, dict[str, Any]]] = []
    for f in useful:
        fname = f.get("filename") or ""
        prio = file_priority(fname)[0]
        rel = _file_query_relevance(fname, f.get("patch") or "", query_terms)
        effective_prio = 0 if (prio == 1 and rel > 0) else prio
        churn = int(f.get("additions") or 0) + int(f.get("deletions") or 0)
        scored.append(((effective_prio, -rel, -churn), rel, f))

    scored.sort(key=lambda entry: entry[0])
    top_entries = scored[: max(max_files, 8)]

    patchable_indices = [i for i, entry in enumerate(top_entries[:max_files]) if entry[2].get("patch")]
    lead_rel_tilt = (
        len(patchable_indices) >= 2
        and top_entries[patchable_indices[0]][1] > 0
        and top_entries[patchable_indices[0]][1] > top_entries[patchable_indices[1]][1]
    )

    result: list[DiffFile] = []
    remaining_lines = max_diff_lines
    for idx, (_key, _rel, f) in enumerate(top_entries):
        patch_raw = f.get("patch") or ""
        patch_out = ""
        if idx in patchable_indices and remaining_lines > 0 and patch_raw:
            rem_files = sum(1 for pi in patchable_indices if pi >= idx)
            if lead_rel_tilt and idx == patchable_indices[0]:
                per_file_cap = max(8, remaining_lines // 2)
            else:
                per_file_cap = max(6, remaining_lines // max(1, rem_files))
            patch_out = truncate_patch(patch_raw, min(remaining_lines, per_file_cap), query_terms=query_terms)
            remaining_lines -= len(patch_out.splitlines())
        result.append(
            DiffFile(
                filename=f.get("filename") or "",
                status=f.get("status") or "modified",
                additions=int(f.get("additions") or 0),
                deletions=int(f.get("deletions") or 0),
                patch=patch_out,
            )
        )
    return result, skipped


def _fetch_pr_enrichment(item: EvidenceItem) -> tuple[dict[str, Any], str | None]:
    if "/" not in item.repo:
        return {}, None
    owner, name = item.repo.split("/", 1)
    try:
        res = run_gh(
            [
                "api",
                "graphql",
                "-f",
                f"query={PR_ENRICH_GRAPHQL}",
                "-f",
                f"owner={owner}",
                "-f",
                f"name={name}",
                "-F",
                f"prNumber={item.pr_number}",
            ],
            timeout=15,
            retries=1,
        )
        if "errors" in res and not ((res.get("data") or {}).get("repository") or {}).get("pullRequest"):
            return {}, f"PR enrich failed for {item.repo}#{item.pr_number}: {res['errors']}"
        return ((res.get("data") or {}).get("repository") or {}).get("pullRequest") or {}, None
    except GhError as exc:
        return {}, f"PR enrich failed for {item.repo}#{item.pr_number}: {exc}"


def _fetch_issue_enrichment(item: EvidenceItem) -> tuple[dict[str, Any], str | None]:
    if not item.linked_issues:
        return {}, None
    primary = item.linked_issues[0]
    issue_repo = primary.get("repo") or item.repo
    if "/" not in issue_repo:
        return {}, None
    iss_owner, iss_name = issue_repo.split("/", 1)
    iss_num = primary["number"]
    try:
        res = run_gh(
            [
                "api",
                "graphql",
                "-f",
                f"query={ISSUE_COMMENTS_GRAPHQL}",
                "-f",
                f"owner={iss_owner}",
                "-f",
                f"name={iss_name}",
                "-F",
                f"issueNumber={iss_num}",
            ],
            timeout=15,
            retries=1,
        )
        if "errors" in res and not ((res.get("data") or {}).get("repository") or {}).get("issue"):
            return {}, f"Issue enrich failed for {issue_repo}#{iss_num}: {res['errors']}"
        return ((res.get("data") or {}).get("repository") or {}).get("issue") or {}, None
    except GhError as exc:
        return {}, f"Issue enrich failed for {issue_repo}#{iss_num}: {exc}"


def _fetch_diff_enrichment(
    item: EvidenceItem, max_diff_lines: int, query_terms: list[str] | None = None
) -> tuple[list[DiffFile], int, str | None]:
    try:
        diff_files, skipped = fetch_pr_diff_files(
            item.repo,
            item.pr_number,
            max_diff_lines,
            query_terms=query_terms,
            changed_files_hint=item.changed_files,
        )
        return diff_files, skipped, None
    except GhError as exc:
        return [], 0, f"Diff fetch failed for {item.repo}#{item.pr_number}: {exc}"


def enrich_items_bounded(
    items: list[EvidenceItem],
    fetch_diff: bool,
    max_diff_lines: int,
    max_workers: int = 8,
    effective_query: str = "",
) -> list[str]:
    """Enrich top items using a single bounded thread pool (no nested pools) and collect warnings."""
    warnings: list[str] = []
    pr_results: dict[int, dict[str, Any]] = {}
    iss_results: dict[int, dict[str, Any]] = {}
    diff_results: dict[int, tuple[list[DiffFile], int]] = {}

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs: dict[concurrent.futures.Future[Any], tuple[int, str]] = {}
        for idx, it in enumerate(items):
            futs[pool.submit(_fetch_pr_enrichment, it)] = (idx, "pr")
            if it.linked_issues:
                futs[pool.submit(_fetch_issue_enrichment, it)] = (idx, "issue")
            if fetch_diff:
                terms = extract_query_terms(effective_query, it.linked_issues) if effective_query else None
                futs[pool.submit(_fetch_diff_enrichment, it, max_diff_lines, terms)] = (idx, "diff")

        for fut, (idx, kind) in futs.items():
            if kind == "pr":
                data, warn = fut.result()
                pr_results[idx] = data
                if warn:
                    warnings.append(warn)
            elif kind == "issue":
                data, warn = fut.result()
                iss_results[idx] = data
                if warn:
                    warnings.append(warn)
            else:
                diff_files, skipped, warn = fut.result()
                diff_results[idx] = (diff_files, skipped)
                if warn:
                    warnings.append(warn)

    for idx, it in enumerate(items):
        pr_data = pr_results.get(idx) or {}
        iss_data = iss_results.get(idx) or {}
        it.summary = clean_text(pr_data.get("bodyText") or iss_data.get("bodyText"), max_chars=260)
        verdicts = extract_verdicts(
            (pr_data.get("comments") or {}).get("nodes"),
            (pr_data.get("reviews") or {}).get("nodes"),
            max_items=3,
        )
        if iss_data and len(verdicts) < 3:
            iss_verdicts = extract_verdicts((iss_data.get("comments") or {}).get("nodes"), None, max_items=3)
            seen = {v.text[:80].lower() for v in verdicts}
            for v in iss_verdicts:
                if v.text[:80].lower() not in seen and len(verdicts) < 3:
                    verdicts.append(v)
                    seen.add(v.text[:80].lower())
        it.verdicts = verdicts
        if idx in diff_results:
            it.diff_files, it.skipped_noise_files = diff_results[idx]

    return warnings


def _is_low_signal_pr_penalty(item: EvidenceItem) -> float:
    """Demote docs/comment-only/chore/dependency-bump PRs below real engineering changes."""
    title = (item.pr_title or "").strip()
    penalty = 0.0
    if LOW_SIGNAL_DOCS_RE.match(title):
        penalty -= 4.5
    elif LOW_SIGNAL_CHORE_RE.match(title):
        penalty -= 3.5

    # Demote tiny 1-file comment/typo tweaks when not framed as a fix/feat
    churn = item.additions + item.deletions
    low_title = title.lower()
    if item.changed_files == 1 and churn <= 8 and any(k in low_title for k in ("comment", "typo", "docstring", "readme")):
        penalty -= 2.0

    # Post-enrichment check: if all fetched diff files are docs/migrations, demote further
    if item.diff_files and all(file_priority(df.filename)[0] >= 3 for df in item.diff_files):
        penalty -= 2.0

    return penalty


def compute_score(item: EvidenceItem) -> float:
    relevance_score = max(0.0, (25 - item.search_rank) * 0.25)
    stars_score = math.log10(max(item.stars, 0) + 10) * 2.0
    react_score = min(item.reactions, 50) * 0.12
    verdict_score = 2.0 if item.verdicts else 0.0
    chain_score = 1.5 if item.linked_issues else 0.0
    mega_penalty = -2.0 if item.changed_files > 100 else 0.0
    signal_penalty = _is_low_signal_pr_penalty(item)

    recency_score = 0.0
    if item.merged_at:
        try:
            merged_date = dt.date.fromisoformat(item.merged_at[:10])
            age_days = (dt.date.today() - merged_date).days
            if age_days <= 365:
                recency_score = 2.0
            elif age_days <= 730:
                recency_score = 1.0
        except ValueError:
            pass

    return round(
        relevance_score
        + stars_score
        + react_score
        + verdict_score
        + chain_score
        + recency_score
        + mega_penalty
        + signal_penalty,
        2,
    )


_IN_QUALIFIER_RE = re.compile(r"(?:^|\s)in:(?:title|body|comments)(?:,(?:title|body|comments))*\b", re.IGNORECASE)


def build_search_query(
    query: str,
    kind: str,
    repo: str | None,
    org: str | None,
    since_date: str | None,
    sort_mode: str,
    match_in: str,
) -> str:
    parts: list[str] = []
    if kind == "pr":
        parts.extend(["is:pr", "is:merged"])
        if since_date:
            parts.append(f"merged:>={since_date}")
    else:
        parts.extend(["is:issue", "state:closed", "linked:pr"])
        if since_date:
            parts.append(f"closed:>={since_date}")

    if repo:
        parts.append(f"repo:{repo}")
    elif org:
        parts.append(f"org:{org}")

    q_clean = query.strip()
    if match_in == "title" and not _IN_QUALIFIER_RE.search(q_clean):
        parts.append("in:title")
    elif match_in == "title-body" and not _IN_QUALIFIER_RE.search(q_clean):
        parts.append("in:title,body")

    sort_map = {
        "interactions": "sort:interactions-desc",
        "reactions": "sort:reactions-+1-desc",
        "updated": "sort:updated-desc",
        "relevance": "",
    }
    sort_q = sort_map.get(sort_mode, "")
    if sort_q:
        parts.append(sort_q)

    parts.append(q_clean)
    return " ".join(parts)


def _build_graphql_search_cmd(
    graphql: str, search_query: str, limit: int, after: str | None = None
) -> list[str]:
    cmd = [
        "api",
        "graphql",
        "-f",
        f"query={graphql}",
        "-f",
        f"q={search_query}",
        "-F",
        f"limit={limit}",
    ]
    if after:
        cmd.extend(["-f", f"after={after}"])
    return cmd


def _is_retryable_graphql_search_error(err: GhError) -> bool:
    low = str(err).lower()
    if "rate limit" in low or "not authenticated" in low:
        return False
    return any(pat in low for pat in GRAPHQL_RETRYABLE_SEARCH_ERRORS)


def query_graphql(
    graphql: str, search_query: str, limit: int, after: str | None = None
) -> dict[str, Any]:
    def _execute(req_limit: int, retries: int) -> dict[str, Any]:
        cmd = _build_graphql_search_cmd(graphql, search_query, req_limit, after=after)
        res = run_gh(cmd, timeout=20, retries=retries, retry_timeout=False)
        if "errors" in res and not (res.get("data") or {}).get("search"):
            raise GhError(f"GraphQL error: {res['errors']}")
        return (res.get("data") or {}).get("search") or {}

    try:
        return _execute(limit, retries=1)
    except GhError as exc:
        if not _is_retryable_graphql_search_error(exc):
            raise
        # Step down page size on timeout/502/504/GraphQL overload to shed server hydration cost on retry.
        reduced_limit = min(limit, max(10, limit // 2))
        time.sleep(0.5)
        return _execute(reduced_limit, retries=0)


def estimate_tokens(text: str) -> int:
    """Rough token estimate (~3.5 chars per token across mixed EN/CN/code)."""
    return max(1, int(len(text) / 3.5))


def format_markdown(meta: dict[str, Any], items: list[EvidenceItem]) -> str:
    lines: list[str] = []
    scope = meta["repo"] or (f"org:{meta['org']}" if meta["org"] else f"global (★>={meta['min_stars']})")
    since_tag = f" | since {meta['since']}" if meta["since"] else ""
    lines.append(
        f"# GitHub Evidence: `{meta['query']}` ({scope}{since_tag})"
    )
    stats = meta["stats"]
    total_note = f" / {stats['total_matches']} total" if stats.get("total_matches") is not None else ""
    lines.append(
        f"- **Stats**: {len(items)} verified results returned in {meta['elapsed_ms']}ms "
        f"(candidates: {stats['candidates']}{total_note}, filtered: {stats['filtered_low_stars']} low-star, "
        f"{stats['filtered_unmerged_or_not_planned']} unmerged/not-planned/duplicate, "
        f"{stats['filtered_empty_pr']} empty-diff)"
    )
    if meta.get("warnings"):
        lines.append(f"- **Warnings**: {'; '.join(meta['warnings'])}")

    if not items:
        lines.append("")
        lines.append(
            "> No verified merged-PR evidence matched. Try broader English keywords, "
            "lower `--min-stars`, or relax `--since`."
        )
        return "\n".join(lines)

    for idx, it in enumerate(items, start=1):
        lines.append("")
        repo_url = f"https://github.com/{it.repo}"
        lines.append(
            f"## {idx}. [{it.repo}]({repo_url}) (★{it.stars}) — [#{it.pr_number}]({it.pr_url}) {it.pr_title}"
        )
        lines.append(
            f"- **Merged**: `{it.merged_at[:10]}` | "
            f"**Diff**: `{it.changed_files} files (+{it.additions}/-{it.deletions})` | "
            f"**Reactions**: `{it.reactions}`"
        )
        if it.linked_issues:
            iss_str = "; ".join(f"[#{i['number']}]({i['url']}) {i['title']}" for i in it.linked_issues[:2])
            lines.append(f"- **Linked Issue**: {iss_str}")
        if it.summary:
            lines.append(f"- **PR Summary**: {it.summary}")

        if it.verdicts:
            lines.append("- **Maintainer Verdict**:")
            for v in it.verdicts:
                lines.append(f"  - `@{v.author}` ({v.role}, {v.source}, {v.date}): {v.text}")

        if it.diff_files:
            file_list = ", ".join(
                f"`{f.filename}` (+{f.additions}/-{f.deletions})" for f in it.diff_files[:6]
            )
            noise_note = f" *(skipped {it.skipped_noise_files} lock/generated files)*" if it.skipped_noise_files else ""
            lines.append(f"- **Key Files**: {file_list}{noise_note}")
            for f in it.diff_files:
                if f.patch:
                    lines.append(f"```diff\n# {f.filename} ({f.status})\n{f.patch}\n```")

    return "\n".join(lines)


def serialize_item(it: EvidenceItem) -> dict[str, Any]:
    return {
        "repo": it.repo,
        "stars": it.stars,
        "source_kind": it.source_kind,
        "pr": {
            "number": it.pr_number,
            "title": it.pr_title,
            "url": it.pr_url,
            "merged_at": it.merged_at,
            "changed_files": it.changed_files,
            "additions": it.additions,
            "deletions": it.deletions,
        },
        "reactions": it.reactions,
        "score": it.score,
        "summary": it.summary,
        "linked_issues": it.linked_issues,
        "maintainer_verdicts": [
            {
                "author": v.author,
                "role": v.role,
                "source": v.source,
                "date": v.date,
                "text": v.text,
            }
            for v in it.verdicts
        ],
        "diff_files": [
            {
                "filename": f.filename,
                "status": f.status,
                "additions": f.additions,
                "deletions": f.deletions,
                "patch": f.patch,
            }
            for f in it.diff_files
        ],
        "skipped_noise_files": it.skipped_noise_files,
    }


_QUOTED_SEGMENT_RE = re.compile(r'"[^"]*"')
_UPPER_OR_RE = re.compile(r"\bOR\b")


def detect_query_syntax_warnings(effective_query: str) -> list[str]:
    """Warn when a query uses GitHub Search boolean syntax prone to silent misparsing."""
    unquoted = _QUOTED_SEGMENT_RE.sub(" ", effective_query or "")
    or_count = len(_UPPER_OR_RE.findall(unquoted))
    if or_count == 0:
        return []
    warnings: list[str] = []
    if "(" in unquoted or ")" in unquoted:
        warnings.append(
            "GitHub Search does not reliably group parenthesized OR expressions like '(a OR b) (c OR d)' "
            "and may degrade into broad OR matches; split into concise ungrouped keyword calls"
        )
    elif or_count > 3:
        warnings.append(
            f"Query contains {or_count} OR operators (GitHub Search degrades near its 5-operator ceiling); "
            "prefer 2-4 concise keywords across separate calls"
        )
    return warnings


def search_evidence(args: argparse.Namespace) -> tuple[dict[str, Any], list[EvidenceItem]]:
    t0 = time.perf_counter()
    if not (1 <= args.top <= 50):
        raise ValueError("--top must be between 1 and 50.")
    if args.candidates is not None and not (1 <= args.candidates <= 50):
        raise ValueError("--candidates must be between 1 and 50.")
    if args.max_diff_lines < 0:
        raise ValueError("--max-diff-lines must be >= 0.")
    if args.min_stars is not None and args.min_stars < 0:
        raise ValueError("--min-stars must be >= 0.")

    repo_filter = normalize_repo_slug(args.repo) if args.repo is not None else None
    org_filter = normalize_owner_filter(args.org, "--org")
    if repo_filter and org_filter:
        raise ValueError("Cannot combine --repo and --org; pass only one.")

    since_date = parse_since(args.since)
    min_stars = args.min_stars if args.min_stars is not None else (0 if (repo_filter or org_filter) else 100)
    sort_mode = args.sort
    if sort_mode == "auto":
        sort_mode = "relevance"

    query_parts: list[str] = []
    for ph in args.phrase or []:
        ph_clean = ph.strip().strip('"')
        if ph_clean:
            query_parts.append(f'"{ph_clean}"')
    raw_query = _join_query(args.query)
    if raw_query:
        query_parts.append(raw_query)
    effective_query = " ".join(query_parts).strip()
    if not effective_query:
        raise ValueError("Provide a search query or at least one --phrase.")

    is_global = not (repo_filter or org_filter)
    default_pr_candidates = 50 if is_global else 20
    # Global `issue` lane with linked PR refs is the slowest GraphQL call; cap at 25 in dual-lane global mode
    default_issue_candidates = 25 if (is_global and args.kind == "all") else default_pr_candidates
    lane_limits: dict[str, int] = {}
    tasks: dict[str, str] = {}
    if args.kind in ("all", "pr"):
        tasks["pr"] = build_search_query(
            effective_query, "pr", repo_filter, org_filter, since_date, sort_mode, args.match_in
        )
        lane_limits["pr"] = max(10, min(args.candidates if args.candidates is not None else default_pr_candidates, 50))
    if args.kind in ("all", "issue"):
        tasks["issue"] = build_search_query(
            effective_query, "issue", repo_filter, org_filter, since_date, sort_mode, args.match_in
        )
        lane_limits["issue"] = max(
            10, min(args.candidates if args.candidates is not None else default_issue_candidates, 50)
        )

    stats = {
        "candidates": 0,
        "total_matches": 0,
        "filtered_low_stars": 0,
        "filtered_unmerged_or_not_planned": 0,
        "filtered_empty_pr": 0,
    }
    by_pr_key: dict[tuple[str, int], EvidenceItem] = {}

    def _ingest_page(raw_page: dict[str, dict[str, Any]], rank_offsets: dict[str, int]) -> None:
        # 1. Process Merged PRs
        pr_offset = rank_offsets.get("pr", 0)
        for idx, node in enumerate((raw_page.get("pr") or {}).get("nodes") or []):
            if not node or not node.get("url"):
                continue
            stats["candidates"] += 1
            repo_obj = node.get("repository") or {}
            repo = repo_obj.get("nameWithOwner") or ""
            stars = int(repo_obj.get("stargazerCount") or 0)

            if not node.get("merged") or not node.get("mergedAt"):
                stats["filtered_unmerged_or_not_planned"] += 1
                continue
            if int(node.get("changedFiles") or 0) <= 0:
                stats["filtered_empty_pr"] += 1
                continue
            if stars < min_stars:
                stats["filtered_low_stars"] += 1
                continue

            pr_num = int(node["number"])
            key = (repo, pr_num)
            if key in by_pr_key:
                continue
            linked = [
                {
                    "number": i["number"],
                    "title": i["title"],
                    "url": i["url"],
                    "repo": ((i.get("repository") or {}).get("nameWithOwner") or repo),
                }
                for i in ((node.get("closingIssuesReferences") or {}).get("nodes") or [])
                if i and i.get("url")
            ]
            by_pr_key[key] = EvidenceItem(
                repo=repo,
                stars=stars,
                pr_number=pr_num,
                pr_title=node.get("title") or "",
                pr_url=node.get("url") or "",
                merged_at=node.get("mergedAt") or "",
                changed_files=int(node.get("changedFiles") or 0),
                additions=int(node.get("additions") or 0),
                deletions=int(node.get("deletions") or 0),
                reactions=int((node.get("reactions") or {}).get("totalCount") or 0),
                summary="",
                linked_issues=linked,
                verdicts=[],
                search_rank=pr_offset + idx,
                source_kind="merged_pr",
            )

        # 2. Process Closed Issues verified to be closed by a same-repo Merged PR
        issue_offset = rank_offsets.get("issue", 0)
        for idx, node in enumerate((raw_page.get("issue") or {}).get("nodes") or []):
            if not node or not node.get("url"):
                continue
            stats["candidates"] += 1
            repo_obj = node.get("repository") or {}
            repo = repo_obj.get("nameWithOwner") or ""
            stars = int(repo_obj.get("stargazerCount") or 0)

            if (node.get("stateReason") or "").upper() in {"NOT_PLANNED", "DUPLICATE"}:
                stats["filtered_unmerged_or_not_planned"] += 1
                continue

            closing_prs = [
                pr
                for pr in ((node.get("closedByPullRequestsReferences") or {}).get("nodes") or [])
                if pr
                and pr.get("merged") is True
                and pr.get("mergedAt")
                and ((pr.get("repository") or {}).get("nameWithOwner") or "") == repo
                and (not since_date or (pr.get("mergedAt") or "")[:10] >= since_date)
            ]
            if not closing_prs:
                stats["filtered_unmerged_or_not_planned"] += 1
                continue

            pr = closing_prs[0]
            if int(pr.get("changedFiles") or 0) <= 0:
                stats["filtered_empty_pr"] += 1
                continue
            if stars < min_stars:
                stats["filtered_low_stars"] += 1
                continue

            pr_num = int(pr["number"])
            key = (repo, pr_num)
            issue_ref = {
                "number": int(node["number"]),
                "title": node.get("title") or "",
                "url": node.get("url") or "",
                "repo": repo,
            }
            issue_reactions = int((node.get("reactions") or {}).get("totalCount") or 0)

            if key in by_pr_key:
                existing = by_pr_key[key]
                existing.source_kind = "both"
                existing.reactions = max(existing.reactions, issue_reactions)
                existing.search_rank = min(existing.search_rank, issue_offset + idx)
                if not any(i["number"] == issue_ref["number"] for i in existing.linked_issues):
                    existing.linked_issues.insert(0, issue_ref)
            else:
                by_pr_key[key] = EvidenceItem(
                    repo=repo,
                    stars=stars,
                    pr_number=pr_num,
                    pr_title=pr.get("title") or "",
                    pr_url=pr.get("url") or "",
                    merged_at=pr.get("mergedAt") or "",
                    changed_files=int(pr.get("changedFiles") or 0),
                    additions=int(pr.get("additions") or 0),
                    deletions=int(pr.get("deletions") or 0),
                    reactions=issue_reactions,
                    summary="",
                    linked_issues=[issue_ref],
                    verdicts=[],
                    search_rank=issue_offset + idx,
                    source_kind="issue_closed_by_pr",
                )

    def _is_fatal_lane_error(exc: GhError) -> bool:
        low = str(exc).lower()
        return any(
            pat in low
            for pat in ("not authenticated", "bad credentials", "http 401", "rate limit", "not found in path")
        )

    def _run_search_page(
        cursors: dict[str, str | None], *, allow_all_fail: bool = False
    ) -> tuple[dict[str, dict[str, Any]], list[str]]:
        out: dict[str, dict[str, Any]] = {}
        page_warnings: list[str] = []
        lane_errors: dict[str, GhError] = {}
        active = {k: q for k, q in tasks.items() if k in cursors}
        if not active:
            return out, page_warnings
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(active)) as pool:
            future_map = {
                kind: pool.submit(
                    query_graphql,
                    PR_SEARCH_GRAPHQL if kind == "pr" else ISSUE_SEARCH_GRAPHQL,
                    q,
                    lane_limits[kind],
                    cursors[kind],
                )
                for kind, q in active.items()
            }
            for kind, fut in future_map.items():
                try:
                    out[kind] = fut.result()
                except GhError as exc:
                    if _is_fatal_lane_error(exc):
                        raise
                    lane_errors[kind] = exc
        if lane_errors:
            if not out and not allow_all_fail:
                raise next(iter(lane_errors.values()))
            for kind, exc in lane_errors.items():
                page_warnings.append(
                    f"Partial search degradation: `{kind}` lane failed ({exc}); continuing with remaining results"
                )
        return out, page_warnings

    warnings: list[str] = detect_query_syntax_warnings(effective_query)

    # Page 1
    page1, p1_warns = _run_search_page({k: None for k in tasks})
    warnings.extend(p1_warns)
    stats["total_matches"] = sum(int((d or {}).get("issueCount") or 0) for d in page1.values())
    _ingest_page(page1, rank_offsets={"pr": 0, "issue": 0})

    # Auto-fetch at most 1 extra lightweight page on global star-filtered under-fill
    if is_global and min_stars > 0 and len(by_pr_key) < args.top:
        next_cursors: dict[str, str | None] = {}
        for kind, data in page1.items():
            pi = (data or {}).get("pageInfo") or {}
            if pi.get("hasNextPage") and pi.get("endCursor"):
                next_cursors[kind] = pi["endCursor"]
        if next_cursors:
            page2, p2_warns = _run_search_page(next_cursors, allow_all_fail=True)
            warnings.extend(p2_warns)
            _ingest_page(page2, rank_offsets=lane_limits)

    items = list(by_pr_key.values())
    for it in items:
        it.score = compute_score(it)
    use_heuristic_rank = args.sort in ("auto", "relevance")
    if use_heuristic_rank:
        items.sort(key=lambda it: (it.score, it.merged_at), reverse=True)
    else:
        items.sort(key=lambda it: it.search_rank)
    top_items = items[: args.top]

    # 3. Enrich top N using a single bounded pool (max 8 concurrent gh subprocesses)
    if top_items:
        warnings.extend(
            enrich_items_bounded(
                top_items,
                fetch_diff=not args.no_diff,
                max_diff_lines=args.max_diff_lines,
                max_workers=8,
                effective_query=effective_query,
            )
        )
        for it in top_items:
            it.score = compute_score(it)
        if use_heuristic_rank:
            top_items.sort(key=lambda it: (it.score, it.merged_at), reverse=True)

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    meta = {
        "mode": "prs",
        "query": effective_query,
        "repo": repo_filter,
        "org": org_filter,
        "kind": args.kind,
        "sort": sort_mode,
        "min_stars": min_stars,
        "since": since_date,
        "elapsed_ms": elapsed_ms,
        "stats": stats,
        "warnings": warnings,
        "search_queries": tasks,
    }
    return meta, top_items


REPO_SEARCH_GRAPHQL = """
query SearchRepos($q: String!, $limit: Int!, $after: String) {
  search(query: $q, type: REPOSITORY, first: $limit, after: $after) {
    repositoryCount
    pageInfo {
      hasNextPage
      endCursor
    }
    nodes {
      ... on Repository {
        nameWithOwner
        url
        description
        owner { __typename }
        stargazerCount
        forkCount
        isArchived
        isFork
        isEmpty
        createdAt
        pushedAt
        primaryLanguage { name }
        licenseInfo { spdxId }
        repositoryTopics(first: 6) {
          nodes {
            topic { name }
          }
        }
      }
    }
  }
}
"""

REPO_ENRICH_GRAPHQL = """
query EnrichRepo($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    owner { __typename }
    openIssues: issues(states: OPEN) { totalCount }
    openPRs: pullRequests(states: OPEN) { totalCount }
    defaultBranchRef {
      target {
        ... on Commit {
          history(first: 5) {
            nodes {
              committedDate
              messageHeadline
              author {
                name
                user { __typename login }
              }
            }
          }
        }
      }
    }
    rootTree: object(expression: "HEAD:") {
      ... on Tree {
        entries {
          name
          type
        }
      }
    }
    readmeUpper: object(expression: "HEAD:README.md") {
      ... on Blob {
        text
      }
    }
    readmeLower: object(expression: "HEAD:readme.md") {
      ... on Blob {
        text
      }
    }
    latestRelease {
      tagName
      name
      publishedAt
      description
    }
    pullRequests(states: MERGED, first: 20, orderBy: {field: UPDATED_AT, direction: DESC}) {
      nodes {
        number
        title
        url
        mergedAt
        author { __typename login }
      }
    }
  }
}
"""

REPO_ENRICH_NO_README_GRAPHQL = """
query EnrichRepoCompact($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    owner { __typename }
    openIssues: issues(states: OPEN) { totalCount }
    openPRs: pullRequests(states: OPEN) { totalCount }
    defaultBranchRef {
      target {
        ... on Commit {
          history(first: 5) {
            nodes {
              committedDate
              messageHeadline
              author {
                name
                user { __typename login }
              }
            }
          }
        }
      }
    }
    rootTree: object(expression: "HEAD:") {
      ... on Tree {
        entries {
          name
          type
        }
      }
    }
    latestRelease {
      tagName
      name
      publishedAt
      description
    }
    pullRequests(states: MERGED, first: 20, orderBy: {field: UPDATED_AT, direction: DESC}) {
      nodes {
        number
        title
        url
        mergedAt
        author { __typename login }
      }
    }
  }
}
"""

PRIORITY_ROOT_FILES = {
    "pyproject.toml",
    "package.json",
    "cargo.toml",
    "go.mod",
    "dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "tsconfig.json",
    "pnpm-workspace.yaml",
    "setup.py",
    "makefile",
    "justfile",
    "cmakelists.txt",
    "skill.md",
}

LIST_TOPICS = {
    "awesome",
    "awesome-list",
    "awesome-lists",
    "curated-list",
    "papers",
    "reading-list",
    "roadmap",
}

LIST_NAME_PATTERNS = (
    "awesome-",
    "-awesome",
    "curated-",
    "-papers",
    "papers-",
    "roadmap",
    "cheatsheet",
    "cheat-sheet",
    "interview",
    "-book",
    "book-",
    "ebook",
    "field-guide",
    "handbook",
    "tutorials",
)

LIST_DESC_PATTERNS = (
    "curated list",
    "curated collection",
    "awesome list",
    "a list of",
    "collection of papers",
    "reading list",
    "reading guide",
    "study guide",
    "field guide",
    "anthology",
    "free book",
    "e-book",
    "ebook",
    "list of awesome",
)


@dataclass
class RepoItem:
    repo: str
    url: str
    description: str
    stars: int
    forks: int
    language: str
    license_id: str
    created_at: str
    pushed_at: str
    owner_type: str = ""  # "User" | "Organization" | ""
    open_issues: int | None = None
    open_prs: int | None = None
    topics: list[str] = field(default_factory=list)
    root_entries: list[str] = field(default_factory=list)
    readme_excerpt: str = ""
    latest_release: dict[str, str] | None = None
    recent_prs: list[dict[str, str]] = field(default_factory=list)
    activity_flag: str = "active"  # "active" | "maintenance_only" | "stale_code"
    search_rank: int = 0
    score: float = 0.0


def is_list_or_book_repo(repo: str, description: str, topics: list[str] | None = None) -> bool:
    """Filter out awesome-lists, paper catalogs, roadmaps, and pure book repos."""
    name_low = repo.rsplit("/", 1)[-1].lower()
    if any(pat in name_low for pat in LIST_NAME_PATTERNS):
        return True
    if topics and any(t.lower() in LIST_TOPICS for t in topics):
        return True
    desc_low = (description or "").lower()
    return any(pat in desc_low for pat in LIST_DESC_PATTERNS)


_README_LANG_NAV_RE = re.compile(
    r"^(?:english|中文|简体中文|繁體中文|中文文档|日本語|한국어|français|español|deutsch|português|русский|türkçe)"
    r"(?:\s*[\|/·•]\s*(?:english|中文|简体中文|繁體中文|中文文档|日本語|한국어|français|español|deutsch|português|русский|türkçe|docs|documentation|changelog|blog|website|discord|github))+$",
    re.IGNORECASE,
)


def _is_readme_nav_line(s: str) -> bool:
    """Detect short badge/nav/language-switcher lines that crowd README extracts."""
    if _README_LANG_NAV_RE.match(s):
        return True
    if len(s) <= 45 and s.endswith(("·", "•", "|", "/")):
        return True
    for sep in ("·", "•"):
        if s.count(sep) >= 3:
            segs = [seg.strip() for seg in s.split(sep) if seg.strip()]
            if segs and (sum(len(seg) for seg in segs) / len(segs)) < 18:
                return True
    if s.count(" | ") >= 2:
        segs = [seg.strip() for seg in s.split(" | ") if seg.strip()]
        if segs and (sum(len(seg) for seg in segs) / len(segs)) < 16:
            return True
    return False


def clean_readme(text: str | None, max_chars: int = 650) -> str:
    """Extract substantive README prose, skipping badges, HTML tags, images, and nav clutter."""
    if not text:
        return ""
    # Strip HTML comments and HTML tags, then decode HTML entities (&nbsp;, &middot;, &amp;, ...)
    stripped = re.sub(r"<!--.*?-->", " ", text, flags=re.DOTALL)
    stripped = re.sub(r"<[^>]+>", " ", stripped)
    stripped = html.unescape(stripped).replace("\xa0", " ")
    out_lines: list[str] = []
    in_code_fence = False
    for raw_line in stripped.splitlines():
        s = raw_line.strip()
        if s.startswith("```"):
            in_code_fence = not in_code_fence
            continue
        if in_code_fence or not s:
            continue
        # Preserve non-badge blockquotes (many repos put their core pitch in `> ...`)
        if s.startswith(">"):
            s = s.lstrip("> ").strip()
            if not s:
                continue
        # Skip badge lines, image links, pure divider lines, and markdown table borders
        if s.startswith(("![", "[![", "---", "===", "|")):
            continue
        if re.fullmatch(r"[\-\*\=\_\s\|:·•/]+", s):
            continue
        # Collapse markdown links [label](url) -> label
        s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
        s = re.sub(r"\s+", " ", s).strip()
        if len(s) < 8 or _is_readme_nav_line(s):
            continue
        out_lines.append(s)
        if sum(len(x) for x in out_lines) >= max_chars + 120:
            break
    joined = " | ".join(out_lines)
    if len(joined) <= max_chars:
        return joined
    return joined[: max_chars - 1].rstrip() + "…"


MAINTENANCE_PR_EXTRA_RE = re.compile(
    r"^(?:deps|ci|build|chore|style|revert|release)(?:\([^)]*\))?!?:\s*|^revert\s+[\"']|^release\s+(?:v?\d|[a-z0-9._-]+\s+v?\d)|\b(?:typo|sponsor|badge|readme)\b",
    re.IGNORECASE,
)


_UTC = dt.timezone(dt.timedelta(0))


def _parse_iso_timestamp(ts: str | None) -> dt.datetime | None:
    if not ts:
        return None
    s = ts.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        parsed = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=_UTC)
    return parsed.astimezone(_UTC)


def _is_maintenance_only_pr(title: str) -> bool:
    return bool(
        RECENT_PR_NOISE_RE.search(title)
        or LOW_SIGNAL_DOCS_RE.match(title)
        or MAINTENANCE_PR_EXTRA_RE.search(title)
    )


def _assess_repo_activity(
    created_at: str,
    latest_release: dict[str, str] | None,
    substantive_recent_prs: int,
    total_non_bot_prs: int,
    today: dt.date | None = None,
    substantive_recent_commits: int = 0,
) -> str:
    """Flag older repos that coast on legacy stars with no substantive code PRs, releases, or direct commits in 180d."""
    now = today or dt.date.today()
    cutoff = (now - dt.timedelta(days=180)).isoformat()
    if created_at and created_at >= cutoff:
        return "active"
    if substantive_recent_prs > 0:
        return "active"
    if latest_release and (latest_release.get("date") or "") >= cutoff:
        return "active"
    if substantive_recent_commits > 0:
        return "active"
    return "maintenance_only" if total_non_bot_prs > 0 else "stale_code"


def _fetch_repo_enrichment(item: RepoItem, *, no_readme: bool = False) -> str | None:
    if "/" not in item.repo:
        return None
    owner, name = item.repo.split("/", 1)
    gql = REPO_ENRICH_NO_README_GRAPHQL if no_readme else REPO_ENRICH_GRAPHQL
    try:
        res = run_gh(
            [
                "api",
                "graphql",
                "-f",
                f"query={gql}",
                "-f",
                f"owner={owner}",
                "-f",
                f"name={name}",
            ],
            timeout=15,
            retries=1,
        )
    except GhError as exc:
        return f"Repo enrich failed for {item.repo}: {exc}"

    repo_data = (res.get("data") or {}).get("repository") or {}
    if not repo_data and "errors" in res:
        return f"Repo enrich failed for {item.repo}: {res['errors']}"

    if not item.owner_type:
        item.owner_type = (repo_data.get("owner") or {}).get("__typename") or ""
    open_issues_obj = repo_data.get("openIssues")
    if isinstance(open_issues_obj, dict) and open_issues_obj.get("totalCount") is not None:
        item.open_issues = int(open_issues_obj["totalCount"])
    open_prs_obj = repo_data.get("openPRs")
    if isinstance(open_prs_obj, dict) and open_prs_obj.get("totalCount") is not None:
        item.open_prs = int(open_prs_obj["totalCount"])

    # Root directory layout: directories first, then stack/build manifests ahead of boilerplate
    entries = (repo_data.get("rootTree") or {}).get("entries") or []
    dirs = sorted(e["name"] + "/" for e in entries if e and e.get("type") == "tree" and not e["name"].startswith("."))
    raw_files = [e["name"] for e in entries if e and e.get("type") == "blob" and not e["name"].startswith(".")]
    manifest_files = sorted(f for f in raw_files if f.lower() in PRIORITY_ROOT_FILES)
    other_files = sorted(f for f in raw_files if f.lower() not in PRIORITY_ROOT_FILES)
    files = manifest_files + other_files
    item.root_entries = (dirs[:9] + files[:6])[:15]

    # README excerpt (omitted when --no-readme is set)
    if no_readme:
        item.readme_excerpt = ""
    else:
        readme_text = (
            (repo_data.get("readmeUpper") or {}).get("text")
            or (repo_data.get("readmeLower") or {}).get("text")
            or ""
        )
        item.readme_excerpt = clean_readme(readme_text, max_chars=650)

    # Latest release
    rel = repo_data.get("latestRelease")
    if rel and rel.get("tagName"):
        item.latest_release = {
            "tag": rel.get("tagName") or "",
            "date": (rel.get("publishedAt") or "")[:10],
            "summary": clean_text(rel.get("description"), max_chars=180),
        }

    # Recent non-bot merged PRs: sort client-side by true mergedAt DESC (GraphQL only supports UPDATED_AT)
    prs_raw = [p for p in ((repo_data.get("pullRequests") or {}).get("nodes") or []) if p and p.get("url")]
    prs_raw.sort(key=lambda p: p.get("mergedAt") or "", reverse=True)
    cutoff_180d = (dt.date.today() - dt.timedelta(days=180)).isoformat()
    recent: list[dict[str, str]] = []
    fallback_chores: list[dict[str, str]] = []
    total_non_bot_prs = 0
    substantive_recent_prs = 0
    latest_non_bot_pr_ts: dt.datetime | None = None
    for pr in prs_raw:
        author_obj = pr.get("author") or {}
        if is_bot(author_obj.get("login"), author_obj.get("__typename")):
            continue
        total_non_bot_prs += 1
        title = pr.get("title") or ""
        merged_raw = pr.get("mergedAt") or ""
        merged_day = merged_raw[:10]
        merged_dt = _parse_iso_timestamp(merged_raw)
        if merged_dt is not None and (latest_non_bot_pr_ts is None or merged_dt > latest_non_bot_pr_ts):
            latest_non_bot_pr_ts = merged_dt
        if merged_day >= cutoff_180d and not _is_maintenance_only_pr(title):
            substantive_recent_prs += 1
        entry = {
            "number": str(pr.get("number") or ""),
            "title": title,
            "url": pr.get("url") or "",
            "merged_at": merged_day,
        }
        if RECENT_PR_NOISE_RE.search(title):
            fallback_chores.append(entry)
            continue
        if len(recent) < 3:
            recent.append(entry)
    if len(recent) < 3 and fallback_chores:
        recent.extend(fallback_chores[: 3 - len(recent)])
    item.recent_prs = recent

    # Direct-push activity check on default branch so active solo repos without PRs aren't flagged [stale-code]
    commit_nodes = (
        (((repo_data.get("defaultBranchRef") or {}).get("target") or {}).get("history") or {}).get("nodes") or []
    )
    substantive_recent_commits = 0
    for c in commit_nodes:
        if not c:
            continue
        c_raw = c.get("committedDate") or ""
        c_day = c_raw[:10]
        if c_day < cutoff_180d:
            continue
        c_author = c.get("author") or {}
        c_user = c_author.get("user")
        if c_user:
            if is_bot(c_user.get("login"), c_user.get("__typename")):
                continue
        else:
            c_name = (c_author.get("name") or "").strip()
            if c_name and is_bot(c_name):
                continue
        headline = (c.get("messageHeadline") or "").strip()
        if not headline or _is_maintenance_only_pr(headline):
            continue
        c_dt = _parse_iso_timestamp(c_raw)
        is_newer_than_pr = (
            c_dt is not None and latest_non_bot_pr_ts is not None and c_dt > latest_non_bot_pr_ts
        )
        if total_non_bot_prs == 0 or is_newer_than_pr:
            substantive_recent_commits += 1

    item.activity_flag = _assess_repo_activity(
        item.created_at,
        item.latest_release,
        substantive_recent_prs,
        total_non_bot_prs,
        substantive_recent_commits=substantive_recent_commits,
    )
    return None


def compute_repo_score(item: RepoItem) -> float:
    relevance_score = max(0.0, (25 - item.search_rank) * 0.25)
    stars_score = math.log10(max(item.stars, 0) + 10) * 2.2
    lang_bonus = 1.0 if item.language and item.language != "Unknown" else 0.0

    freshness_score = 0.0
    if item.pushed_at:
        try:
            pushed_date = dt.date.fromisoformat(item.pushed_at[:10])
            age_days = (dt.date.today() - pushed_date).days
            if age_days <= 30:
                freshness_score = 2.5
            elif age_days <= 90:
                freshness_score = 1.5
            elif age_days <= 180:
                freshness_score = 0.5
        except ValueError:
            pass

    activity_penalty = 0.0
    if item.activity_flag == "maintenance_only":
        activity_penalty = -4.5
    elif item.activity_flag == "stale_code":
        activity_penalty = -3.5

    return round(relevance_score + stars_score + lang_bonus + freshness_score + activity_penalty, 2)


def search_repos(args: argparse.Namespace) -> tuple[dict[str, Any], list[RepoItem]]:
    t0 = time.perf_counter()
    if not (1 <= args.top <= 40):
        raise ValueError("--top must be between 1 and 40.")
    if not (1 <= args.candidates <= 40):
        raise ValueError("--candidates must be between 1 and 40.")

    since_raw = args.since
    since_date = None if (since_raw and since_raw.strip().lower() == "all") else parse_since(since_raw)
    created_date = parse_since(args.created_since)
    org_filter = normalize_owner_filter(getattr(args, "org", None), "--org")
    user_filter = normalize_owner_filter(getattr(args, "user", None), "--user")
    if org_filter and user_filter:
        raise ValueError("Cannot combine --user and --org; pass only one.")

    max_stars = getattr(args, "max_stars", None)
    if max_stars is not None and max_stars < 0:
        raise ValueError("--max-stars must be >= 0.")
    if args.min_stars is not None:
        if args.min_stars < 0:
            raise ValueError("--min-stars must be >= 0.")
        min_stars = args.min_stars
        if max_stars is not None and min_stars > max_stars:
            raise ValueError(f"--min-stars ({min_stars}) cannot exceed --max-stars ({max_stars}).")
    else:
        default_min = 0 if (org_filter or user_filter) else 100
        min_stars = 0 if (max_stars is not None and max_stars < default_min) else default_min

    query_parts: list[str] = []
    for ph in args.phrase or []:
        ph_clean = ph.strip().strip('"')
        if ph_clean:
            query_parts.append(f'"{ph_clean}"')
    raw_query = _join_query(args.query)
    if raw_query:
        query_parts.append(raw_query)
    effective_query = " ".join(query_parts).strip()
    if not effective_query and not (org_filter or user_filter):
        raise ValueError("Provide a search query, --phrase, --user, or --org.")

    q_tokens: list[str] = ([effective_query] if effective_query else []) + ["fork:false", "archived:false"]
    if max_stars is not None:
        q_tokens.append(f"stars:{min_stars}..{max_stars}")
    elif min_stars > 0:
        q_tokens.append(f"stars:>={min_stars}")
    if since_date:
        q_tokens.append(f"pushed:>={since_date}")
    if created_date:
        q_tokens.append(f"created:>={created_date}")
    lang_clean = (args.lang or "").strip().strip('"') or None
    if lang_clean:
        lang_tok = f'"{lang_clean}"' if any(ch.isspace() for ch in lang_clean) else lang_clean
        q_tokens.append(f"language:{lang_tok}")
    if org_filter:
        q_tokens.append(f"org:{org_filter}")
    elif user_filter:
        q_tokens.append(f"user:{user_filter}")

    sort_map = {
        "stars": "sort:stars-desc",
        "updated": "sort:updated-desc",
        "relevance": "",
    }
    if sort_map.get(args.sort):
        q_tokens.append(sort_map[args.sort])

    search_q = " ".join(q_tokens)
    fetch_limit = max(10, min(max(args.candidates, args.top), 40))

    stats = {
        "candidates": 0,
        "total_matches": 0,
        "filtered_lists_or_books": 0,
        "filtered_inactive_or_empty": 0,
    }
    items: list[RepoItem] = []
    seen_repos: set[str] = set()

    def _ingest_repo_page(raw_page: dict[str, Any], rank_offset: int) -> None:
        for idx, node in enumerate(raw_page.get("nodes") or []):
            if not node or not node.get("nameWithOwner"):
                continue
            stats["candidates"] += 1
            if node.get("isArchived") or node.get("isFork") or node.get("isEmpty"):
                stats["filtered_inactive_or_empty"] += 1
                continue
            repo = node.get("nameWithOwner") or ""
            if repo in seen_repos:
                continue
            desc = (node.get("description") or "").strip()
            topics = [
                ((t.get("topic") or {}).get("name") or "")
                for t in ((node.get("repositoryTopics") or {}).get("nodes") or [])
                if t and (t.get("topic") or {}).get("name")
            ]
            if not args.include_lists and is_list_or_book_repo(repo, desc, topics):
                stats["filtered_lists_or_books"] += 1
                continue
            seen_repos.add(repo)
            item = RepoItem(
                repo=repo,
                url=node.get("url") or "",
                description=desc,
                stars=int(node.get("stargazerCount") or 0),
                forks=int(node.get("forkCount") or 0),
                language=((node.get("primaryLanguage") or {}).get("name") or "Unknown"),
                license_id=((node.get("licenseInfo") or {}).get("spdxId") or "None"),
                created_at=(node.get("createdAt") or "")[:10],
                pushed_at=(node.get("pushedAt") or "")[:10],
                owner_type=((node.get("owner") or {}).get("__typename") or ""),
                topics=topics,
                search_rank=rank_offset + idx,
            )
            item.score = compute_repo_score(item)
            items.append(item)

    raw1 = query_graphql(REPO_SEARCH_GRAPHQL, search_q, fetch_limit)
    stats["total_matches"] = int(raw1.get("repositoryCount") or 0)
    _ingest_repo_page(raw1, rank_offset=0)

    # 1-page backfill if filtered lists/books depleted top results
    if len(items) < args.top:
        pi = raw1.get("pageInfo") or {}
        if pi.get("hasNextPage") and pi.get("endCursor"):
            raw2 = query_graphql(REPO_SEARCH_GRAPHQL, search_q, fetch_limit, after=pi["endCursor"])
            _ingest_repo_page(raw2, rank_offset=fetch_limit)

    if args.sort == "relevance":
        items.sort(key=lambda it: (it.score, it.stars), reverse=True)
        enrich_pool = items[: min(len(items), args.top + 3)]
    else:
        items.sort(key=lambda it: it.search_rank)
        enrich_pool = items[: args.top]

    no_readme = bool(getattr(args, "no_readme", False))
    warnings: list[str] = detect_query_syntax_warnings(effective_query)
    if enrich_pool:
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(enrich_pool))) as pool:
            if no_readme:
                futs = [pool.submit(_fetch_repo_enrichment, it, no_readme=True) for it in enrich_pool]
            else:
                futs = [pool.submit(_fetch_repo_enrichment, it) for it in enrich_pool]
            for fut in futs:
                warn = fut.result()
                if warn:
                    warnings.append(warn)

    if args.sort == "relevance":
        for it in enrich_pool:
            it.score = compute_repo_score(it)
        enrich_pool.sort(key=lambda it: (it.score, it.stars), reverse=True)
        top_items = enrich_pool[: args.top]
    else:
        top_items = enrich_pool

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    meta = {
        "mode": "repos",
        "query": effective_query,
        "org": org_filter,
        "user": user_filter,
        "lang": lang_clean,
        "sort": args.sort,
        "min_stars": min_stars,
        "max_stars": max_stars,
        "since": since_date,
        "created_since": created_date,
        "elapsed_ms": elapsed_ms,
        "stats": stats,
        "warnings": warnings,
        "search_query": search_q,
    }
    return meta, top_items


def format_repos_markdown(meta: dict[str, Any], items: list[RepoItem]) -> str:
    lines: list[str] = []
    owner_scope = (
        f"user:{meta['user']}"
        if meta.get("user")
        else (f"org:{meta['org']}" if meta.get("org") else "global")
    )
    min_stars = meta.get("min_stars", 0)
    max_stars = meta.get("max_stars")
    if max_stars is not None:
        star_scope = f"★{min_stars}..{max_stars}"
    elif owner_scope == "global" or min_stars > 0:
        star_scope = f"★>={min_stars}"
    else:
        star_scope = ""
    scope_parts = [f"{owner_scope} {star_scope}".strip()]
    if meta.get("since"):
        scope_parts.append(f"pushed>={meta['since']}")
    if meta.get("created_since"):
        scope_parts.append(f"created>={meta['created_since']}")
    if meta.get("lang"):
        scope_parts.append(f"lang:{meta['lang']}")

    title_query = meta.get("query") or owner_scope
    lines.append(f"# GitHub Repo Analysis: `{title_query}` ({' | '.join(scope_parts)})")
    stats = meta["stats"]
    total_note = f" / {stats['total_matches']} total" if stats.get("total_matches") is not None else ""
    lines.append(
        f"- **Stats**: {len(items)} engineering repos returned in {meta['elapsed_ms']}ms "
        f"(candidates: {stats['candidates']}{total_note}, filtered: {stats['filtered_lists_or_books']} awesome/lists/books, "
        f"{stats['filtered_inactive_or_empty']} archived/fork/empty)"
    )
    if meta.get("warnings"):
        lines.append(f"- **Warnings**: {'; '.join(meta['warnings'])}")

    if not items:
        lines.append("")
        lines.append(
            "> No active engineering repositories matched. Try broader English keywords, "
            "lower `--min-stars`, or `--since 12m`."
        )
        return "\n".join(lines)

    for idx, it in enumerate(items, start=1):
        lines.append("")
        flag_tag = f" [{it.activity_flag.replace('_', '-')}]" if it.activity_flag != "active" else ""
        owner_label = "Org" if it.owner_type == "Organization" else it.owner_type
        meta_parts = [f"★{it.stars}", f"⑂{it.forks}"]
        if owner_label:
            meta_parts.append(owner_label)
        meta_parts.extend([it.language, it.license_id])
        lines.append(f"## {idx}. [{it.repo}]({it.url}) ({' | '.join(meta_parts)}){flag_tag}")
        open_parts: list[str] = []
        if it.open_issues is not None:
            open_parts.append(f"{it.open_issues} issues")
        if it.open_prs is not None:
            open_parts.append(f"{it.open_prs} PRs")
        open_str = f" | **Open**: {' / '.join(open_parts)}" if open_parts else ""
        topic_str = f" | **Topics**: `{', '.join(it.topics)}`" if it.topics else ""
        lines.append(
            f"- **Created**: `{it.created_at}` | **Last Push**: `{it.pushed_at}`{open_str}{topic_str}"
        )
        if it.description:
            lines.append(f"- **Pitch**: {it.description}")
        if it.root_entries:
            lines.append(f"- **Root Layout**: {', '.join(f'`{e}`' for e in it.root_entries)}")
        if it.latest_release:
            rel = it.latest_release
            rel_sum = f" — {rel['summary']}" if rel["summary"] else ""
            lines.append(f"- **Latest Release**: `{rel['tag']}` ({rel['date']}){rel_sum}")
        if it.recent_prs:
            lines.append("- **Recent Merged PRs**:")
            for pr in it.recent_prs:
                lines.append(f"  - [#{pr['number']}]({pr['url']}) ({pr['merged_at']}): {pr['title']}")
        if it.readme_excerpt:
            lines.append(f"- **README Extract**: {it.readme_excerpt}")

    return "\n".join(lines)


def serialize_repo_item(it: RepoItem) -> dict[str, Any]:
    return {
        "repo": it.repo,
        "url": it.url,
        "description": it.description,
        "stars": it.stars,
        "forks": it.forks,
        "owner_type": it.owner_type or None,
        "open_issues": it.open_issues,
        "open_prs": it.open_prs,
        "language": it.language,
        "license": it.license_id,
        "created_at": it.created_at,
        "pushed_at": it.pushed_at,
        "topics": it.topics,
        "score": it.score,
        "root_entries": it.root_entries,
        "latest_release": it.latest_release,
        "recent_prs": it.recent_prs,
        "activity_flag": it.activity_flag,
        "readme_excerpt": it.readme_excerpt,
    }


def _add_prs_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "query",
        nargs="*",
        default=[],
        help="Search keywords (prefer concise English engineering terms; optional when --phrase is set)",
    )
    p.add_argument(
        "--phrase",
        action="append",
        help="Exact phrase to wrap in quotes safely across Windows cmd/PowerShell (repeatable)",
    )
    p.add_argument("--repo", help="Limit to a single repository, e.g. langfuse/langfuse")
    p.add_argument("--org", help="Limit to a GitHub organization, e.g. langchain-ai")
    p.add_argument(
        "--kind",
        choices=("all", "pr", "issue"),
        default="all",
        help="Evidence source: merged PRs, PR-closed issues, or both (default: all)",
    )
    p.add_argument(
        "--match-in",
        choices=("title-body", "title", "all"),
        default="title-body",
        help="Where keywords must match (default: title-body, avoids giant unrelated comment threads)",
    )
    p.add_argument(
        "--sort",
        choices=("auto", "relevance", "interactions", "reactions", "updated"),
        default="auto",
        help="GitHub search sort order (default: auto -> relevance)",
    )
    p.add_argument(
        "--min-stars",
        type=int,
        default=None,
        help="Minimum repository stars (default: 100 globally, 0 when --repo/--org is set)",
    )
    p.add_argument(
        "--since",
        help="Only include PRs merged / issues closed on or after date (YYYY-MM-DD or 90d/18m/2y)",
    )
    p.add_argument("--top", type=int, default=5, help="Number of top results to return (default: 5)")
    p.add_argument(
        "--candidates",
        type=int,
        default=None,
        help="Candidates fetched per lane per page (default: 50 globally, 20 in repo/org; max: 50)",
    )
    p.add_argument(
        "--max-diff-lines",
        type=int,
        default=30,
        help="Max diff lines per PR across key files (default: 30)",
    )
    p.add_argument("--no-diff", action="store_true", help="Skip fetching PR file diffs (fastest, lowest tokens)")
    p.add_argument(
        "--format",
        choices=("md", "json"),
        default="md",
        help="Output format: compact Markdown or JSON (default: md)",
    )


def _add_repos_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "query",
        nargs="*",
        default=[],
        help="Topic or capability keywords (prefer concise English terms)",
    )
    p.add_argument(
        "--phrase",
        action="append",
        help="Exact phrase to wrap in quotes safely across Windows cmd/PowerShell (repeatable)",
    )
    p.add_argument("--org", help="Limit to a GitHub organization")
    p.add_argument("--user", help="Limit to a GitHub user account, e.g. oil-oil")
    p.add_argument("--lang", help="Filter by primary programming language, e.g. Python, TypeScript, Rust")
    p.add_argument(
        "--min-stars",
        type=int,
        default=None,
        help="Minimum stars (default: 100 globally, 0 with --org/--user or small --max-stars)",
    )
    p.add_argument(
        "--max-stars",
        type=int,
        default=None,
        help="Maximum stars (e.g. 8000 to inspect mid-tier repos without megarepo crowding)",
    )
    p.add_argument(
        "--since",
        default="6m",
        help="Only include repos pushed on or after date (default: 6m; use YYYY-MM-DD, 90d, 12m, or 'all')",
    )
    p.add_argument(
        "--created-since",
        help="Optional filter for recently created repos (e.g. 6m, 12m, YYYY-MM-DD)",
    )
    p.add_argument(
        "--sort",
        choices=("relevance", "stars", "updated"),
        default="relevance",
        help="GitHub repo search sort order (default: relevance)",
    )
    p.add_argument("--top", type=int, default=5, help="Number of top repos to analyze (default: 5)")
    p.add_argument(
        "--candidates",
        type=int,
        default=25,
        help="Candidate repos fetched before filtering & ranking (default: 25, max: 40)",
    )
    p.add_argument(
        "--include-lists",
        action="store_true",
        help="Include awesome-lists, paper catalogs, and book repos (filtered out by default)",
    )
    p.add_argument(
        "--no-readme",
        action="store_true",
        help="Skip fetching/rendering README extracts (lowest tokens for wide candidate scans)",
    )
    p.add_argument(
        "--format",
        choices=("md", "json"),
        default="md",
        help="Output format: compact Markdown or JSON (default: md)",
    )


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="gh-evidence",
        description="GitHub search & engineering analysis CLI: discover/compare active repos (`repos`) or drill into merged PRs/issues (`prs`).",
    )
    sub = p.add_subparsers(dest="mode")
    p_repos = sub.add_parser(
        "repos",
        help="Discover and analyze active engineering repositories (filters out awesome-lists/books, extracts README, layout, releases, recent PRs)",
    )
    _add_repos_args(p_repos)

    p_prs = sub.add_parser(
        "prs",
        help="Search verifiable Merged PRs, PR-closed Issues, maintainer notes, and core diffs (default when subcommand omitted)",
    )
    _add_prs_args(p_prs)
    return p


_SUBCOMMAND_TYPOS = {
    "repo": "repos",
    "repository": "repos",
    "repositories": "repos",
    "pr": "prs",
    "pull": "prs",
    "pulls": "prs",
    "issue": "prs",
    "issues": "prs",
    "search": "repos` or `prs",
}


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0].lower() in _SUBCOMMAND_TYPOS:
        bad = raw_argv[0]
        hint = _SUBCOMMAND_TYPOS[bad.lower()]
        print(
            f"Error: Unknown subcommand '{bad}'. Did you mean `{hint}`? "
            f"(Pass `prs {bad} ...` explicitly if searching PRs for the literal keyword '{bad}'.)",
            file=sys.stderr,
        )
        return 2
    # Default to `prs` mode when user omits subcommand (backward compatible)
    if raw_argv and raw_argv[0] not in ("repos", "prs", "-h", "--help"):
        raw_argv = ["prs", *raw_argv]

    parser = build_parser()
    args = parser.parse_args(raw_argv)
    if not args.mode:
        parser.print_help()
        return 0

    if not shutil.which("gh"):
        print("Error: `gh` CLI not found in PATH. Install from https://cli.github.com/", file=sys.stderr)
        return 2

    try:
        if args.mode == "repos":
            meta, repo_items = search_repos(args)
            if args.format == "json":
                out = json.dumps(
                    {"meta": meta, "results": [serialize_repo_item(it) for it in repo_items]},
                    ensure_ascii=False,
                    indent=2,
                )
            else:
                out = format_repos_markdown(meta, repo_items)
                out += f"\n\n<!-- approx_tokens: ~{estimate_tokens(out)} -->"
        else:
            meta, pr_items = search_evidence(args)
            if args.format == "json":
                out = json.dumps(
                    {"meta": meta, "results": [serialize_item(it) for it in pr_items]},
                    ensure_ascii=False,
                    indent=2,
                )
            else:
                out = format_markdown(meta, pr_items)
                out += f"\n\n<!-- approx_tokens: ~{estimate_tokens(out)} -->"
    except (GhError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
