"""Tests for M0 fixture repository builder and scenarios."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.fixtures import EXPECTED, EXPECTED_SEMANTIC, make_repo

REQUIRED_SCENARIOS = {
    "clean",
    "two_agents_same_file",
    "uncommitted_conflict",
    "structural",
    "semantic_param_change",
    "lockfile_conflict",
}


def _git(cwd: Path, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )


def _merge_tree_conflicts(repo: Path, a: str, b: str, *, merge_base: str | None = None) -> tuple[int, str, set[Path]]:
    cmd = ["git", "merge-tree", "--write-tree", "--name-only"]
    if merge_base is not None:
        cmd.extend(["--merge-base", merge_base])
    cmd.extend([a, b])
    proc = subprocess.run(cmd, cwd=repo, capture_output=True, text=True)
    lines = [line for line in proc.stdout.splitlines() if line]
    if proc.returncode == 0:
        return 0, proc.stdout, set()
    # First line is the tree OID; subsequent lines up to the first blank line
    # are the conflicting file paths.
    paths: set[Path] = set()
    for line in proc.stdout.splitlines()[1:]:
        if not line:
            break
        paths.add(Path(line))
    return proc.returncode, proc.stdout, paths


def _worktree_map(repo: Path) -> dict[str, Path]:
    proc = _git(repo, "worktree", "list", "--porcelain")
    mapping: dict[str, Path] = {}
    current_path: Path | None = None
    for line in proc.stdout.splitlines():
        if line.startswith("worktree "):
            current_path = Path(line.removeprefix("worktree "))
        elif line.startswith("branch refs/heads/") and current_path is not None:
            mapping[line.removeprefix("branch refs/heads/")] = current_path
    return mapping


def _snapshot_tree(worktree: Path, tmp_path: Path) -> str:
    env = os.environ.copy()
    index_file = tmp_path / "snapshot.index"
    if index_file.exists():
        index_file.unlink()
    env["GIT_INDEX_FILE"] = str(index_file)
    _git(worktree, "read-tree", "HEAD", env=env)
    _git(worktree, "add", "-A", env=env)
    tree = _git(worktree, "write-tree", env=env).stdout.strip()
    return tree


def _agent_trailer(repo: Path, commit: str) -> str:
    out = _git(repo, "log", "-1", "--format=%(trailers:key=Agent,valueonly)", commit).stdout
    return out.strip()


def test_required_scenarios_exported() -> None:
    assert REQUIRED_SCENARIOS.issubset(EXPECTED.keys())
    assert len(EXPECTED) >= 6


@pytest.mark.parametrize("scenario", sorted(REQUIRED_SCENARIOS))
def test_scenario_structure_and_trailers(scenario: str, tmp_path: Path) -> None:
    repo = make_repo(scenario, tmp_path)

    assert repo.is_dir()
    assert repo.resolve().is_relative_to(tmp_path.resolve())

    # Local git identity is configured.
    assert _git(repo, "config", "--local", "user.name").stdout.strip()
    assert _git(repo, "config", "--local", "user.email").stdout.strip()

    wt_map = _worktree_map(repo)
    assert "main" in wt_map
    assert wt_map["main"].resolve() == repo.resolve()

    claude_branches = [b for b in wt_map if b.startswith("claude/")]
    codex_branches = [b for b in wt_map if b.startswith("codex/")]
    assert claude_branches
    assert codex_branches

    for branch, wt_path in wt_map.items():
        assert wt_path.is_dir()
        assert wt_path.resolve().is_relative_to(tmp_path.resolve())
        if branch == "main":
            continue
        expected_agent = "claude-code" if branch.startswith("claude/") else "codex"
        commits = _git(repo, "rev-list", f"main..{branch}").stdout.splitlines()
        assert commits, f"Expected at least one commit on {branch}"
        for commit in commits:
            assert _agent_trailer(repo, commit) == expected_agent


def test_make_repo_error_handling(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        make_repo("does_not_exist", tmp_path)

    make_repo("clean", tmp_path)
    with pytest.raises(FileExistsError):
        make_repo("clean", tmp_path)


def test_clean_scenario_merges_cleanly(tmp_path: Path) -> None:
    repo = make_repo("clean", tmp_path)
    pairs = EXPECTED["clean"]
    assert pairs
    for (a, b), expected_paths in pairs.items():
        assert expected_paths == ()
        rc, _, paths = _merge_tree_conflicts(repo, a, b)
        assert rc == 0
        assert paths == set()


def test_two_agents_same_file_conflicts(tmp_path: Path) -> None:
    repo = make_repo("two_agents_same_file", tmp_path)
    (pair, expected_paths), = EXPECTED["two_agents_same_file"].items()
    rc, _, paths = _merge_tree_conflicts(repo, pair[0], pair[1])
    assert rc != 0
    assert paths == set(expected_paths)
    assert paths == {Path("app.py")}


def test_uncommitted_conflict_only_conflicts_with_working_tree(tmp_path: Path) -> None:
    repo = make_repo("uncommitted_conflict", tmp_path)
    wt_map = _worktree_map(repo)
    (pair, expected_paths), = EXPECTED["uncommitted_conflict"].items()
    a, b = pair

    # Committed tips merge cleanly.
    rc_committed, _, paths_committed = _merge_tree_conflicts(repo, a, b)
    assert rc_committed == 0
    assert paths_committed == set()

    # Exactly the dirty worktree has uncommitted edits.
    dirty_branches = [
        branch
        for branch in pair
        if _git(wt_map[branch], "status", "--porcelain").stdout.strip()
    ]
    assert dirty_branches == [a]

    # Snapshotting the dirty worktree triggers the expected conflict.
    base = _git(repo, "rev-parse", "main").stdout.strip()
    tree_a = _snapshot_tree(wt_map[a], tmp_path)
    rc_dirty, _, paths_dirty = _merge_tree_conflicts(repo, tree_a, b, merge_base=base)
    assert rc_dirty != 0
    assert paths_dirty == set(expected_paths)
    assert paths_dirty == {Path("config.py")}


def test_structural_has_modify_delete_and_add_add(tmp_path: Path) -> None:
    repo = make_repo("structural", tmp_path)
    (pair, expected_paths), = EXPECTED["structural"].items()
    rc, out, paths = _merge_tree_conflicts(repo, pair[0], pair[1])
    assert rc != 0
    assert paths == set(expected_paths)
    assert paths == {Path("legacy.py"), Path("shared_new.py")}
    assert "modify/delete" in out
    assert "add/add" in out


def test_semantic_param_change_is_text_clean_but_breaks_call(tmp_path: Path) -> None:
    repo = make_repo("semantic_param_change", tmp_path)
    (pair, expected_paths), = EXPECTED["semantic_param_change"].items()
    a, b = pair

    # No textual merge conflict.
    assert expected_paths == ()
    rc, _, paths = _merge_tree_conflicts(repo, a, b)
    assert rc == 0
    assert paths == set()

    # Semantic pair metadata points at a.py and b.py.
    assert EXPECTED_SEMANTIC["semantic_param_change"][pair] == (Path("a.py"), Path("b.py"))

    # Both branches touch their respective files.
    a_files = set(_git(repo, "diff", "--name-only", f"main..{a}").stdout.splitlines())
    b_files = set(_git(repo, "diff", "--name-only", f"main..{b}").stdout.splitlines())
    assert "a.py" in a_files
    assert "b.py" in b_files

    # Merging both branches produces a runtime TypeError due to changed signature.
    merge_dir = tmp_path / "merged_semantic"
    _git(repo, "worktree", "add", "--detach", str(merge_dir), a)
    _git(merge_dir, "merge", "--no-edit", b)
    check = subprocess.run(
        [sys.executable, "-c", "import b; b.invoice(100)"],
        cwd=merge_dir,
        capture_output=True,
        text=True,
    )
    assert check.returncode != 0
    assert "TypeError" in check.stderr


def test_lockfile_conflict(tmp_path: Path) -> None:
    repo = make_repo("lockfile_conflict", tmp_path)
    (pair, expected_paths), = EXPECTED["lockfile_conflict"].items()
    rc, _, paths = _merge_tree_conflicts(repo, pair[0], pair[1])
    assert rc != 0
    assert paths == set(expected_paths)
    assert paths == {Path("uv.lock")}
