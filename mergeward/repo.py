"""M1 repository worktree discovery and configuration I/O."""

from __future__ import annotations

import math
import subprocess
import tomllib
from pathlib import Path
from typing import Any

from mergeward.models import Config, Worktree

CONFIG_FILENAME = "mergeward.toml"

_DEFAULT_CONFIG_TOML = """\
# mergeward configuration
main_branch = "main"
fast_check = ["uv", "run", "pytest", "-q", "-x"]
full_test = ["uv", "run", "pytest", "-q"]
timeout_seconds = 600.0
port_range = [5000, 5099]

[lockfile_rules]
"uv.lock" = ["uv", "lock"]

[agent_branch_rules]
"claude/*" = "claude-code"
"codex/*" = "codex"
"cursor/*" = "cursor-agent"
"opencode/*" = "opencode"
"qwen/*" = "qwen"
"""


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _require_non_empty_str(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _require_command(value: Any, field: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{field} must be a non-empty list of strings")
    result: list[str] = []
    for idx, item in enumerate(value):
        result.append(_require_non_empty_str(item, f"{field}[{idx}]"))
    return tuple(result)


def _require_port_range(value: Any) -> tuple[int, int]:
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError("port_range must be a two-element list of integers")
    start, end = value
    if not (_is_int(start) and _is_int(end)):
        raise ValueError("port_range entries must be integers")
    if start < 1 or end > 65535 or start > end:
        raise ValueError("port_range must satisfy 1 <= start <= end <= 65535")
    return (start, end)


def _require_timeout(value: Any) -> float:
    if not ((isinstance(value, (int, float))) and not isinstance(value, bool)):
        raise ValueError("timeout_seconds must be a positive number")
    timeout = float(value)
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout_seconds must be a finite positive number")
    return timeout


def _require_lockfile_rules(value: Any) -> dict[str, tuple[str, ...]]:
    if not isinstance(value, dict):
        raise ValueError("lockfile_rules must be a table mapping path to command list")
    rules: dict[str, tuple[str, ...]] = {}
    for key, cmd in value.items():
        if not isinstance(key, str) or not key:
            raise ValueError("lockfile_rules keys must be non-empty strings")
        rules[key] = _require_command(cmd, f"lockfile_rules[{key!r}]")
    return rules


def _require_agent_branch_rules(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        raise ValueError("agent_branch_rules must be a table mapping glob to agent name")
    rules: dict[str, str] = {}
    for pattern, agent in value.items():
        if not isinstance(pattern, str) or not pattern:
            raise ValueError("agent_branch_rules keys must be non-empty strings")
        rules[pattern] = _require_non_empty_str(agent, f"agent_branch_rules[{pattern!r}]")
    return rules


def load_config(repo_root: Path) -> Config:
    """Read and validate ``<repo_root>/mergeward.toml`` into a ``Config``."""
    config_path = repo_root / CONFIG_FILENAME
    with config_path.open("rb") as fh:
        data = tomllib.load(fh)

    for required in ("fast_check", "full_test", "port_range"):
        if required not in data:
            raise ValueError(f"Missing required config field: {required}")

    kwargs: dict[str, Any] = {
        "fast_check": _require_command(data["fast_check"], "fast_check"),
        "full_test": _require_command(data["full_test"], "full_test"),
        "port_range": _require_port_range(data["port_range"]),
    }
    if "main_branch" in data:
        kwargs["main_branch"] = _require_non_empty_str(data["main_branch"], "main_branch")
    if "timeout_seconds" in data:
        kwargs["timeout_seconds"] = _require_timeout(data["timeout_seconds"])
    if "lockfile_rules" in data:
        kwargs["lockfile_rules"] = _require_lockfile_rules(data["lockfile_rules"])
    if "agent_branch_rules" in data:
        kwargs["agent_branch_rules"] = _require_agent_branch_rules(data["agent_branch_rules"])

    return Config(**kwargs)


def write_default_config(repo_root: Path) -> Path:
    """Write a default ``mergeward.toml`` under ``repo_root`` if none exists.

    Leaves any existing config file untouched and returns its path.
    """
    config_path = repo_root / CONFIG_FILENAME
    try:
        with config_path.open("x", encoding="utf-8") as fh:
            fh.write(_DEFAULT_CONFIG_TOML)
    except FileExistsError:
        pass
    return config_path


def _parse_worktree_stanza(lines: list[str]) -> Worktree | None:
    path: Path | None = None
    head: str | None = None
    branch = ""
    bare = False

    for line in lines:
        if line.startswith("worktree "):
            path = Path(line.removeprefix("worktree "))
        elif line.startswith("HEAD "):
            head = line.removeprefix("HEAD ")
        elif line.startswith("branch "):
            ref = line.removeprefix("branch ")
            branch = ref.removeprefix("refs/heads/")
        elif line == "bare":
            bare = True
        # "detached", "locked ...", "prunable ..." need no extra fields.

    if bare:
        return None
    if path is None or head is None:
        raise ValueError(f"Incomplete git worktree stanza: {lines!r}")
    return Worktree(path=path, branch=branch, head=head, slot=None)


def list_worktrees(repo_root: Path) -> list[Worktree]:
    """Return all non-bare git worktrees for ``repo_root``.

    Parses ``git worktree list --porcelain`` via subprocess. Detached worktrees
    report ``branch=""`` and ``slot`` is left as ``None``.
    """
    proc = subprocess.run(
        ["git", "worktree", "list", "--porcelain"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=True,
    )

    worktrees: list[Worktree] = []
    stanza: list[str] = []
    for line in proc.stdout.splitlines():
        if not line:
            if stanza:
                wt = _parse_worktree_stanza(stanza)
                if wt is not None:
                    worktrees.append(wt)
                stanza = []
            continue
        stanza.append(line)

    if stanza:
        wt = _parse_worktree_stanza(stanza)
        if wt is not None:
            worktrees.append(wt)

    return worktrees
