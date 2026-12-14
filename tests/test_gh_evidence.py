"""Offline unit tests for gh_evidence.py (zero third-party dependencies)."""

from __future__ import annotations

import datetime as dt
import io
import json
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import gh_evidence as ge


class TestTruncatePatchAndDiffFiles(unittest.TestCase):
    def test_small_patch_kept_intact(self) -> None:
        small = "@@ -1,3 +1,3 @@\n line1\n-old\n+new\n line3"
        self.assertEqual(ge.truncate_patch(small, 10), small)

    def test_centers_on_real_change_and_strictly_bounds_lines(self) -> None:
        patch = (
            "@@ -231,14 +231,14 @@ function completedKey(sourceId: string): string {\n"
            " // header comment 1\n"
            " // header comment 2\n"
            " // header comment 3\n"
            " // header comment 4\n"
            " export const defaultSynthesize = async () => {\n"
            "   const res = await chat({\n"
            "     model,\n"
            "     system,\n"
            "     messages: [{ role: 'user', content: user }],\n"
            "     maxTokens: 2048,\n"
            "-    promptCaching: true,\n"
            "+    promptCaching: false,\n"
            "   });\n"
            " };"
        )
        out = ge.truncate_patch(patch, 8, query_terms=["prompt", "caching", "enrich"])
        lines = out.splitlines()
        self.assertLessEqual(len(lines), 8)
        self.assertIn("-    promptCaching: true,", out)
        self.assertIn("+    promptCaching: false,", out)

    def test_tight_budgets_always_bounded_and_contain_change(self) -> None:
        patch = (
            "@@ -10,9 +10,9 @@ def foo():\n"
            " a = 1\n"
            " b = 2\n"
            " c = 3\n"
            "-return a + b\n"
            "+return a + b + c\n"
            " d = 4\n"
            " e = 5"
        )
        for cap in (1, 2, 3, 4):
            out = ge.truncate_patch(patch, cap)
            lines = out.splitlines()
            self.assertLessEqual(len(lines), cap, msg=f"cap={cap} exceeded: {lines}")
            self.assertTrue(
                any(ge._is_change_line(ln) for ln in lines),
                msg=f"cap={cap} missing real change line: {out}",
            )

    def test_multi_hunk_prefers_query_matching_cluster(self) -> None:
        patch = (
            "@@ -1,6 +1,6 @@ def unrelated():\n"
            " x = 1\n"
            "-y = 2\n"
            "+y = 3\n"
            " z = 4\n"
            "@@ -100,6 +100,6 @@ def bedrock_handler():\n"
            " payload = {}\n"
            "-payload['cache'] = None\n"
            "+payload['cachePoint'] = {'type': 'default'}\n"
            " return payload"
        )
        out = ge.truncate_patch(patch, 6, query_terms=["bedrock", "cachepoint"])
        lines = out.splitlines()
        self.assertLessEqual(len(lines), 6)
        self.assertIn("cachePoint", out)
        self.assertNotIn("-y = 2", out)

    def test_import_only_change_not_skipped(self) -> None:
        patch = (
            "@@ -1,8 +1,8 @@\n"
            " import a\n"
            " import b\n"
            " import c\n"
            " import d\n"
            "-import old_mod\n"
            "+import new_mod\n"
            " import e\n"
            " import f"
        )
        out = ge.truncate_patch(patch, 5)
        self.assertLessEqual(len(out.splitlines()), 5)
        self.assertIn("-import old_mod", out)
        self.assertIn("+import new_mod", out)

    def test_long_cluster_preserves_delete_add_transition(self) -> None:
        lines = ["@@ -1,20 +1,20 @@ def big():"]
        lines.extend(f"-old_{i}()" for i in range(12))
        lines.extend(f"+new_{i}()" for i in range(12))
        out = ge.truncate_patch("\n".join(lines), 8)
        out_lines = out.splitlines()
        self.assertLessEqual(len(out_lines), 8)
        self.assertTrue(any(ln.startswith("-old_") for ln in out_lines))
        self.assertTrue(any(ln.startswith("+new_") for ln in out_lines))

    def test_fetch_pr_diff_files_tilts_lead_budget_filters_noise_and_caps_total(self) -> None:
        enrich_patch = "\n".join(
            [
                "@@ -1,12 +1,12 @@",
                *[f" ctx_{i}" for i in range(8)],
                "-promptCaching: true",
                "+promptCaching: false",
                " end_1",
                " end_2",
            ]
        )
        big_other_patch = "\n".join(["@@ -1,25 +1,25 @@", *[f"+sync_line_{i}" for i in range(25)]])
        api_payload = [
            {"filename": "pnpm-lock.yaml", "status": "modified", "additions": 500, "deletions": 100, "patch": "+lock"},
            {"filename": "assets/logo.png", "status": "added", "additions": 0, "deletions": 0, "patch": ""},
            {
                "filename": "src/sync_a.ts",
                "status": "modified",
                "additions": 25,
                "deletions": 0,
                "patch": big_other_patch,
            },
            {
                "filename": "src/sync_b.ts",
                "status": "modified",
                "additions": 20,
                "deletions": 0,
                "patch": big_other_patch,
            },
            {
                "filename": "src/commands/enrich.ts",
                "status": "modified",
                "additions": 1,
                "deletions": 1,
                "patch": enrich_patch,
            },
        ]
        with mock.patch.object(ge, "run_gh", return_value=api_payload) as mock_gh:
            files, skipped = ge.fetch_pr_diff_files(
                "owner/repo",
                9555,
                max_diff_lines=30,
                query_terms=["prompt", "caching", "enrich"],
                changed_files_hint=51,
            )

        mock_gh.assert_called_once()
        self.assertIn("per_page=100", mock_gh.call_args[0][0][1])
        self.assertEqual(skipped, 2)
        self.assertEqual(files[0].filename, "src/commands/enrich.ts")
        self.assertIn("-promptCaching: true", files[0].patch)
        self.assertIn("+promptCaching: false", files[0].patch)
        total_lines = sum(len(df.patch.splitlines()) for df in files if df.patch)
        self.assertLessEqual(total_lines, 30)


