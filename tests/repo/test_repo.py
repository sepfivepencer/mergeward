"""Tests for M1 repo discovery and config loading/writing."""

from __future__ import annotations

import subprocess
import tomllib
from pathlib import Path
from unittest.mock import patch

import pytest

from mergeward.models import Config, Worktree
from mergeward.repo import list_worktrees, load_config, write_default_config
from tests.fixtures import EXPECTED, make_repo


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )


def test_write_default_config_round_trips_through_load_config(tmp_path: Path) -> None:
    repo = make_repo("clean", tmp_path)
    cfg_path = write_default_config(repo)

    assert cfg_path == repo / "mergeward.toml"
    assert cfg_path.is_file()

    cfg = load_config(repo)
    assert isinstance(cfg, Config)
    assert cfg.main_branch == "main"
    assert isinstance(cfg.fast_check, tuple) and cfg.fast_check
    assert isinstance(cfg.full_test, tuple) and cfg.full_test
    assert cfg.timeout_seconds > 0
    assert len(cfg.port_range) == 2
    assert cfg.port_range[0] <= cfg.port_range[1]
    assert "uv.lock" in cfg.lockfile_rules
    assert isinstance(cfg.lockfile_rules["uv.lock"], tuple)
    assert cfg.agent_branch_rules.get("claude/*") == "claude-code"
    assert cfg.agent_branch_rules.get("codex/*") == "codex"


def test_write_default_config_does_not_overwrite_existing(tmp_path: Path) -> None:
    repo = make_repo("clean", tmp_path)
    existing = repo / "mergeward.toml"
    sentinel = 'main_branch = "trunk"\nfast_check = ["true"]\nfull_test = ["true"]\nport_range = [6000, 6005]\n'
    existing.write_text(sentinel, encoding="utf-8")

    returned = write_default_config(repo)
    assert returned == existing
    assert existing.read_text(encoding="utf-8") == sentinel


