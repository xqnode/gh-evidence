# gh-evidence (`/gh-evidence`)

[English](README.md) | 简体中文

[![CI](https://github.com/xqnode/gh-evidence/actions/workflows/ci.yml/badge.svg)](https://github.com/xqnode/gh-evidence/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-22C55E?style=flat-square)](LICENSE)
[![Dependencies: 0 (stdlib)](https://img.shields.io/badge/dependencies-0%20%28stdlib%29-38BDF8?style=flat-square)](#环境要求)
[![Mode: Read-Only](https://img.shields.io/badge/mode-read--only-64748B?style=flat-square)](#工作原理)
[![Python: 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square)](#环境要求)

一个快速、零第三方依赖的 GitHub 工程搜索与证据分析 CLI 与 **Agent Skill**（`/gh-evidence`）。

与其依赖过时的模型训练记忆，或浪费 5–10 次工具调用拼凑零散的 `gh` / 网页搜索命令，`gh-evidence` 用单条只读命令为 AI 编程代理提供两种高信噪比、低 Token 消耗的模式：

1. **`repos` 模式（开源项目发现与横向对比）** — 检索活跃工程仓库（`fork:false archived:false`），自动过滤 `awesome-*` 清单、论文目录、文集（anthology）与纯教程/手册仓库，并发提取**根目录结构（优先展示 `pyproject.toml` / `package.json` 等构建清单）**、去噪后的 **README 摘要**、**最新 Release** 与**近期非机器人实质合并 PR**。
2. **`prs` 模式（已合并 PR 与 Issue 下钻）** — 仅保留**已合并 PR** 与通过 GraphQL（`closedByPullRequestsReferences`）验证由同仓合并 PR 关闭的 **Closed Issue**，自动对 `docs:` / `chore:` / 纯注释微小改动降权，并提取维护者评语与严格控长的**改动中心核心 diff 片段**。

## 为什么做这个工具

| 维度 | 零散 `gh` 命令 / 网页搜索循环 | 纯靠模型训练记忆 | `gh-evidence` (`/gh-evidence`) |
| :--- | :--- | :--- | :--- |
| **单轮工具调用数** | 5–10+ 次串行试错 | 0 | **最多 1–2 次**（Skill 硬上限） |
| **噪声过滤** | 充斥 `awesome-*`、未合并 PR、机器人回复、锁文件 | 不适用 | **内置去噪**：过滤清单/文集、未合并/重复 Issue、机器人与触发指令、锁文件，并对 `docs:`/`chore:` 降权 |
| **Diff 信息密度** | 原始 diff 极易撑爆上下文 | 容易幻觉 API 或给出过期方案 | **围绕真实 `+/-` 改动取窗口**，严格守住行数上限（默认每 PR `<= 30` 行） |
| **Token 消耗（Top 5）** | 常见 15k–40k+ tokens | 0（未验证） | **~2.5k–3.5k tokens**（紧凑 Markdown 或 JSON） |
| **运行依赖** | 自定义脚本 / MCP 服务 | 无 | **零第三方依赖**（Python 3.10+ 标准库 + 已登录的 `gh` CLI） |

## 环境要求

- Python 3.10+（仅用标准库，无需 `pip install`）
- 已通过 `gh auth login` 鉴权的 [GitHub CLI (`gh`)](https://cli.github.com/)

## 快速安装

### 方式 1：让 AI 助手自动安装（推荐）

直接复制下面这段话发给 Claude Code、Cursor、Codex CLI、Antigravity、Trae 或 WorkBuddy，让 AI 自动匹配当前客户端目录并完成安装：

```text
请帮我安装 Agent Skill：https://github.com/xqnode/gh-evidence
优先使用 `npx skills add xqnode/gh-evidence -g`；若无 Node.js 或执行受阻，请将仓库直接克隆到你当前客户端对应的 skills 目录下的 `gh-evidence` 文件夹（确保保留 `SKILL.md` 和 `gh_evidence.py`），不要在当前项目内留下无关文件。安装完成后确认 `SKILL.md` 与 `gh_evidence.py` 已就位，顺带检查 `gh auth status` 是否已登录，并告诉我当前工具的触发方式。
```

### 方式 2：一行命令安装为 Agent Skill

通过 [Agent Skills CLI](https://skills.sh) 一键安装为 Agent Skill：

```bash
npx skills add xqnode/gh-evidence
```

需要全局生效可追加 `-g`（`npx skills add xqnode/gh-evidence -g`）。

### 方式 3：手动克隆或独立 CLI 运行

手动克隆到对应宿主的全局 skills 目录：

```bash
# 通用全局 skills 目录（Codex CLI / Antigravity / DeepSeek Harness）
git clone https://github.com/xqnode/gh-evidence.git ~/.agents/skills/gh-evidence

# Claude Code（自动扫描 ~/.claude/skills）
git clone https://github.com/xqnode/gh-evidence.git ~/.claude/skills/gh-evidence
```

也可以作为独立命令行直接运行：

```bash
python gh_evidence.py repos "browser agent" --lang Python --since 6m --top 5
```

> **Windows 全局命令提示**：可在 `PATH` 目录下新建 `gh-evidence.cmd`：
> ```bat
> @echo off
> python "<仓库路径>\gh_evidence.py" %*
> ```

## 真实实测输出示例

### 1. `repos` 模式 — Python 浏览器自动化 Agent 横向选型（Top 5 耗时 `5.87s`，约 `~2,696 tokens`）

```bash
gh-evidence repos "browser agent" --lang Python --since 6m --top 5
```

实跑输出节选：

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

### 2. `prs` 模式 — 单仓 Bug 修复下钻（Top 5 耗时 `8.65s`，约 `~3.0k tokens`）

```bash
gh-evidence prs mcp tool --repo pydantic/pydantic-ai --top 5
```

实跑输出节选（自动跳过无关前导行，直接锚定核心 `+/-` 修复代码）：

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

## 工作原理

```mermaid
flowchart TD
    U["用户提问或调用 /gh-evidence"] --> R{"双模式路由"}
    R -- "项目发现 / 横向选型" --> M1["repos 模式: GraphQL 仓库检索"]
    M1 --> F1["过滤 fork / archived / awesome 清单 / 书籍与文集"]
    F1 --> E1["并发提取: 根目录清单、README 摘要、Release、近期实质 PR"]
    R -- "排障 / 库行为 / 机制实现" --> M2["prs 模式: PR + Issue 双通道 GraphQL 检索"]
    M2 --> F2["核验已合并 PR 与同仓 PR 关闭的 Issue + 星标过滤 + docs/chore 降权"]
    F2 --> E2["有界并发补全: PR 摘要、维护者评语、改动中心 diff 窗口"]
    E1 --> O["紧凑 Markdown 或 JSON 输出 + 显式降级与未覆盖面声明"]
    E2 --> O
```

## 常用命令与核心参数

```bash
# 1. 成熟活跃工程仓库（自动排除 awesome 清单 / 书籍 / 文集 / fork）
gh-evidence repos "agent harness" --since 6m --top 5

# 2. 近半年新创建的热门项目（按星数排序）
gh-evidence repos --phrase "coding agent" eval --created-since 6m --min-stars 50 --sort stars --top 5

# 3. 单仓已合并 PR 下钻（支持多词位置参数，无需额外套引号）
gh-evidence prs mcp tool --repo pydantic/pydantic-ai --top 5

# 4. 跨仓机制实现横向对照（--phrase 跨 Windows cmd / PowerShell / Bash 安全转义）
gh-evidence prs --phrase "prompt caching" --since 12m --top 5

# 5. 结构化 JSON 输出
gh-evidence repos "mcp server" --lang Python --top 3 --format json
```

- **通用参数**：`--phrase`（精确短语，可重复）、`--org`、`--min-stars`（全局默认 `100`，指定 `--repo`/`--org` 自动归 `0`）、`--since`（支持 `YYYY-MM-DD` / `90d` / `6m` / `18m` / `all`）、`--top`（默认 `5`）、`--sort`、`--format md|json`。
- **`repos` 专属**：`--created-since`、`--lang`、`--include-lists`、`--sort relevance|stars|updated`（显式指定 `--sort` 时严格保留 GitHub 原排序）。
- **`prs` 专属**：`--repo`、`--kind all|pr|issue`、`--match-in title-body|title|all`、`--candidates`（全局双路默认 PR `50` / Issue `25` 以平衡耗时与召回，如需拉满 Issue 路可传 `--candidates 50`）、`--max-diff-lines`（默认 `30`）、`--no-diff`。

> 向后兼容：省略 `repos`/`prs` 子命令时默认按 `prs` 模式执行。

## 测试与验收

运行零依赖离线单元测试套件（26 条用例，覆盖 diff 截断与预算守恒、评分降权、文集过滤、补页去重、部分失败降级、CLI 退出码与 JSON 字段契约）：

```bash
python -m unittest discover -s tests -v
```

如需在安装 Skill 后验证路由准确度、单轮调用上限与 0 命中降级，见 [examples/eval-cases.md](examples/eval-cases.md)。

## 已知边界

- **未覆盖范围**：本工具只检索 GitHub 公开仓库、已合并 PR 与由 PR 关闭的 Issue，**不覆盖**未提 PR 的仓库内部源码细节、独立官方文档站、RFC/Discussions 与未合并 PR。
- **跨仓 PR 耗时与召回权衡**：GitHub Issue/PR Search API 不支持服务端仓库星数限定符（`stars:>=N`），跨仓搜索需在客户端过滤低星仓库；为将热门词全局耗时压在 ~8–12s（而非 ~15s+），全局双路默认将较慢的 `issue` 路（含 `closedByPullRequestsReferences`）收紧为每页 25 条，若优先追求最大 Issue 召回可显式加 `--candidates 50`。
- **字面检索特性**：GitHub Search 为字面匹配而非语义向量检索，建议将中文需求提炼为 2–4 个精准英文工程关键词，多词短语配合 `--phrase` 使用。

## 开源协议

[MIT](./LICENSE)