class TestScoringAndNoiseFiltering(unittest.TestCase):
    def _make_item(self, **overrides: object) -> ge.EvidenceItem:
        base = {
            "repo": "org/repo",
            "stars": 1000,
            "pr_number": 1,
            "pr_title": "fix(core): handle edge case",
            "pr_url": "https://github.com/org/repo/pull/1",
            "merged_at": dt.date.today().isoformat() + "T00:00:00Z",
            "changed_files": 2,
            "additions": 40,
            "deletions": 5,
            "reactions": 0,
            "summary": "",
            "search_rank": 2,
        }
        base.update(overrides)
        return ge.EvidenceItem(**base)

    def test_docs_and_tiny_comment_pr_demoted_below_real_fix(self) -> None:
        docs_comment_pr = self._make_item(
            repo="big/repo",
            stars=41000,
            pr_title="docs: correct extraction prompt caching comment",
            changed_files=1,
            additions=2,
            deletions=3,
            verdicts=[ge.Verdict("maint", "COLLABORATOR", "comment", "Merged thanks!", "2026-12-01")],
            search_rank=1,
        )
        real_fix_pr = self._make_item(
            repo="small/repo",
            stars=580,
            pr_title="fix(runtime): add prompt caching to subagent model calls",
            changed_files=2,
            additions=129,
            deletions=1,
            linked_issues=[{"number": 278, "title": "no caching", "url": "https://github.com/small/repo/issues/278"}],
            search_rank=3,
        )
        self.assertLess(ge.compute_score(docs_comment_pr), ge.compute_score(real_fix_pr))

    def test_post_enrich_docs_only_diff_adds_penalty(self) -> None:
        item = self._make_item(pr_title="update prompt caching notes")
        score_before = ge.compute_score(item)
        item.diff_files = [ge.DiffFile("docs/guide.md", "modified", 10, 2, "+note")]
        score_after = ge.compute_score(item)
        self.assertLess(score_after, score_before)

    def test_is_list_or_book_repo(self) -> None:
        self.assertTrue(ge.is_list_or_book_repo("u/awesome-agents", "tools", []))
        self.assertTrue(
            ge.is_list_or_book_repo(
                "lopopolo/harness-engineering",
                "Ryan's anthology, field guide, and agent context bundle",
                [],
            )
        )
        self.assertTrue(ge.is_list_or_book_repo("u/my-repo", "desc", ["reading-list"]))
        self.assertFalse(
            ge.is_list_or_book_repo(
                "2akouwu/reverify",
                "Deterministic ground truth verifier MCP server + CLI",
                ["ai-agents", "developer-tools"],
            )
        )

    def test_extract_verdicts_filters_bots_commands_and_untrusted(self) -> None:
        comments = [
            {
                "author": {"login": "dependabot[bot]"},
                "authorAssociation": "COLLABORATOR",
                "bodyText": "This is a long automated dependency update notice.",
                "createdAt": "2026-12-01T00:00:00Z",
            },
            {
                "author": {"login": "alice"},
                "authorAssociation": "OWNER",
                "bodyText": "/lgtm please merge this right away",
                "createdAt": "2026-12-02T00:00:00Z",
            },
            {
                "author": {"login": "daniel"},
                "authorAssociation": "MEMBER",
                "bodyText": "@clawsweeper re-review",
                "createdAt": "2026-12-02T12:00:00Z",
            },
            {
                "author": {"login": "random_user"},
                "authorAssociation": "NONE",
                "bodyText": "I am not a maintainer but here is a long comment.",
                "createdAt": "2026-12-03T00:00:00Z",
            },
            {
                "author": {"login": "bob"},
                "authorAssociation": "MEMBER",
                "bodyText": "Merged after verifying the cache breakpoint stays lazy when gleaning is disabled.",
                "createdAt": "2026-12-04T00:00:00Z",
            },
        ]
        verdicts = ge.extract_verdicts(comments, None)
        self.assertEqual(len(verdicts), 1)
        self.assertEqual(verdicts[0].author, "bob")

    def test_repo_enrichment_skips_chores_backfills_and_prioritizes_manifests(self) -> None:
        item = ge.RepoItem(
            repo="owner/demo",
            url="https://github.com/owner/demo",
            description="Demo repo",
            stars=500,
            forks=20,
            language="Python",
            license_id="MIT",
            created_at="2026-01-01",
            pushed_at="2026-12-01",
        )
        gql_response = {
            "data": {
                "repository": {
                    "owner": {"__typename": "User"},
                    "openIssues": {"totalCount": 3},
                    "openPRs": {"totalCount": 1},
                    "rootTree": {
                        "entries": [
                            {"name": "src", "type": "tree"},
                            {"name": "README.md", "type": "blob"},
                            {"name": "CONTRIBUTING.md", "type": "blob"},
                            {"name": "AGENTS.md", "type": "blob"},
                            {"name": "LICENSE", "type": "blob"},
                            {"name": "NOTICE", "type": "blob"},
                            {"name": "CHANGELOG.md", "type": "blob"},
                            {"name": "pyproject.toml", "type": "blob"},
                        ]
                    },
                    "readmeUpper": {"text": "# Demo\nA real engineering library for testing."},
                    "readmeLower": None,
                    "latestRelease": {
                        "tagName": "v1.0.0",
                        "publishedAt": "2026-12-01T00:00:00Z",
                        "description": "Initial release",
                    },
                    "pullRequests": {
                        "nodes": [
                            {
                                "number": 10,
                                "title": "chore(deps): Bump fastmcp to 4.1.7",
                                "url": "https://github.com/owner/demo/pull/10",
                                "mergedAt": "2026-12-05T00:00:00Z",
                                "author": {"login": "human1"},
                            },
                            {
                                "number": 9,
                                "title": "chore: update CODEOWNERS",
                                "url": "https://github.com/owner/demo/pull/9",
                                "mergedAt": "2026-12-04T00:00:00Z",
                                "author": {"login": "human2"},
                            },
                            {
                                "number": 8,
                                "title": "feat(core): add streaming parser",
                                "url": "https://github.com/owner/demo/pull/8",
                                "mergedAt": "2026-12-03T00:00:00Z",
                                "author": {"login": "human3"},
                            },
                            {
                                "number": 7,
                                "title": "fix: prevent memory leak",
                                "url": "https://github.com/owner/demo/pull/7",
                                "mergedAt": "2026-12-02T00:00:00Z",
                                "author": {"login": "dependabot[bot]"},
                            },
                        ]
                    },
                }
            }
        }
        with mock.patch.object(ge, "run_gh", return_value=gql_response):
            warn = ge._fetch_repo_enrichment(item)

        self.assertIsNone(warn)
        # Manifest prioritized ahead of other blobs
        self.assertIn("pyproject.toml", item.root_entries)
        self.assertEqual(item.root_entries[0], "src/")
        self.assertEqual(item.root_entries[1], "pyproject.toml")
        # Substantive PR #8 comes first; bot PR #7 excluded; chores #10/#9 backfill remaining 2 slots
        self.assertEqual([p["number"] for p in item.recent_prs], ["8", "10", "9"])
        self.assertEqual(item.activity_flag, "active")
        self.assertEqual(item.owner_type, "User")
        self.assertEqual(item.open_issues, 3)
        self.assertEqual(item.open_prs, 1)

    def test_stale_legacy_repo_flagged_and_demoted_in_relevance_rerank(self) -> None:
        today = dt.date.today()
        old_created = (today - dt.timedelta(days=500)).isoformat()
        old_rel = {"tag": "v1.0.0", "date": (today - dt.timedelta(days=300)).isoformat(), "summary": ""}
        recent_rel = {"tag": "v2.0.0", "date": (today - dt.timedelta(days=10)).isoformat(), "summary": ""}

        # Legacy repo with only maintenance PRs and old release -> maintenance_only
        self.assertEqual(
            ge._assess_repo_activity(old_created, old_rel, substantive_recent_prs=0, total_non_bot_prs=3, today=today),
            "maintenance_only",
        )
        # Legacy repo with recent release (e.g. direct-push maintainer) -> stays active
        self.assertEqual(
            ge._assess_repo_activity(old_created, recent_rel, substantive_recent_prs=0, total_non_bot_prs=0, today=today),
            "active",
        )
        # Newly created repo (<180d) -> stays active
        new_created = (today - dt.timedelta(days=30)).isoformat()
        self.assertEqual(
            ge._assess_repo_activity(new_created, None, substantive_recent_prs=0, total_non_bot_prs=0, today=today),
            "active",
        )

        # In relevance mode, 16k-star maintenance_only repo is demoted below 3k-star active repo
        stale_legacy = ge.RepoItem(
            repo="old/webui",
            url="https://github.com/old/webui",
            description="Legacy UI",
            stars=16600,
            forks=2000,
            language="Python",
            license_id="MIT",
            created_at=old_created,
            pushed_at=today.isoformat(),
            activity_flag="maintenance_only",
            search_rank=1,
        )
        active_repo = ge.RepoItem(
            repo="new/stealth-mcp",
            url="https://github.com/new/stealth-mcp",
            description="Active MCP",
            stars=3400,
            forks=400,
            language="Python",
            license_id="MIT",
            created_at=old_created,
            pushed_at=today.isoformat(),
            activity_flag="active",
            search_rank=3,
        )
        self.assertLess(ge.compute_repo_score(stale_legacy), ge.compute_repo_score(active_repo))