def test_write_default_config_missing_directory(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        write_default_config(tmp_path / "nonexistent")


def test_load_config_minimal_uses_model_defaults(tmp_path: Path) -> None:
    (tmp_path / "mergeward.toml").write_text(
        'fast_check = ["pytest", "-q"]\n'
        'full_test = ["pytest"]\n'
        "port_range = [8100, 8110]\n",
        encoding="utf-8",
    )
    cfg = load_config(tmp_path)
    assert cfg == Config(
        fast_check=("pytest", "-q"),
        full_test=("pytest",),
        port_range=(8100, 8110),
        main_branch="main",
        timeout_seconds=600.0,
        lockfile_rules={},
        agent_branch_rules={},
    )


def test_load_config_custom_values(tmp_path: Path) -> None:
    (tmp_path / "mergeward.toml").write_text(
        'main_branch = "develop"\n'
        'fast_check = ["ruff", "check"]\n'
        'full_test = ["uv", "run", "pytest"]\n'
        "timeout_seconds = 120\n"
        "port_range = [7000, 7010]\n"
        "[lockfile_rules]\n"
        '"uv.lock" = ["uv", "lock"]\n'
        '"package-lock.json" = ["npm", "install", "--package-lock-only"]\n'
        "[agent_branch_rules]\n"
        '"claude/*" = "claude-code"\n'
        '"qwen/*" = "qwen"\n',
        encoding="utf-8",
    )
    cfg = load_config(tmp_path)
    assert cfg.main_branch == "develop"
    assert cfg.fast_check == ("ruff", "check")
    assert cfg.full_test == ("uv", "run", "pytest")
    assert cfg.timeout_seconds == 120.0
    assert isinstance(cfg.timeout_seconds, float)
    assert cfg.port_range == (7000, 7010)
    assert cfg.lockfile_rules == {
        "uv.lock": ("uv", "lock"),
        "package-lock.json": ("npm", "install", "--package-lock-only"),
    }
    assert cfg.agent_branch_rules == {
        "claude/*": "claude-code",
        "qwen/*": "qwen",
    }


def test_load_config_missing_and_invalid_toml(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_config(tmp_path)

    (tmp_path / "mergeward.toml").write_text("fast_check = [broken\n", encoding="utf-8")
    with pytest.raises(tomllib.TOMLDecodeError):
        load_config(tmp_path)


@pytest.mark.parametrize(
    "content",
    [
        # Missing required fields
        'full_test = ["pytest"]\nport_range = [5000, 5010]\n',
        'fast_check = ["pytest"]\nport_range = [5000, 5010]\n',
        'fast_check = ["pytest"]\nfull_test = ["pytest"]\n',
        # Empty / invalid command arrays
        'fast_check = []\nfull_test = ["pytest"]\nport_range = [5000, 5010]\n',
        'fast_check = [123]\nfull_test = ["pytest"]\nport_range = [5000, 5010]\n',
        'fast_check = [""]\nfull_test = ["pytest"]\nport_range = [5000, 5010]\n',
        # Invalid port_range
        'fast_check = ["pytest"]\nfull_test = ["pytest"]\nport_range = [5000]\n',
        'fast_check = ["pytest"]\nfull_test = ["pytest"]\nport_range = [5010, 5000]\n',
        'fast_check = ["pytest"]\nfull_test = ["pytest"]\nport_range = [0, 10]\n',
        'fast_check = ["pytest"]\nfull_test = ["pytest"]\nport_range = [5000, 70000]\n',
        'fast_check = ["pytest"]\nfull_test = ["pytest"]\nport_range = [true, false]\n',
        # Invalid main_branch / timeout_seconds
        'main_branch = ""\nfast_check = ["pytest"]\nfull_test = ["pytest"]\nport_range = [5000, 5010]\n',
        'timeout_seconds = 0\nfast_check = ["pytest"]\nfull_test = ["pytest"]\nport_range = [5000, 5010]\n',
        'timeout_seconds = -5\nfast_check = ["pytest"]\nfull_test = ["pytest"]\nport_range = [5000, 5010]\n',
        'timeout_seconds = true\nfast_check = ["pytest"]\nfull_test = ["pytest"]\nport_range = [5000, 5010]\n',
        'timeout_seconds = nan\nfast_check = ["pytest"]\nfull_test = ["pytest"]\nport_range = [5000, 5010]\n',
        # Invalid lockfile_rules / agent_branch_rules
        'fast_check = ["pytest"]\nfull_test = ["pytest"]\nport_range = [5000, 5010]\nlockfile_rules = "bad"\n',
        'fast_check = ["pytest"]\nfull_test = ["pytest"]\nport_range = [5000, 5010]\n[lockfile_rules]\n"uv.lock" = []\n',
        'fast_check = ["pytest"]\nfull_test = ["pytest"]\nport_range = [5000, 5010]\nagent_branch_rules = ["bad"]\n',
        'fast_check = ["pytest"]\nfull_test = ["pytest"]\nport_range = [5000, 5010]\n[agent_branch_rules]\n"claude/*" = ""\n',
    ],
)
def test_load_config_validation_errors(tmp_path: Path, content: str) -> None:
    (tmp_path / "mergeward.toml").write_text(content, encoding="utf-8")
    with pytest.raises(ValueError):
        load_config(tmp_path)


@pytest.mark.parametrize("scenario", sorted(EXPECTED.keys()))
def test_list_worktrees_finds_every_fixture_worktree(scenario: str, tmp_path: Path) -> None:
    repo = make_repo(scenario, tmp_path)
    worktrees = list_worktrees(repo)

    assert all(isinstance(wt, Worktree) for wt in worktrees)
    assert all(wt.slot is None for wt in worktrees)

    by_branch = {wt.branch: wt for wt in worktrees}
    assert "main" in by_branch
    for pair in EXPECTED[scenario]:
        for branch in pair:
            assert branch in by_branch

    for branch, wt in by_branch.items():
        assert wt.path.is_dir()
        expected_head = _git(repo, "rev-parse", branch).stdout.strip()
        assert wt.head == expected_head
        assert len(wt.head) == 40

    # Calling from a linked worktree returns the same set of worktrees.
    linked = next(wt.path for wt in worktrees if wt.branch != "main")
    assert set(list_worktrees(linked)) == set(worktrees)


def test_list_worktrees_handles_detached_spaces_and_locked(tmp_path: Path) -> None:
    repo = make_repo("clean", tmp_path)
    detached_path = tmp_path / "detached worktree"
    _git(repo, "worktree", "add", "--detach", str(detached_path), "main")
    _git(repo, "worktree", "lock", "--reason", "in use", str(detached_path))

    worktrees = list_worktrees(repo)
    matches = [wt for wt in worktrees if wt.path.resolve() == detached_path.resolve()]
    assert len(matches) == 1
    detached = matches[0]
    assert detached.branch == ""
    assert detached.head == _git(repo, "rev-parse", "main").stdout.strip()
    assert detached.slot is None


def test_list_worktrees_skips_bare_entry(tmp_path: Path) -> None:
    porcelain = (
        "worktree /tmp/repo.git\n"
        "bare\n"
        "\n"
        "worktree /tmp/wt with space\n"
        "HEAD " + "a" * 40 + "\n"
        "branch refs/heads/claude/test\n"
        "prunable gitdir file points to non-existent location\n"
    )
    fake_proc = subprocess.CompletedProcess(
        args=["git", "worktree", "list", "--porcelain"],
        returncode=0,
        stdout=porcelain,
        stderr="",
    )
    with patch("mergeward.repo.subprocess.run", return_value=fake_proc):
        result = list_worktrees(tmp_path)

    assert result == [
        Worktree(
            path=Path("/tmp/wt with space"),
            branch="claude/test",
            head="a" * 40,
            slot=None,
        )
    ]


def test_list_worktrees_not_a_git_repo(tmp_path: Path) -> None:
    with pytest.raises(subprocess.CalledProcessError):
        list_worktrees(tmp_path)
