"""mergeward shared data contracts.

Human-owned file: modules import these types, never redefine them.
Pure data — no logic, no I/O, standard library only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Literal

ConflictKind = Literal["text", "structural", "lockfile", "semantic"]

LandStatus = Literal["landed", "conflict", "tests_failed", "main_moved", "error"]

AgentSource = Literal["hook", "trailer", "process", "branch_rule", "manual"]

EventKind = Literal[
    "conflict_found",
    "conflict_cleared",
    "land_ok",
    "land_tests_failed",
    "land_conflict",
    "main_moved",
    "tag",
]


@dataclass(frozen=True)
class Worktree:
    """One git worktree watched by mergeward (M1 list_worktrees)."""

    path: Path
    branch: str
    head: str
    slot: int | None = None


@dataclass(frozen=True)
class Conflict:
    """Pairwise conflict between agent branches a and b (M2/M3)."""

    a: str
    b: str
    paths: tuple[Path, ...]
    kind: ConflictKind


@dataclass(frozen=True)
class AgentGuess:
    """Which agent tool owns a worktree, and how we know (M6 identify)."""

    agent: str
    source: AgentSource
    confidence: float


@dataclass(frozen=True, kw_only=True)
class LandResult:
    """Outcome of `mergeward land <branch>` (M4)."""

    branch: str
    status: LandStatus
    candidate: str | None = None
    landed_commit: str | None = None
    log_tail: str = ""


@dataclass(frozen=True, kw_only=True)
class Config:
    """M1 load_config(); commands are argv tuples for subprocess."""

    fast_check: tuple[str, ...]
    full_test: tuple[str, ...]
    port_range: tuple[int, int]
    main_branch: str = "main"
    timeout_seconds: float = 600.0
    lockfile_rules: dict[str, tuple[str, ...]] = field(default_factory=dict)
    agent_branch_rules: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Snapshot:
    """Point-in-time state of a worktree (M2 snapshot); tree is a tree OID."""

    branch: str
    head: str
    tree: str
    taken_at: datetime
    dirty: bool = False


@dataclass(frozen=True, kw_only=True)
class MergeResult:
    """git merge-tree of a and b onto base (M2 merge_check)."""

    base: str
    a: str
    b: str
    clean: bool
    tree: str | None = None
    conflicts: tuple[Conflict, ...] = ()
    messages: tuple[str, ...] = ()


@dataclass(frozen=True, kw_only=True)
class Matrix:
    """All pairwise merge checks for one scan pass (M2 scan_all)."""

    base: str
    taken_at: datetime
    results: tuple[MergeResult, ...] = ()


@dataclass(frozen=True)
class Slot:
    """Test-run lease allocated by M5 allocate(wt); env_for maps it to env."""

    index: int
    port: int
    path: Path | None = None


@dataclass(frozen=True, kw_only=True)
class Event:
    """One hash-chained log record (M6 record/query); ts is UTC-aware."""

    seq: int
    ts: datetime
    agent: str | None = None
    source: AgentSource | None = None
    confidence: float = 0.0
    kind: EventKind
    branch: str
    head: str
    tree: str
    payload: dict = field(default_factory=dict)
    prev_hash: str
    hash: str