class TestQueryParsingAndLaneLimits(unittest.TestCase):
    def test_parse_since_valid_and_invalid(self) -> None:
        self.assertIsNone(ge.parse_since(None))
        self.assertEqual(ge.parse_since("2026-01-15"), "2026-01-15")
        expected_90d = (dt.date.today() - dt.timedelta(days=90)).isoformat()
        self.assertEqual(ge.parse_since("90d"), expected_90d)
        with self.assertRaises(ValueError):
            ge.parse_since("next-week")

    def test_build_search_query(self) -> None:
        q = ge.build_search_query(
            '"prompt caching" bedrock',
            kind="issue",
            repo="org/repo",
            org=None,
            since_date="2026-01-01",
            sort_mode="interactions",
            match_in="title",
        )
        self.assertIn("is:issue state:closed linked:pr", q)
        self.assertIn("closed:>=2026-01-01", q)
        self.assertIn("repo:org/repo", q)
        self.assertIn("in:title", q)
        self.assertIn("sort:interactions-desc", q)
        self.assertTrue(q.endswith('"prompt caching" bedrock'))

    def test_global_dual_lane_uses_50_pr_and_25_issue_and_respects_override(self) -> None:
        seen_limits: list[tuple[str, int]] = []

        def fake_query_graphql(graphql: str, search_query: str, limit: int, after: str | None = None):
            lane = "pr" if "SearchMergedPRs" in graphql else "issue"
            seen_limits.append((lane, limit))
            return {"issueCount": 0, "pageInfo": {"hasNextPage": False}, "nodes": []}

        parser = ge.build_parser()
        with mock.patch.object(ge, "query_graphql", side_effect=fake_query_graphql):
            args_default = parser.parse_args(["prs", "prompt caching", "--no-diff"])
            ge.search_evidence(args_default)
            self.assertEqual(dict(seen_limits), {"pr": 50, "issue": 25})

            seen_limits.clear()
            args_override = parser.parse_args(["prs", "prompt caching", "--candidates", "40", "--no-diff"])
            ge.search_evidence(args_override)
            self.assertEqual(dict(seen_limits), {"pr": 40, "issue": 40})


