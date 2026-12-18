# AGENTS.md — rules for every coding agent in this repo

mergeward is a local, agent-tool-agnostic merge gate. It watches the git
worktrees of parallel AI coding agents, finds conflicts early
(git merge-tree), tests a candidate merge in a temporary worktree, and
moves main forward only when the checks pass. Every event is recorded
per agent in a hash-chained SQLite log.

Stack: Python 3.12, uv, Typer + Rich, watchfiles, py-tree-sitter,
stdlib sqlite3, aiohttp on a Unix socket, psutil, pytest.
Call git through subprocess (not GitPython or pygit2).

## 1. Edit only your own directory

| Module | You may edit | Your tests go in |
|---|---|---|
| M0 fixtures | tests/fixtures/ | tests/fixtures/ |
| M1 repo + config | mergeward/repo.py | tests/repo/ |
| M2 conflict scan | mergeward/scan/ | tests/scan/ |
| M3 semantic check | mergeward/semantic/ | tests/semantic/ |
| M4 land | mergeward/land/ | tests/land/ |
| M5 slots + env | mergeward/slots.py | tests/slots/ |
| M6 store + identify | mergeward/store/ | tests/store/ |
| M7 notify + hooks | mergeward/notify/ | tests/notify/ |
| M8 daemon + API | mergeward/daemon/ | tests/daemon/ |
| M9 CLI | mergeward/cli.py | tests/cli/ |
| M10 Mac menu bar app | mac/ | mac/ |

Your task prompt names your module. Do not edit any other path.

## 2. models.py belongs to the human

mergeward/models.py is the shared contract. Only the human edits it.
Import its dataclasses; never redefine them in your module.
If you need a new type or field: stop, and put the exact proposed
dataclass code in your final message. Do not edit models.py yourself.

The same goes for pyproject.toml, uv.lock, AGENTS.md, CLAUDE.md and
README.md: if you need a new dependency, ask in your final message.

## 3. At most 4 coding agents at once

Other agents only research or review; they do not commit code.

## 4. Tests first, on M0 fixtures

Write tests that use the repos built by tests/fixtures (make_repo)
before the code. Your work is done only when `uv run pytest` is green,
including everyone else's tests.

## 5. Every commit has an Agent trailer

End every commit message with a trailer line naming the agent tool:

    Agent: claude-code

(or codex, cursor-agent, opencode, qwen ... ). Keep any
Co-Authored-By line your tool adds.

## 6. How code reaches main

Week 1: the human merges your branch with plain `git merge`.
From week 2 (once M4 works): the human runs `mergeward land <branch>`.
Never merge into main, push main, or rewrite another branch yourself.

## Before you start

If .mergeward/inbox.md exists in your worktree, read it first.
It lists conflicts with other agents and what to do.

Committing

\- When your task's tests pass, commit your work on your own branch:

  git add -A && git commit, with the message ending in "Agent: &lt;your tool name&gt;".

\- For larger tasks, commit in small steps as each part passes.

\- Never merge into main, never push, never rewrite history.

\- Before you finish, run `git status` and make sure nothing is left uncommitted.
