"""M0 throwaway git repository fixtures for mergeward tests."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path

Pair = tuple[str, str]

# Expected textual/structural conflicting paths per branch pair for M2
# (`git merge-tree`). Clean and semantic-only pairs map to an empty tuple.
EXPECTED: dict[str, dict[Pair, tuple[Path, ...]]] = {
    "clean": {
        ("claude/docs", "codex/utils"): (),
    },
    "two_agents_same_file": {
        ("claude/greeting", "codex/greeting"): (Path("app.py"),),
    },
    "uncommitted_conflict": {
        ("claude/wip", "codex/committed"): (Path("config.py"),),
    },
    "structural": {
        ("claude/refactor", "codex/feature"): (
            Path("legacy.py"),
            Path("shared_new.py"),
        ),
    },
    "semantic_param_change": {
        ("claude/signature", "codex/caller"): (),
    },
    "lockfile_conflict": {
        ("claude/deps-a", "codex/deps-b"): (Path("uv.lock"),),
    },
}

# Expected semantically conflicting paths per branch pair for M3.
EXPECTED_SEMANTIC: dict[str, dict[Pair, tuple[Path, ...]]] = {
    "semantic_param_change": {
        ("claude/signature", "codex/caller"): (Path("a.py"), Path("b.py")),
    },
}


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )


def _write_files(root: Path, files: dict[str, str]) -> None:
    for rel_path, content in files.items():
        target = root / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def _commit_all(cwd: Path, subject: str, agent: str) -> None:
    _git(cwd, "add", "-A")
    _git(cwd, "commit", "-m", f"{subject}\n\nAgent: {agent}")


def _init_repo(scenario_dir: Path, base_files: dict[str, str]) -> tuple[Path, Path]:
    repo = scenario_dir / "repo"
    worktrees = scenario_dir / "worktrees"
    repo.mkdir(parents=True)
    worktrees.mkdir()

    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Mergeward Test")
    _git(repo, "config", "user.email", "test@mergeward.local")
    _git(repo, "config", "commit.gpgsign", "false")

    _write_files(repo, base_files)
    _commit_all(repo, "Initial fixture commit", agent="human")
    return repo, worktrees


def _add_worktree(repo: Path, worktrees: Path, branch: str) -> Path:
    slug = branch.replace("/", "-")
    wt_path = worktrees / slug
    _git(repo, "worktree", "add", "-b", branch, str(wt_path), "main")
    return wt_path


def _agent_for_branch(branch: str) -> str:
    if branch.startswith("claude/"):
        return "claude-code"
    if branch.startswith("codex/"):
        return "codex"
    raise ValueError(f"Unexpected fixture branch prefix: {branch!r}")


def _build_clean(scenario_dir: Path) -> Path:
    repo, worktrees = _init_repo(
        scenario_dir,
        {
            "README.md": "# Demo\n\nBase readme.\n",
            "app.py": "def run() -> str:\n    return 'ok'\n",
            "utils.py": "def identity(x: int) -> int:\n    return x\n",
        },
    )

    claude_wt = _add_worktree(repo, worktrees, "claude/docs")
    _write_files(claude_wt, {"README.md": "# Demo\n\nUpdated docs by Claude.\n"})
    _commit_all(claude_wt, "Update README docs", agent=_agent_for_branch("claude/docs"))

    codex_wt = _add_worktree(repo, worktrees, "codex/utils")
    _write_files(
        codex_wt,
        {
            "utils.py": (
                "def identity(x: int) -> int:\n"
                "    return x\n\n\n"
                "def double(x: int) -> int:\n"
                "    return x * 2\n"
            )
        },
    )
    _commit_all(codex_wt, "Add double helper", agent=_agent_for_branch("codex/utils"))
    return repo


def _build_two_agents_same_file(scenario_dir: Path) -> Path:
    repo, worktrees = _init_repo(
        scenario_dir,
        {
            "app.py": (
                "def greet(name: str) -> str:\n"
                '    return f"Hello, {name}"\n'
            )
        },
    )

    claude_wt = _add_worktree(repo, worktrees, "claude/greeting")
    _write_files(
        claude_wt,
        {
            "app.py": (
                "def greet(name: str) -> str:\n"
                '    return f"Hi, {name}!"\n'
            )
        },
    )
    _commit_all(
        claude_wt,
        "Make greeting casual",
        agent=_agent_for_branch("claude/greeting"),
    )

    codex_wt = _add_worktree(repo, worktrees, "codex/greeting")
    _write_files(
        codex_wt,
        {
            "app.py": (
                "def greet(name: str) -> str:\n"
                '    return f"Welcome, {name}."\n'
            )
        },
    )
    _commit_all(
        codex_wt,
        "Make greeting formal",
        agent=_agent_for_branch("codex/greeting"),
    )
    return repo


def _build_uncommitted_conflict(scenario_dir: Path) -> Path:
    repo, worktrees = _init_repo(
        scenario_dir,
        {
            "config.py": "TIMEOUT = 30\nRETRIES = 3\n",
            "notes.md": "# Notes\n",
        },
    )

    claude_wt = _add_worktree(repo, worktrees, "claude/wip")
    _write_files(claude_wt, {"notes.md": "# Notes\n\nWork started.\n"})
    _commit_all(claude_wt, "Record work notes", agent=_agent_for_branch("claude/wip"))
    # Leave conflicting edit uncommitted in the working tree.
    _write_files(claude_wt, {"config.py": "TIMEOUT = 120\nRETRIES = 3\n"})

    codex_wt = _add_worktree(repo, worktrees, "codex/committed")
    _write_files(codex_wt, {"config.py": "TIMEOUT = 60\nRETRIES = 3\n"})
    _commit_all(
        codex_wt,
        "Increase timeout to 60",
        agent=_agent_for_branch("codex/committed"),
    )
    return repo


def _build_structural(scenario_dir: Path) -> Path:
    repo, worktrees = _init_repo(
        scenario_dir,
        {
            "README.md": "# Structural demo\n",
            "legacy.py": 'def old_helper() -> str:\n    return "legacy"\n',
        },
    )

    claude_wt = _add_worktree(repo, worktrees, "claude/refactor")
    _write_files(
        claude_wt,
        {
            "legacy.py": 'def old_helper() -> str:\n    return "legacy v2"\n',
            "shared_new.py": 'SOURCE = "claude"\n',
        },
    )
    _commit_all(
        claude_wt,
        "Update legacy helper and add shared module",
        agent=_agent_for_branch("claude/refactor"),
    )

    codex_wt = _add_worktree(repo, worktrees, "codex/feature")
    _git(codex_wt, "rm", "legacy.py")
    _write_files(codex_wt, {"shared_new.py": 'SOURCE = "codex"\n'})
    _commit_all(
        codex_wt,
        "Remove legacy helper and add shared module",
        agent=_agent_for_branch("codex/feature"),
    )
    return repo


def _build_semantic_param_change(scenario_dir: Path) -> Path:
    repo, worktrees = _init_repo(
        scenario_dir,
        {
            "a.py": (
                "def compute_price(amount: int, tax_rate: float) -> float:\n"
                "    return amount * (1.0 + tax_rate)\n"
            ),
            "b.py": (
                "from a import compute_price\n\n\n"
                "def checkout(amount: int) -> float:\n"
                "    return compute_price(amount, 0.1)\n"
            ),
        },
    )

    claude_wt = _add_worktree(repo, worktrees, "claude/signature")
    _write_files(
        claude_wt,
        {
            "a.py": (
                "def compute_price(amount: int, tax_rate: float, discount: float) -> float:\n"
                "    return amount * (1.0 + tax_rate) - discount\n"
            )
        },
    )
    _commit_all(
        claude_wt,
        "Require discount parameter in compute_price",
        agent=_agent_for_branch("claude/signature"),
    )

    codex_wt = _add_worktree(repo, worktrees, "codex/caller")
    _write_files(
        codex_wt,
        {
            "b.py": (
                "from a import compute_price\n\n\n"
                "def checkout(amount: int) -> float:\n"
                "    return compute_price(amount, 0.1)\n\n\n"
                "def invoice(amount: int) -> float:\n"
                "    return compute_price(amount, 0.2)\n"
            )
        },
    )
    _commit_all(
        codex_wt,
        "Add invoice caller using two-arg compute_price",
        agent=_agent_for_branch("codex/caller"),
    )
    return repo


def _build_lockfile_conflict(scenario_dir: Path) -> Path:
    base_lock = (
        "version = 1\n"
        "revision = 1\n\n"
        "[[package]]\n"
        'name = "demo"\n'
        'version = "0.1.0"\n\n'
        "[[package]]\n"
        'name = "example"\n'
        'version = "1.0.0"\n'
    )
    repo, worktrees = _init_repo(
        scenario_dir,
        {
            "pyproject.toml": (
                "[project]\n"
                'name = "demo"\n'
                'version = "0.1.0"\n'
                'dependencies = ["example>=1.0.0"]\n'
            ),
            "uv.lock": base_lock,
        },
    )

    claude_wt = _add_worktree(repo, worktrees, "claude/deps-a")
    _write_files(
        claude_wt,
        {
            "uv.lock": base_lock.replace("revision = 1", "revision = 2").replace(
                'version = "1.0.0"', 'version = "1.1.0"'
            )
        },
    )
    _commit_all(
        claude_wt,
        "Bump example lockfile entry to 1.1.0",
        agent=_agent_for_branch("claude/deps-a"),
    )

    codex_wt = _add_worktree(repo, worktrees, "codex/deps-b")
    _write_files(
        codex_wt,
        {
            "uv.lock": base_lock.replace("revision = 1", "revision = 2").replace(
                'version = "1.0.0"', 'version = "1.2.0"'
            )
        },
    )
    _commit_all(
        codex_wt,
        "Bump example lockfile entry to 1.2.0",
        agent=_agent_for_branch("codex/deps-b"),
    )
    return repo


_BUILDERS: dict[str, Callable[[Path], Path]] = {
    "clean": _build_clean,
    "two_agents_same_file": _build_two_agents_same_file,
    "uncommitted_conflict": _build_uncommitted_conflict,
    "structural": _build_structural,
    "semantic_param_change": _build_semantic_param_change,
    "lockfile_conflict": _build_lockfile_conflict,
}


def make_repo(scenario: str, root: Path) -> Path:
    """Build a throwaway git repository for ``scenario`` under ``root``.

    Creates ``root/<scenario>/repo`` on branch ``main`` and sibling linked
    worktrees under ``root/<scenario>/worktrees/`` for each agent branch.
    Returns the main repository path.
    """
    builder = _BUILDERS.get(scenario)
    if builder is None:
        known = ", ".join(sorted(_BUILDERS))
        raise ValueError(f"Unknown scenario {scenario!r}. Expected one of: {known}")

    scenario_dir = root / scenario
    scenario_dir.mkdir(parents=True, exist_ok=False)
    return builder(scenario_dir)


__all__ = ["EXPECTED", "EXPECTED_SEMANTIC", "make_repo"]
