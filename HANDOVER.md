# mergeward 交接手册

截至 2026-12-20，基于 `main` @ `c5ff398`（与 `origin/main` 一致）。
验证状态：`uv run pytest` 全绿，**49 passed**（约 5 秒）。

## 1. 项目是什么

mergeward 是一个本地、与 agent 工具无关的 merge gate：

- 监视并行 AI coding agent 的 git worktrees；
- 用 `git merge-tree` 尽早发现分支间冲突；
- 在临时 worktree 中试合并并跑测试，检查通过才让 main 前进；
- 每个事件按 agent 记入 hash 链式 SQLite 日志。

技术栈：Python 3.12 + uv，Typer/Rich、watchfiles、py-tree-sitter、
stdlib sqlite3、aiohttp（Unix socket）、psutil、pytest。
git 一律通过 `subprocess` 调用（不用 GitPython/pygit2）。

## 2. 模块进度一览

| 模块 | 职责 | 代码位置 | 状态 |
|---|---|---|---|
| M0 | 测试 fixtures（一次性 git 仓库） | `tests/fixtures/` | ✅ 完成，6 个场景 |
| M1 | worktree 发现 + 配置 I/O | `mergeward/repo.py` | ✅ 完成 |
| M2 | 冲突扫描（merge-tree 矩阵） | `mergeward/scan/` | ⬜ 空 `__init__.py` |
| M3 | 语义检查（tree-sitter） | `mergeward/semantic/` | ⬜ 空 |
| M4 | land（试合并 + 测试 + 推进 main） | `mergeward/land/` | ⬜ 空 |
| M5 | 测试槽位 + 端口/环境分配 | `mergeward/slots.py` | ⬜ 空文件 |
| M6 | SQLite 事件日志 + agent 识别 | `mergeward/store/` | ⬜ 空 |
| M7 | 通知 + hooks | `mergeward/notify/` | ⬜ 空 |
| M8 | daemon + Unix socket API | `mergeward/daemon/` | ⬜ 空 |
| M9 | CLI | `mergeward/cli.py` | ⬜ 仅 `app = typer.Typer(...)`，无命令 |
| M10 | Mac 菜单栏 app | `mac/` | ⬜ 仅 `.gitkeep` |

共享契约 `mergeward/models.py` 已由人类定稿（见 §4）。
`README.md` 目前只有标题；`pyproject.toml` 已配好全部依赖和
`mergeward = "mergeward.cli:app"` 入口。

### git 历史（有效提交）

```
c5ff398 Tell agents to commit their work          <- main / origin/main
4089044 Merge branch 'claude/m0-m1-2'
9e01568 Add M0 test fixtures and M1 repo/config module
cb8e7ef Add shared models
af1187d Add skeleton, pyproject and agent rules
```

分支：`claude/m0-m1-2` 已并入 main；`claude/models-draft` 停在初始
commit（空草稿）；`sepfivepencer/day0-skeleton` 停在骨架提交。
其余 `orca checkpoint` refs 是工具自动快照，可忽略。

## 3. 已完成部分的 API

### M0：`tests/fixtures`（`make_repo`, `EXPECTED`, `EXPECTED_SEMANTIC`）

```python
from tests.fixtures import make_repo, EXPECTED, EXPECTED_SEMANTIC
repo = make_repo("two_agents_same_file", tmp_path)
# 生成 tmp_path/<scenario>/repo（main 分支）
# 以及 tmp_path/<scenario>/worktrees/<branch-slug> linked worktrees
```

6 个场景（每个都是两个 agent 分支，提交带 `Agent:` trailer）：

| 场景 | 分支对 | 特点 |
|---|---|---|
| `clean` | claude/docs + codex/utils | 改不同文件，可干净合并 |
| `two_agents_same_file` | claude/greeting + codex/greeting | 同改 `app.py`，文本冲突 |
| `uncommitted_conflict` | claude/wip + codex/committed | 冲突改动**未提交**，留在工作区（`config.py`） |
| `structural` | claude/refactor + codex/feature | modify/delete（`legacy.py`）+ add/add（`shared_new.py`） |
| `semantic_param_change` | claude/signature + codex/caller | 文本干净但签名加了必填参数，调用方会挂（`a.py`/`b.py`） |
| `lockfile_conflict` | claude/deps-a + codex/deps-b | 双方改 `uv.lock` 同一 package 版本 |

`EXPECTED[scenario][(branch_a, branch_b)]` 给出 M2 应报出的冲突路径
（clean 和 semantic-only 为空 tuple）；`EXPECTED_SEMANTIC` 给出 M3
应报出的路径。写 M2/M3 测试时直接对照这两个 dict。

### M1：`mergeward/repo.py`