class TestErrorHandlingDegradationAndPagination(unittest.TestCase):
    def test_main_missing_gh_returns_exit_2(self) -> None:
        err_buf = io.StringIO()
        with mock.patch.object(ge.shutil, "which", return_value=None), redirect_stderr(err_buf):
            code = ge.main(["repos", "mcp"])
        self.assertEqual(code, 2)
        self.assertIn("`gh` CLI not found", err_buf.getvalue())

    def test_main_omitted_subcommand_defaults_to_prs(self) -> None:
        out_buf = io.StringIO()
        empty_page = {"issueCount": 0, "pageInfo": {"hasNextPage": False}, "nodes": []}
        with (
            mock.patch.object(ge.shutil, "which", return_value="gh"),
            mock.patch.object(ge, "query_graphql", return_value=empty_page),
            redirect_stdout(out_buf),
        ):
            code = ge.main(["structured output", "--format", "json", "--no-diff"])
        self.assertEqual(code, 0)
        payload = json.loads(out_buf.getvalue())
        self.assertEqual(payload["meta"]["mode"], "prs")
        self.assertEqual(payload["results"], [])

    def test_run_gh_auth_rate_limit_and_5xx_retry(self) -> None:
        auth_proc = subprocess.CompletedProcess(["gh"], 1, stdout="", stderr="To get started, run: gh auth login")
        with (
            mock.patch.object(ge.subprocess, "run", return_value=auth_proc),
            self.assertRaisesRegex(ge.GhError, "not authenticated"),
        ):
            ge.run_gh(["api", "user"], retries=0)

        rate_proc = subprocess.CompletedProcess(["gh"], 1, stdout="", stderr="API rate limit exceeded")
        with (
            mock.patch.object(ge.subprocess, "run", return_value=rate_proc),
            self.assertRaisesRegex(ge.GhError, "rate limit"),
        ):
            ge.run_gh(["api", "user"], retries=0)

        err_503 = subprocess.CompletedProcess(["gh"], 1, stdout="", stderr="gh: HTTP 503 Service Unavailable")
        ok_proc = subprocess.CompletedProcess(["gh"], 0, stdout='{"ok": true}', stderr="")
        with (
            mock.patch.object(ge.subprocess, "run", side_effect=[err_503, ok_proc]) as mock_run,
            mock.patch.object(ge.time, "sleep"),
        ):
            res = ge.run_gh(["api", "user"], retries=1)
        self.assertEqual(res, {"ok": True})
        self.assertEqual(mock_run.call_count, 2)

    def test_run_gh_retries_transient_transport_and_caps_timeout_retry_at_one(self) -> None:
        ok_proc = subprocess.CompletedProcess(["gh"], 0, stdout='{"ok": true}', stderr="")
        timeout_exc = subprocess.TimeoutExpired(["gh", "api", "graphql"], timeout=15)

        # Single timeout recovers on retry
        with (
            mock.patch.object(ge.subprocess, "run", side_effect=[timeout_exc, ok_proc]) as mock_run,
            mock.patch.object(ge.time, "sleep"),
        ):
            res = ge.run_gh(["api", "graphql", "-f"], timeout=15, retries=2)
        self.assertEqual(res, {"ok": True})
        self.assertEqual(mock_run.call_count, 2)

        # Consecutive timeouts cap at 1 retry even when retries=2 (never burns 3x timeout)
        with (
            mock.patch.object(ge.subprocess, "run", side_effect=[timeout_exc, timeout_exc, ok_proc]) as mock_run,
            mock.patch.object(ge.time, "sleep"),
            self.assertRaisesRegex(ge.GhError, "timed out after 15s"),
        ):
            ge.run_gh(["api", "graphql", "-f"], timeout=15, retries=2)
        self.assertEqual(mock_run.call_count, 2)

        # retry_timeout=False surfaces timeout immediately so callers can step down page size
        with (
            mock.patch.object(ge.subprocess, "run", side_effect=[timeout_exc, ok_proc]) as mock_run,
            self.assertRaisesRegex(ge.GhError, "timed out after 20s"),
        ):
            ge.run_gh(["api", "graphql", "-f"], timeout=20, retries=2, retry_timeout=False)
        self.assertEqual(mock_run.call_count, 1)

        # Transient TLS/network transport errors retry cleanly
        tls_proc = subprocess.CompletedProcess(["gh"], 1, stdout="", stderr="Post https://api.github.com/graphql: net/http: TLS handshake timeout")
        with (
            mock.patch.object(ge.subprocess, "run", side_effect=[tls_proc, ok_proc]) as mock_run,
            mock.patch.object(ge.time, "sleep"),
        ):
            res = ge.run_gh(["api", "graphql"], retries=1)
        self.assertEqual(res, {"ok": True})
        self.assertEqual(mock_run.call_count, 2)

    def test_query_graphql_steps_down_limit_on_timeout_and_overload(self) -> None:
        seen_cmds: list[list[str]] = []

        def fake_run_gh_timeout(cmd: list[str], timeout: int = 30, retries: int = 2, retry_timeout: bool = True):
            seen_cmds.append(cmd)
            if len(seen_cmds) == 1:
                raise ge.GhError("`gh api graphql` timed out after 20s")
            return {"data": {"search": {"repositoryCount": 474, "nodes": [{"nameWithOwner": "obra/superpowers"}]}}}

        with (
            mock.patch.object(ge, "run_gh", side_effect=fake_run_gh_timeout),
            mock.patch.object(ge.time, "sleep"),
        ):
            res = ge.query_graphql(ge.REPO_SEARCH_GRAPHQL, "ai agent stars:>=5000", limit=25)
        self.assertEqual(res["repositoryCount"], 474)
        self.assertEqual(len(seen_cmds), 2)
        self.assertIn("limit=25", seen_cmds[0])
        self.assertIn("limit=12", seen_cmds[1])

        # Small limit (<10) never expands on step-down retry
        seen_cmds.clear()

        def fake_run_gh_overload(cmd: list[str], timeout: int = 30, retries: int = 2, retry_timeout: bool = True):
            seen_cmds.append(cmd)
            if len(seen_cmds) == 1:
                return {"errors": [{"message": "Something went wrong while executing your query."}]}
            return {"data": {"search": {"repositoryCount": 5, "nodes": []}}}

        with (
            mock.patch.object(ge, "run_gh", side_effect=fake_run_gh_overload),
            mock.patch.object(ge.time, "sleep"),
        ):
            ge.query_graphql(ge.REPO_SEARCH_GRAPHQL, "ai agent", limit=5)
        self.assertEqual(len(seen_cmds), 2)
        self.assertIn("limit=5", seen_cmds[1])

        # Rate-limit errors do not trigger step-down retry
        with (
            mock.patch.object(ge, "run_gh", side_effect=ge.GhError("GitHub API rate limit hit: 403")) as mock_gh,
            self.assertRaisesRegex(ge.GhError, "rate limit"),
        ):
            ge.query_graphql(ge.REPO_SEARCH_GRAPHQL, "ai agent", limit=25)
        self.assertEqual(mock_gh.call_count, 1)

    def test_zero_hits_markdown_for_repos_and_prs(self) -> None:
        out_repos = io.StringIO()
        empty_repo = {"repositoryCount": 0, "pageInfo": {"hasNextPage": False}, "nodes": []}
        with (
            mock.patch.object(ge.shutil, "which", return_value="gh"),
            mock.patch.object(ge, "query_graphql", return_value=empty_repo),
            redirect_stdout(out_repos),
        ):
            self.assertEqual(ge.main(["repos", "nonexistent_xyz_topic"]), 0)
        self.assertIn("No active engineering repositories matched", out_repos.getvalue())

        out_prs = io.StringIO()
        empty_pr = {"issueCount": 0, "pageInfo": {"hasNextPage": False}, "nodes": []}
        with (
            mock.patch.object(ge.shutil, "which", return_value="gh"),
            mock.patch.object(ge, "query_graphql", return_value=empty_pr),
            redirect_stdout(out_prs),
        ):
            self.assertEqual(ge.main(["prs", "nonexistent_xyz_bug", "--no-diff"]), 0)
        self.assertIn("No verified merged-PR evidence matched", out_prs.getvalue())

    def test_page2_backfill_cross_lane_dedup_and_partial_enrich_warning(self) -> None:
        pr_page1 = {
            "issueCount": 3,
            "pageInfo": {"hasNextPage": True, "endCursor": "CUR_PR_1"},
            "nodes": [
                {
                    "number": 101,
                    "title": "fix: low star repo pr",
                    "url": "https://github.com/low/repo/pull/101",
                    "merged": True,
                    "mergedAt": "2026-12-01T00:00:00Z",
                    "changedFiles": 1,
                    "additions": 5,
                    "deletions": 1,
                    "reactions": {"totalCount": 0},
                    "repository": {"nameWithOwner": "low/repo", "stargazerCount": 5},
                    "closingIssuesReferences": {"nodes": []},
                },
                {
                    "number": 200,
                    "title": "fix: prompt caching shared pr",
                    "url": "https://github.com/good/repo/pull/200",
                    "merged": True,
                    "mergedAt": "2026-12-02T00:00:00Z",
                    "changedFiles": 2,
                    "additions": 20,
                    "deletions": 2,
                    "reactions": {"totalCount": 1},
                    "repository": {"nameWithOwner": "good/repo", "stargazerCount": 500},
                    "closingIssuesReferences": {"nodes": []},
                },
            ],
        }
        pr_page2 = {
            "issueCount": 3,
            "pageInfo": {"hasNextPage": False, "endCursor": None},
            "nodes": [
                {
                    "number": 201,
                    "title": "feat: second page high star pr",
                    "url": "https://github.com/good/repo2/pull/201",
                    "merged": True,
                    "mergedAt": "2026-12-03T00:00:00Z",
                    "changedFiles": 3,
                    "additions": 30,
                    "deletions": 5,
                    "reactions": {"totalCount": 2},
                    "repository": {"nameWithOwner": "good/repo2", "stargazerCount": 800},
                    "closingIssuesReferences": {"nodes": []},
                }
            ],
        }
        issue_page1 = {
            "issueCount": 1,
            "pageInfo": {"hasNextPage": False, "endCursor": None},
            "nodes": [
                {
                    "number": 55,
                    "title": "Issue linked to shared PR #200",
                    "url": "https://github.com/good/repo/issues/55",
                    "stateReason": "COMPLETED",
                    "reactions": {"totalCount": 4},
                    "repository": {"nameWithOwner": "good/repo", "stargazerCount": 500},
                    "closedByPullRequestsReferences": {
                        "nodes": [
                            {
                                "number": 200,
                                "title": "fix: prompt caching shared pr",
                                "url": "https://github.com/good/repo/pull/200",
                                "merged": True,
                                "mergedAt": "2026-12-02T00:00:00Z",
                                "changedFiles": 2,
                                "additions": 20,
                                "deletions": 2,
                                "repository": {"nameWithOwner": "good/repo"},
                            }
                        ]
                    },
                }
            ],
        }

        def fake_query_graphql(graphql: str, search_query: str, limit: int, after: str | None = None):
            if "SearchMergedPRs" in graphql:
                return pr_page2 if after == "CUR_PR_1" else pr_page1
            return issue_page1

        def fake_pr_enrich(item: ge.EvidenceItem):
            if item.pr_number == 201:
                return {}, "PR enrich failed for good/repo2#201: timeout"
            return {"bodyText": "Proper PR summary text", "comments": {"nodes": []}, "reviews": {"nodes": []}}, None

        def fake_issue_enrich(item: ge.EvidenceItem):
            return {"bodyText": "Issue detail", "comments": {"nodes": []}}, None

        parser = ge.build_parser()
        args = parser.parse_args(["prs", "prompt caching", "--top", "2", "--no-diff"])
        with (
            mock.patch.object(ge, "query_graphql", side_effect=fake_query_graphql),
            mock.patch.object(ge, "_fetch_pr_enrichment", side_effect=fake_pr_enrich),
            mock.patch.object(ge, "_fetch_issue_enrichment", side_effect=fake_issue_enrich),
        ):
            meta, items = ge.search_evidence(args)

        self.assertEqual(len(items), 2)
        self.assertEqual(meta["stats"]["filtered_low_stars"], 1)
        by_num = {it.pr_number: it for it in items}
        # PR #200 matched both PR lane and Issue lane -> merged as "both" with linked issue #55
        self.assertEqual(by_num[200].source_kind, "both")
        self.assertEqual(by_num[200].linked_issues[0]["number"], 55)
        self.assertEqual(by_num[200].reactions, 4)
        # PR #201 came from page2 backfill (rank offset = 50)
        self.assertEqual(by_num[201].search_rank, 50)
        # Partial enrichment failure surfaced as warning without dropping item
        self.assertEqual(len(meta["warnings"]), 1)
        self.assertIn("good/repo2#201", meta["warnings"][0])


