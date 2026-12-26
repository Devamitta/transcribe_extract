"""Tests for the pre-push hook, using throwaway repositories and stand-ins for the tests and sync."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _script(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)


@pytest.fixture
def repo(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env |= {
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.com",
        "LOG": str(tmp_path / "calls"),
        "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}",
    }
    _script(tmp_path / "bin" / "uv", 'echo tests >> "$LOG"; exit "${TEST_STATUS:-0}"')
    work = tmp_path / "work"
    _script(work / "scripts/cl/transcribe-sync-main", 'echo sync >> "$LOG"')
    shutil.copy2(PROJECT_ROOT / "scripts/cl/pre-push", work / "scripts/cl/pre-push")
    (work / "tests").mkdir()
    (work / "tests/test_sample.py").write_text("", encoding="utf-8")
    for args in (
        ["init", "-q", "-b", "personal/reviews"],
        ["add", "scripts", "tests"],
        ["commit", "-q", "-m", "one"],
        ["commit", "-q", "--allow-empty", "-m", "two"],
        ["init", "-q", "--bare", str(tmp_path / "private.git")],
        ["remote", "add", "private", str(tmp_path / "private.git")],
    ):
        subprocess.run(["git", *args], cwd=work, env=env, check=True)
    (work / ".git/hooks/pre-push").symlink_to("../../scripts/cl/pre-push")
    return work, env


def _push(repo: tuple[Path, dict[str, str]], *args: str) -> tuple[int, list[str]]:
    work, env = repo
    result = subprocess.run(
        ["git", "push", *args], cwd=work, env=env, capture_output=True, timeout=30
    )
    log = Path(env["LOG"])
    return result.returncode, log.read_text().split() if log.exists() else []


@pytest.mark.parametrize(
    "refspec", ["personal/reviews", "HEAD", "HEAD:personal/reviews"]
)
def test_push_of_the_branch_runs_tests_then_sync(
    repo: tuple[Path, dict[str, str]], refspec: str
) -> None:
    assert _push(repo, "private", refspec) == (0, ["tests", "sync"])


@pytest.mark.parametrize("flag", ["--dry-run", "-n"])
def test_dry_run_never_syncs(repo: tuple[Path, dict[str, str]], flag: str) -> None:
    assert _push(repo, flag, "private", "personal/reviews") == (0, [])


def test_push_to_another_branch_is_ignored(
    repo: tuple[Path, dict[str, str]],
) -> None:
    assert _push(repo, "private", "personal/reviews:backup") == (0, [])


def test_failing_tests_stop_the_push(repo: tuple[Path, dict[str, str]]) -> None:
    repo[1]["TEST_STATUS"] = "1"

    status, calls = _push(repo, "private", "personal/reviews")

    assert status != 0
    assert calls == ["tests"]


def test_older_commit_is_refused(repo: tuple[Path, dict[str, str]]) -> None:
    status, calls = _push(repo, "private", "HEAD~1:refs/heads/personal/reviews")

    assert status != 0
    assert calls == []


def test_modified_tracked_file_is_refused_before_tests(
    repo: tuple[Path, dict[str, str]],
) -> None:
    (repo[0] / "tests/test_sample.py").write_text("changed", encoding="utf-8")

    status, calls = _push(repo, "private", "personal/reviews")

    assert status != 0
    assert calls == []
