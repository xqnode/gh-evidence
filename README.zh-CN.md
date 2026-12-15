# gh-evidence (`/gh-evidence`)

[English](README.md) | 简体中文

[![CI](https://github.com/xqnode/gh-evidence/actions/workflows/ci.yml/badge.svg)](https://github.com/xqnode/gh-evidence/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-22C55E?style=flat-square)](LICENSE)
[![Dependencies: 0 (stdlib)](https://img.shields.io/badge/dependencies-0%20%28stdlib%29-38BDF8?style=flat-square)](#独立-cli-用法)
[![Mode: Read-Only](https://img.shields.io/badge/mode-read--only-64748B?style=flat-square)](#工作原理)
[![Python: 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square)](#快速安装)

一个快速、零第三方依赖的 GitHub 工程搜索与证据分析 CLI 与 **Agent Skill**（`/gh-evidence`）。

与其依赖过时的模型训练记忆，或浪费 5–10 次工具调用拼凑零散的 `gh` / 网页搜索命令，`gh-evidence` 用单条只读命令为 AI 编程代理提供两种高信噪比、低 Token 消耗的模式：

1. **`repos` 模式（开源项目发现与横向对比）** — 检索活跃工程仓库（`fork:false archived:false`），自动过滤 `awesome-*` 清单、论文目录、文集（anthology）与纯教程/手册仓库，并发提取**根目录结构（优先展示 `pyproject.toml` / `package.json` 等构建清单）**、去噪后的 **README 摘要**、**最新 Release** 与**近期非机器人实质合并 PR**。
2. **`prs` 模式（已合并 PR 与 Issue 下钻）** — 仅保留**已合并 PR** 与通过 GraphQL（`closedByPullRequestsReferences`）验证由同仓合并 PR 关闭的 **Closed Issue**，自动对 `docs:` / `chore:` / 纯注释微小改动降权，并提取维护者评语与严格控长的**改动中心核心 diff 片段**。

## 快速安装

> 前置环境：支持 Agent Skills 的 AI 编程工具、**Python 3.10+**（仅用标准库，无需 `pip install`），以及已通过 `gh auth login` 登录鉴权的 [GitHub CLI (`gh`)](https://cli.github.com/)（可用 `gh auth status` 确认状态）。

### 方式 1：让 AI 助手自动安装（推荐）

直接复制下面这段话发给 Claude Code、Cursor、Codex CLI、Antigravity、Trae 或 WorkBuddy：

```text
请帮我安装 Agent Skill：https://github.com/xqnode/gh-evidence
然后告诉我怎么使用。
```

### 方式 2：一行命令安装

通过 [Agent Skills CLI](https://skills.sh) 全局安装（需本机已装 Node.js；去掉 `-g` 则仅对当前项目生效）：

```bash
npx skills add xqnode/gh-evidence -g
```

## 装完之后怎么用

### 1. 确认 `gh` 登录并触发

1. 先确认本机 GitHub CLI 已登录（运行 `gh auth status`；若未登录先执行 `gh auth login`）。本工具全程只读，不会改动任何本地或远端仓库。
2. 在对话窗口输入 `/gh-evidence` 加你的问题即可触发；如果当前客户端不支持 `/` 补全，直接发自然语言（例如「用 `gh-evidence` 对比 GitHub 上近半年活跃的 Python 浏览器 Agent 项目」）同样生效。
3. **确认安装生效**：AI 会直接调用 `gh_evidence.py`（或 `gh-evidence`），并在回复**第一行给出范围状态头**（含 `mode`、`scope`、`adopted/returned`、`candidates/total_matches` 及未覆盖面声明），随后列出可点击的 GitHub 短链接、Star 数、日期和真实目录/PR/Diff 证据，且单轮最多调用 2 次 CLI。如果返回 `0` 命中或 `gh` 未鉴权，会当场直报，绝不拿模型记忆充数。

### 2. 直接复制一条开场指令（按场景选）

**场景 A：开源项目选型与横向对比（自动走 `repos` 模式）**

```text
/gh-evidence 帮我在 GitHub 上横向对比近半年活跃的 Python 浏览器自动化 Agent 开源项目，列出核心目录结构和近期实质更新。
```

**场景 B：追踪近半年新冒头的热门项目（自动走 `repos --created-since`）**

```text
/gh-evidence 近半年 GitHub 上新创建的 Coding Agent 评测框架有哪些值得关注？剔除纯清单和文档仓。
```

**场景 C：单仓 Bug 修复与源码机制下钻（自动走 `prs --repo`）**

```text
/gh-evidence 查一下 pydantic/pydantic-ai 最近是怎么通过已合并 PR 修复 MCP 工具列表缓存或调用问题的，讲清核心 diff 机制。
```

**场景 D：跨仓机制实现横向对照（自动走 `prs --phrase`）**

```text
/gh-evidence 主流开源 Agent 框架在近期已合并 PR 里是怎么实现 prompt caching 的？横向对比不同仓库的具体改法。
```

> 提示：默认自动过滤 `awesome-*` 清单、书籍与教程仓；如果你就是想找课程或学习资料仓（例如「在 GitHub 找高星系统设计课程仓」），直接明说即可，Skill 会自动加 `--include-lists --sort stars` 放行。

### 3. 触发后的工作节奏（双模式自动分流）

| 运行模式 | 什么时候自动走它 | 你会收到什么 |
| :--- | :--- | :--- |
| **`repos` 模式** | 找开源项目、实用插件/工具、技术选型横向对比 | 自动将中文需求提炼为 2–4 个英文关键词（最多 2 轮 CLI 调用：高星基准 + 同义词/新项目补召回），滤掉清单、文集与空壳仓，返回可点击的 `[owner/repo]` 链接、Star 数、最近推送与 Release、根目录构建清单及近期实质合并 PR。 |
| **`prs` 模式** | 查开源库 Bug 修复、核对真实行为、跨仓对比机制实现 | 在单仓（`--repo`/`--org`）或跨仓中检索已合并 PR 与同仓 PR 关闭的 Issue，自动对 `docs:`/`chore:` 降权，返回精确 PR 编号与链接、关联 Issue、维护者评语及改动中心核心 `+/-` diff 片段。 |

> 遇到特别模糊的社区插件/工具查找时，Skill 最多额外跑 1 次 `search_web` 捞社区线索，再用 CLI 回 GitHub 核验；未经 GitHub 核验的网页线索会明确标为**未核验社区线索**。

## 真实实测输出示例

### 1. `repos` 模式 — Python Agentic RAG 项目横向选型（Top 5 耗时 `5.8s`，约 `~2.7k tokens`；加 `--no-readme` 约 `~2.1k`）

```bash
python gh_evidence.py repos "agentic rag" --lang Python --since 6m --top 5
```

实跑输出节选：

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

### 2. `prs` 模式 — 单仓 Bug 修复下钻（Top 5 耗时 `6.9s`，含 diff 约 `~4.1k tokens`）

```bash
python gh_evidence.py prs mcp tool --repo pydantic/pydantic-ai --top 5
```

实跑输出节选（源码优先于测试/生成文件，自动跳过前导 import/文档字符串，直接锚定核心 `+/-` 修复代码）：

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

## 为什么不用零散 `gh` 命令或网页搜索？

| 维度 | 零散 `gh` 命令 / 网页搜索循环 | 纯靠模型训练记忆 | `gh-evidence` (`/gh-evidence`) |
| :--- | :--- | :--- | :--- |
| **单轮工具调用数** | 5–10+ 次串行试错 | 0 | **最多 1–2 次**（Skill 硬上限） |
| **噪声过滤** | 充斥 `awesome-*`、未合并 PR、机器人回复、锁文件 | 不适用 | **内置去噪**：过滤清单/文集、未合并/重复 Issue、机器人与触发指令、锁文件，并对 `docs:`/`chore:` 降权 |
| **Diff 信息密度** | 原始 diff 极易撑爆上下文 | 容易幻觉 API 或给出过期方案 | **围绕真实 `+/-` 改动取窗口**，严格守住行数上限（默认每 PR `<= 30` 行） |
| **Token 消耗（Top 5）** | 常见 15k–40k+ tokens | 0（未验证） | **~2.0k–4.2k tokens**（`repos` ~2.7k / 加 `--no-readme` 约 ~2.1k；`prs` 含 diff ~4.0k） |
| **运行依赖** | 自定义脚本 / MCP 服务 | 无 | **零第三方依赖**（Python 3.10+ 标准库 + 已登录的 `gh` CLI） |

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

## 独立 CLI 用法

如果你希望不经过 AI 对话、单独运行或接入脚本，仅需 **Python 3.10+**（零第三方依赖）和已通过 `gh auth login` 鉴权的 `gh` CLI（**macOS / Linux 如无 `python` 命令请改用 `python3`**）。克隆本仓后在**本仓根目录**执行（若已通过方式 1/2 安装，也可替换为对应 skills 目录下的 `gh_evidence.py` 路径）：

```bash
# 1. 成熟活跃工程仓库（自动排除 awesome 清单 / 书籍 / 文集 / fork）
python gh_evidence.py repos "agent harness" --since 6m --top 5

# 2. 近半年新创建的热门项目（按星数排序）
python gh_evidence.py repos --phrase "coding agent" eval --created-since 6m --min-stars 50 --sort stars --top 5

# 3. 单仓已合并 PR 下钻（支持多词位置参数，无需额外套引号）
python gh_evidence.py prs mcp tool --repo pydantic/pydantic-ai --top 5

# 4. 跨仓机制实现横向对照（--phrase 跨 Windows cmd / PowerShell / Bash 安全转义）
python gh_evidence.py prs --phrase "prompt caching" --since 12m --top 5

# 5. 结构化 JSON 输出
python gh_evidence.py repos "mcp server" --lang Python --top 3 --format json
```

- **通用参数**：`--phrase`（精确短语，可重复）、`--org`、`--min-stars`（全局默认 `100`，指定 `--repo`/`--org` 自动归 `0`）、`--since`（支持 `YYYY-MM-DD` / `90d` / `6m` / `18m` / `2y`；`repos` 模式默认 `6m` 且支持传 `all` 取消时间窗）、`--top`（默认 `5`）、`--sort`、`--format md|json`。
- **`repos` 专属**：`--user`、`--max-stars`、`--created-since`、`--lang`（含空格语言名如 `"Jupyter Notebook"` 自动加引号）、`--candidates`（默认 `25`，最大 `40`）、`--include-lists`、`--no-readme`（跳过 README 拉取与输出，适合批量候选筛选）、`--sort relevance|stars|updated`（显式指定 `--sort` 时严格保留 GitHub 原排序；输出含 `User`/`Org` 归属类型、Open Issues/PRs 负载，并在最近更新的 20 条已合并 PR 中优先按合并时间倒序展示实质性 PR，维护类 PR 仅用于末尾补位）。
- **`prs` 专属**：`--repo`（支持 `owner/repo` 或完整 GitHub 仓库 URL）、`--kind all|pr|issue`（双路中单路超时自动降级保留另一路并告警）、`--match-in title-body|title|all`、`--sort auto|relevance|interactions|reactions|updated`、`--candidates`（全局双路默认 PR `50` / Issue `25` 以平衡耗时与召回，如需拉满 Issue 路可传 `--candidates 50`；单仓/组织默认 `20`）、`--max-diff-lines`（默认 `30`）、`--no-diff`。

> 向后兼容：省略 `repos`/`prs` 子命令时默认按 `prs` 模式执行。Windows 若希望全局直接输入 `gh-evidence`，可在 `PATH` 目录下新建 `gh-evidence.cmd`，内容为 `@echo off` 与 `python "<仓库路径>\gh_evidence.py" %*`。

### 测试与验收

运行零依赖离线单元测试套件（共 43 条用例：41 条离线单测覆盖源码优先 diff 排序、新增文件跳过前导 import 与预算守恒、GraphQL `Bot` 过滤与真实 `mergedAt` 排序、直推活跃度判定、双路单路降级、参数归一化与拼错保护、`--no-readme` / `--user` / `--max-stars`、补页去重、部分失败告警、CLI 退出码与 JSON 字段契约，另含 2 条环境变量控制的可选本机安装冒烟）：

```bash
python -m unittest discover -s tests -v
```

如需在安装 Skill 后验证路由准确度、单轮调用上限与 0 命中降级，见 [examples/eval-cases.md](examples/eval-cases.md)。

## 已知边界

- **未覆盖范围**：本工具只检索 GitHub 公开仓库、已合并 PR 与由 PR 关闭的 Issue，**不覆盖**未提 PR 的仓库内部源码细节、独立官方文档站、RFC/Discussions 与未合并 PR。
- **跨仓 PR 耗时与召回权衡**：GitHub Issue/PR Search API 不支持服务端仓库星数限定符（`stars:>=N`），跨仓搜索需在客户端过滤低星仓库；为将热门词全局耗时压在 ~8–12s（而非 ~15s+），全局双路默认将较慢的 `issue` 路（含 `closedByPullRequestsReferences`）收紧为每页 25 条，若优先追求最大 Issue 召回可显式加 `--candidates 50`。
- **字面检索特性**：GitHub Search 为字面匹配而非语义向量检索，建议将中文需求提炼为 2–4 个精准英文工程关键词，多词短语配合 `--phrase` 使用。

## 仓库结构

```text
gh-evidence/
├── SKILL.md                     # Agent Skill 主指令（支持 /gh-evidence）
├── gh_evidence.py               # 0 依赖双模式 GitHub 检索与取证 CLI
├── tests/
│   └── test_gh_evidence.py      # 离线单元测试套件（43 条用例：41 条离线 + 2 条可选冒烟）
├── examples/
│   └── eval-cases.md            # 安装后路由、调用上限与 0 命中降级验收用例
├── llms.txt                     # 面向 AI 检索与 RAG 的机器可读索引
├── README.md                    # English documentation
└── LICENSE                      # MIT
```

## 开源协议

[MIT](LICENSE)