SCRIPT_PATH = Path(__file__).resolve().parent.parent / "gh_evidence.py"
_GLOBAL_CMD_ENV = os.environ.get("GH_EVIDENCE_GLOBAL_CMD", "").strip()
_SKILL_SHIM_ENV = os.environ.get("GH_EVIDENCE_SKILL_SHIM", "").strip()
GLOBAL_CMD_PATH = Path(_GLOBAL_CMD_ENV) if _GLOBAL_CMD_ENV else None
SKILL_SHIM_PATH = Path(_SKILL_SHIM_ENV) if _SKILL_SHIM_ENV else None


class TestCliAndJsonContract(unittest.TestCase):
    def test_repos_json_contract_fields(self) -> None:
        repo_page = {
            "repositoryCount": 1,
            "pageInfo": {"hasNextPage": False, "endCursor": None},
            "nodes": [
                {
                    "nameWithOwner": "owner/mcp-kit",
                    "url": "https://github.com/owner/mcp-kit",
                    "description": "Production MCP toolkit",
                    "owner": {"__typename": "Organization"},
                    "stargazerCount": 1200,
                    "forkCount": 80,
                    "isArchived": False,
                    "isFork": False,
                    "isEmpty": False,
                    "createdAt": "2026-01-10T00:00:00Z",
                    "pushedAt": "2026-12-01T00:00:00Z",
                    "primaryLanguage": {"name": "Python"},
                    "licenseInfo": {"spdxId": "MIT"},
                    "repositoryTopics": {"nodes": [{"topic": {"name": "mcp"}}]},
                }
            ],
        }

        def fake_enrich(item: ge.RepoItem) -> None:
            item.open_issues = 12
            item.open_prs = 4
            item.root_entries = ["src/", "pyproject.toml"]
            item.readme_excerpt = "Production MCP toolkit"
            item.latest_release = {"tag": "v1.2.0", "date": "2026-12-01", "summary": "Release notes"}
            item.recent_prs = [
                {
                    "number": "42",
                    "title": "feat: add stream support",
                    "url": "https://github.com/owner/mcp-kit/pull/42",
                    "merged_at": "2026-12-01",
                }
            ]

        out_buf = io.StringIO()
        with (
            mock.patch.object(ge.shutil, "which", return_value="gh"),
            mock.patch.object(ge, "query_graphql", return_value=repo_page),
            mock.patch.object(ge, "_fetch_repo_enrichment", side_effect=fake_enrich),
            redirect_stdout(out_buf),
        ):
            code = ge.main(["repos", "mcp", "--format", "json"])

        self.assertEqual(code, 0)
        payload = json.loads(out_buf.getvalue())
        self.assertEqual(set(payload.keys()), {"meta", "results"})
        self.assertEqual(payload["meta"]["mode"], "repos")
        for key in ("query", "org", "user", "lang", "sort", "min_stars", "max_stars", "since", "created_since", "elapsed_ms", "stats", "warnings", "search_query"):
            self.assertIn(key, payload["meta"])
        self.assertEqual(len(payload["results"]), 1)
        row = payload["results"][0]
        for key in (
            "repo",
            "url",
            "description",
            "stars",
            "forks",
            "owner_type",
            "open_issues",
            "open_prs",
            "language",
            "license",
            "created_at",
            "pushed_at",
            "topics",
            "score",
            "root_entries",
            "latest_release",
            "recent_prs",
            "activity_flag",
            "readme_excerpt",
        ):
            self.assertIn(key, row)
        self.assertEqual(row["repo"], "owner/mcp-kit")
        self.assertEqual(row["owner_type"], "Organization")
        self.assertEqual(row["open_issues"], 12)
        self.assertEqual(row["open_prs"], 4)
        self.assertEqual(row["root_entries"], ["src/", "pyproject.toml"])

    def test_prs_json_contract_fields(self) -> None:
        pr_page = {
            "issueCount": 1,
            "pageInfo": {"hasNextPage": False, "endCursor": None},
            "nodes": [
                {
                    "number": 77,
                    "title": "fix(cache): emit cachePoint on Bedrock",
                    "url": "https://github.com/owner/sdk/pull/77",
                    "merged": True,
                    "mergedAt": "2026-12-02T00:00:00Z",
                    "changedFiles": 1,
                    "additions": 10,
                    "deletions": 2,
                    "reactions": {"totalCount": 3},
                    "repository": {"nameWithOwner": "owner/sdk", "stargazerCount": 900},
                    "closingIssuesReferences": {"nodes": []},
                }
            ],
        }
        empty_issue_page = {"issueCount": 0, "pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}

        def fake_query(graphql: str, search_query: str, limit: int, after: str | None = None):
            return pr_page if "SearchMergedPRs" in graphql else empty_issue_page

        def fake_enrich_pr(item: ge.EvidenceItem):
            return {"bodyText": "Adds cachePoint support.", "comments": {"nodes": []}, "reviews": {"nodes": []}}, None

        def fake_enrich_diff(item: ge.EvidenceItem, max_diff_lines: int, query_terms=None):
            return [ge.DiffFile("src/bedrock.py", "modified", 10, 2, "@@ -1 +1 @@\n-old\n+new")], 0, None

        out_buf = io.StringIO()
        with (
            mock.patch.object(ge.shutil, "which", return_value="gh"),
            mock.patch.object(ge, "query_graphql", side_effect=fake_query),
            mock.patch.object(ge, "_fetch_pr_enrichment", side_effect=fake_enrich_pr),
            mock.patch.object(ge, "_fetch_diff_enrichment", side_effect=fake_enrich_diff),
            redirect_stdout(out_buf),
        ):
            code = ge.main(["prs", "--phrase", "prompt caching", "--format", "json"])

        self.assertEqual(code, 0)
        payload = json.loads(out_buf.getvalue())
        self.assertEqual(set(payload.keys()), {"meta", "results"})
        self.assertEqual(payload["meta"]["mode"], "prs")
        for key in ("query", "repo", "org", "kind", "sort", "min_stars", "since", "elapsed_ms", "stats", "warnings", "search_queries"):
            self.assertIn(key, payload["meta"])
        self.assertEqual(len(payload["results"]), 1)
        row = payload["results"][0]
        for key in (
            "repo",
            "stars",
            "source_kind",
            "pr",
            "reactions",
            "score",
            "summary",
            "linked_issues",
            "maintainer_verdicts",
            "diff_files",
            "skipped_noise_files",
        ):
            self.assertIn(key, row)
        for pr_key in ("number", "title", "url", "merged_at", "changed_files", "additions", "deletions"):
            self.assertIn(pr_key, row["pr"])
        self.assertEqual(row["diff_files"][0]["filename"], "src/bedrock.py")

    def test_cli_help_and_error_exit_codes(self) -> None:
        for args in (["--help"], ["repos", "--help"], ["prs", "--help"]):
            proc = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=f"args={args} stderr={proc.stderr}")
            self.assertIn("gh-evidence", proc.stdout)

        bad_sort = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "repos", "mcp", "--sort", "invalid_sort"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        self.assertEqual(bad_sort.returncode, 2)

        empty_query = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "repos"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        self.assertEqual(empty_query.returncode, 1)
        self.assertIn("Provide a search query", empty_query.stderr)

    def test_multi_token_positional_query_supported(self) -> None:
        parser = ge.build_parser()
        args_repos = parser.parse_args(["repos", "coding agent", "eval", "--top", "3"])
        self.assertEqual(ge._join_query(args_repos.query), "coding agent eval")
        args_prs = parser.parse_args(["prs", "mcp", "tool", "--repo", "pydantic/pydantic-ai"])
        self.assertEqual(ge._join_query(args_prs.query), "mcp tool")

    @unittest.skipUnless(
        GLOBAL_CMD_PATH is not None and GLOBAL_CMD_PATH.exists(),
        "Set GH_EVIDENCE_GLOBAL_CMD to run optional local wrapper smoke test",
    )
    def test_global_cmd_wrapper_smoke(self) -> None:
        assert GLOBAL_CMD_PATH is not None
        proc = subprocess.run(
            ["cmd", "/c", str(GLOBAL_CMD_PATH), "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertIn("repos", proc.stdout)
        self.assertIn("prs", proc.stdout)

    @unittest.skipUnless(
        SKILL_SHIM_PATH is not None and SKILL_SHIM_PATH.exists(),
        "Set GH_EVIDENCE_SKILL_SHIM to run optional local skill shim smoke test",
    )
    def test_skill_forwarding_shim_smoke(self) -> None:
        assert SKILL_SHIM_PATH is not None
        proc = subprocess.run(
            [sys.executable, str(SKILL_SHIM_PATH), "repos", "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertIn("--created-since", proc.stdout)

    def test_format_repos_markdown_uses_clickable_short_links(self) -> None:
        meta = {
            "query": "agent eval",
            "org": None,
            "min_stars": 100,
            "since": "2026-06-01",
            "created_since": None,
            "lang": "python",
            "elapsed_ms": 120,
            "stats": {
                "candidates": 5,
                "total_matches": 10,
                "filtered_lists_or_books": 0,
                "filtered_inactive_or_empty": 0,
            },
            "warnings": [],
        }
        item = ge.RepoItem(
            repo="NVIDIA/SkillEvaluator",
            url="https://github.com/NVIDIA/SkillEvaluator",
            description="Agent skill evaluation framework",
            stars=4916,
            forks=120,
            language="Python",
            license_id="Apache-2.0",
            created_at="2026-06-24",
            pushed_at="2026-12-09",
            topics=["agent", "eval"],
            score=95.0,
            recent_prs=[
                {
                    "number": 42,
                    "title": "Fix adapter timeout",
                    "url": "https://github.com/NVIDIA/SkillEvaluator/pull/42",
                    "merged_at": "2026-12-08",
                }
            ],
        )
        md = ge.format_repos_markdown(meta, [item])
        self.assertIn(
            "## 1. [NVIDIA/SkillEvaluator](https://github.com/NVIDIA/SkillEvaluator) (★4916 | ⑂120 | Python | Apache-2.0)",
            md,
        )
        self.assertIn("- **Created**: `2026-06-24` | **Last Push**: `2026-12-09`", md)
        self.assertNotIn("- **Repo**: https://", md)
        self.assertIn(
            "  - [#42](https://github.com/NVIDIA/SkillEvaluator/pull/42) (2026-12-08): Fix adapter timeout",
            md,
        )
        self.assertNotIn("Fix adapter timeout (https://", md)

    def test_repos_user_max_stars_and_validation(self) -> None:
        seen_queries: list[str] = []

        def fake_query_graphql(graphql: str, search_query: str, limit: int, after: str | None = None):
            seen_queries.append(search_query)
            return {"repositoryCount": 0, "pageInfo": {"hasNextPage": False}, "nodes": []}

        parser = ge.build_parser()
        with mock.patch.object(ge, "query_graphql", side_effect=fake_query_graphql):
            # --user allows empty query, strips leading @, defaults min_stars to 0
            args_user = parser.parse_args(["repos", "--user", "@oil-oil", "--sort", "stars"])
            meta_user, _ = ge.search_repos(args_user)
            self.assertEqual(meta_user["user"], "oil-oil")
            self.assertEqual(meta_user["min_stars"], 0)
            self.assertIn("user:oil-oil", meta_user["search_query"])
            self.assertNotIn("stars:>=", meta_user["search_query"])
            md_user = ge.format_repos_markdown(meta_user, [])
            self.assertIn("# GitHub Repo Analysis: `user:oil-oil` (user:oil-oil |", md_user)

            # --min-stars + --max-stars produces bounded range qualifier
            args_mid = parser.parse_args(
                ["repos", "topic:agent-skills", "--min-stars", "1000", "--max-stars", "8000", "--sort", "stars"]
            )
            meta_mid, _ = ge.search_repos(args_mid)
            self.assertIn("stars:1000..8000", meta_mid["search_query"])
            self.assertEqual(meta_mid["max_stars"], 8000)
            self.assertIn("global ★1000..8000", ge.format_repos_markdown(meta_mid, []))

            # --max-stars below default 100 auto-clamps default min_stars to 0
            args_low = parser.parse_args(["repos", "mcp", "--max-stars", "50"])
            meta_low, _ = ge.search_repos(args_low)
            self.assertEqual(meta_low["min_stars"], 0)
            self.assertIn("stars:0..50", meta_low["search_query"])

            # Invalid combinations raise ValueError
            with self.assertRaisesRegex(ValueError, "Cannot combine --user and --org"):
                ge.search_repos(parser.parse_args(["repos", "--user", "oil-oil", "--org", "openai"]))
            with self.assertRaisesRegex(ValueError, "cannot exceed --max-stars"):
                ge.search_repos(parser.parse_args(["repos", "mcp", "--min-stars", "5000", "--max-stars", "1000"]))
            with self.assertRaisesRegex(ValueError, "--max-stars must be >= 0"):
                ge.search_repos(parser.parse_args(["repos", "mcp", "--max-stars", "-1"]))

    def test_format_repos_markdown_renders_owner_type_and_open_load(self) -> None:
        meta = {
            "query": "topic:agent-skills",
            "org": None,
            "user": None,
            "min_stars": 1000,
            "max_stars": 8000,
            "since": "2026-06-01",
            "created_since": None,
            "lang": None,
            "elapsed_ms": 80,
            "stats": {
                "candidates": 2,
                "total_matches": 2,
                "filtered_lists_or_books": 0,
                "filtered_inactive_or_empty": 0,
            },
            "warnings": [],
        }
        items = [
            ge.RepoItem(
                repo="oil-oil/oil-ui",
                url="https://github.com/oil-oil/oil-ui",
                description="UI design skill",
                stars=4569,
                forks=269,
                language="Python",
                license_id="MIT",
                created_at="2026-09-30",
                pushed_at="2026-12-12",
                owner_type="User",
                open_issues=3,
                open_prs=0,
            ),
            ge.RepoItem(
                repo="NVIDIA/SkillEvaluator",
                url="https://github.com/NVIDIA/SkillEvaluator",
                description="Skill eval",
                stars=5000,
                forks=120,
                language="Python",
                license_id="Apache-2.0",
                created_at="2026-06-24",
                pushed_at="2026-12-09",
                owner_type="Organization",
                open_issues=14,
                open_prs=5,
            ),
        ]
        md = ge.format_repos_markdown(meta, items)
        self.assertIn("(global ★1000..8000 | pushed>=2026-06-01)", md)
        self.assertIn("## 1. [oil-oil/oil-ui](https://github.com/oil-oil/oil-ui) (★4569 | ⑂269 | User | Python | MIT)", md)
        self.assertIn("- **Created**: `2026-09-30` | **Last Push**: `2026-12-12` | **Open**: 3 issues / 0 PRs", md)
        self.assertIn("## 2. [NVIDIA/SkillEvaluator](https://github.com/NVIDIA/SkillEvaluator) (★5000 | ⑂120 | Org | Python | Apache-2.0)", md)
        self.assertIn("- **Created**: `2026-06-24` | **Last Push**: `2026-12-09` | **Open**: 14 issues / 5 PRs", md)

    def test_query_syntax_warnings_on_parenthesized_or_and_excess_or(self) -> None:
        # Clean queries and quoted literals produce zero warnings
        self.assertEqual(ge.detect_query_syntax_warnings("rag audit"), [])
        self.assertEqual(ge.detect_query_syntax_warnings('"(a OR b)" rag'), [])
        self.assertEqual(ge.detect_query_syntax_warnings("a OR b OR c"), [])

        # Parenthesized OR warns in both unit helper and search_repos/search_evidence output
        paren_warns = ge.detect_query_syntax_warnings("(llm OR rag) (scanner OR audit)")
        self.assertEqual(len(paren_warns), 1)
        self.assertIn("parenthesized OR", paren_warns[0])

        # >3 ungrouped ORs warns near GitHub's 5-operator limit
        excess_warns = ge.detect_query_syntax_warnings("a OR b OR c OR d OR e")
        self.assertEqual(len(excess_warns), 1)
        self.assertIn("4 OR operators", excess_warns[0])

        parser = ge.build_parser()
        empty_repo = {"repositoryCount": 0, "pageInfo": {"hasNextPage": False}, "nodes": []}
        with mock.patch.object(ge, "query_graphql", return_value=empty_repo):
            meta_r, _ = ge.search_repos(parser.parse_args(["repos", "(llm OR rag) (scanner OR audit)"]))
        self.assertTrue(any("parenthesized OR" in w for w in meta_r["warnings"]))
        self.assertIn("- **Warnings**:", ge.format_repos_markdown(meta_r, []))

        empty_pr = {"issueCount": 0, "pageInfo": {"hasNextPage": False}, "nodes": []}
        with mock.patch.object(ge, "query_graphql", return_value=empty_pr):
            meta_p, _ = ge.search_evidence(parser.parse_args(["prs", "(a OR b) (c OR d)", "--no-diff"]))
        self.assertTrue(any("parenthesized OR" in w for w in meta_p["warnings"]))


if __name__ == "__main__":
    unittest.main()