- `load_config(repo_root) -> Config`：读 `<repo_root>/mergeward.toml`，
  严格校验（必填 `fast_check`/`full_test`/`port_range`；命令必须是
  非空字符串列表；端口 1–65535；timeout 有限正数）。非法输入抛
  `ValueError`，缺文件抛 `FileNotFoundError`。
- `write_default_config(repo_root) -> Path`：用 `"x"` 模式写入默认
  配置，已存在则不覆盖。默认值内含 `uv run pytest` 检查命令、
  端口 5000–5099、`uv.lock -> uv lock` 规则、各 agent 的分支 glob。
- `list_worktrees(repo_root) -> list[Worktree]`：解析
  `git worktree list --porcelain`；跳过 bare；detached 时 `branch=""`；
  `slot` 恒为 `None`（由 M5 填）。

测试覆盖：`tests/fixtures/test_scenarios.py`（场景结构、trailer、
merge-tree 行为验证）、`tests/repo/test_repo.py`（配置 round-trip、
校验错误、detached/带空格路径/locked/bare worktree 等），共 49 个。

## 4. 共享契约 `mergeward/models.py`（人类专有，勿改）

全部为 frozen dataclass，模块只能 import，不得重定义：

- `Worktree(path, branch, head, slot)` — M1
- `Config(fast_check, full_test, port_range, main_branch="main",
  timeout_seconds=600, lockfile_rules, agent_branch_rules)` — M1
- `Snapshot(branch, head, tree, taken_at, dirty)` — M2 快照
- `MergeResult(base, a, b, clean, tree, conflicts, messages)` — M2 单次 merge-tree
- `Matrix(base, taken_at, results)` — M2 一轮全量两两检查
- `Conflict(a, b, paths, kind)`，`kind: text|structural|lockfile|semantic` — M2/M3
- `LandResult(branch, status, candidate, landed_commit, log_tail)`，
  `status: landed|conflict|tests_failed|main_moved|error` — M4
- `Slot(index, port, path)` — M5
- `AgentGuess(agent, source, confidence)`，
  `source: hook|trailer|process|branch_rule|manual` — M6
- `Event(seq, ts, agent, ..., kind, branch, head, tree, payload,
  prev_hash, hash)` — M6 hash 链日志，ts 为 UTC aware

需要新类型/字段：停下来，把提议的 dataclass 代码写进最终消息，由人类改。
`pyproject.toml`、`uv.lock`、`AGENTS.md`、`CLAUDE.md`、`README.md` 同理。

## 5. 建议的下一步顺序

1. **M2 scan**：对 fixtures 跑 `git merge-tree`，产出 `Matrix`；用
   `EXPECTED` 断言。注意 `uncommitted_conflict` 需要把工作区脏改动
   纳入（`Snapshot.dirty`），lockfile 冲突按 `Config.lockfile_rules`
   归类为 `kind="lockfile"`。
2. **M5 slots**：`allocate(wt)` 租约 + `env_for(slot)` 端口/路径环境变量，
   端口来自 `Config.port_range`。M4 依赖它。
3. **M6 store**：SQLite hash 链（`Event.prev_hash`/`hash`）+ identify
   （trailer、分支规则、进程等来源，产出 `AgentGuess`）。
4. **M4 land**：临时 worktree 试合并 → fast_check/full_test → 推进
   main；main 被他人推进时返回 `main_moved`。依赖 M2/M5/M6。
5. **M3 semantic**：tree-sitter 提取签名/调用，覆盖
   `semantic_param_change`（对照 `EXPECTED_SEMANTIC`）。
6. **M7 notify / M8 daemon / M9 CLI / M10 mac**：外围层，最后接上。

 Week 1 由人类用普通 `git merge` 合分支；M4 可用后（week 2 起）改用
 `mergeward land <branch>`。

## 6. 工作规则速查（详见 AGENTS.md）

- 只改自己模块的目录和自己模块的测试目录（见 §2 表格）。
- 开工前先看 worktree 里有没有 `.mergeward/inbox.md`（当前没有）。
- 先写基于 M0 fixtures 的测试，再写实现；完成标准是
  `uv run pytest` 全绿（包含别人的测试）。
- 同时最多 4 个写代码的 agent；其余只能调研/评审。
- 每个 commit message 末尾加 `Agent: <tool>` trailer（如 `Agent: qwen-code`）。
- 在自己的分支上小步提交；**永不** merge 进 main、push、改写历史。
- 结束前 `git status` 确认无未提交内容。

## 7. 环境与常用命令

```bash
uv sync            # 安装依赖（Python >= 3.12）
uv run pytest -q   # 全量测试（当前 49 passed）
uv run mergeward   # CLI 入口（目前只有空 Typer app，会打印 help）
```
