"""Tests that transcribe-sync-main keeps private files private and survives a failed push."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SYNC_SCRIPT = PROJECT_ROOT / "scripts" / "cl" / "transcribe-sync-main"
PERSONAL = "personal/reviews"


def _git(cwd: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    )
    return result.stdout.strip()


def _commit(repo: Path, message: str, files: dict[str, str]) -> None:
    for filename, content in files.items():
        path = repo / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        _git(repo, "add", "-f", filename)
    _git(repo, "commit", "-m", message)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return a clone on personal/reviews with a temporary bare origin and a sync-point."""
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    monkeypatch.delenv("PUBLIC_REMOTE", raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@example.invalid")

    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "--bare", "-b", "master", str(origin))
    work = tmp_path / "work"
    _git(tmp_path, "init", "-b", "master", str(work))
    _git(work, "remote", "add", "origin", str(origin))
    (work / "scripts" / "cl").mkdir(parents=True)
    shutil.copy2(SYNC_SCRIPT, work / "scripts" / "cl" / "transcribe-sync-main")
    _git(work, "add", ".")
    _commit(work, "base", {"code.txt": "base\n"})
    _git(work, "push", "origin", "master")
    _git(work, "checkout", "-b", PERSONAL)
    _git(work, "tag", "sync-point")
    return work


def _run_sync(repo: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", "scripts/cl/transcribe-sync-main"],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=60,
    )


def _branch(repo: Path) -> str:
    return _git(repo, "rev-parse", "--abbrev-ref", "HEAD")


def test_failed_push_is_retried_without_repeating_commits(repo: Path) -> None:
    _commit(repo, "add temporary file", {"gone.txt": "first\n"})
    _commit(repo, "edit temporary file", {"gone.txt": "second\n"})
    _git(repo, "rm", "gone.txt")
    _git(repo, "commit", "-m", "delete temporary file")
    origin = repo.parent / "origin.git"
    hook = origin / "hooks" / "pre-receive"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)

    failed = _run_sync(repo)

    assert failed.returncode != 0
    assert _branch(repo) == PERSONAL
    assert _git(origin, "log", "--format=%s", "master") == "base"

    hook.unlink()
    retried = _run_sync(repo)

    assert retried.returncode == 0, retried.stderr
    assert _git(origin, "log", "--format=%s", "master").splitlines() == [
        "delete temporary file",
        "edit temporary file",
        "add temporary file",
        "base",
    ]
    assert _branch(repo) == PERSONAL


def test_private_state_never_reaches_master(repo: Path) -> None:
    _commit(
        repo,
        "mixed change",
        {
            "code.txt": "changed\n",
            "eval/golden/talk.md": "private\n",
            "eval/golden/05_anattā_restlessness.md": "private\n",
            "output/youtube_history.json": "{}\n",
        },
    )
    _commit(repo, "private change", {"output/youtube_history.json": '{"en": {}}\n'})

    result = _run_sync(repo)

    assert result.returncode == 0, result.stderr
    origin = repo.parent / "origin.git"
    published = _git(origin, "ls-tree", "-r", "--name-only", "master").splitlines()
    assert sorted(published) == ["code.txt", "scripts/cl/transcribe-sync-main"]
    assert _git(origin, "show", "master:code.txt") == "changed"
    history = repo / "output" / "youtube_history.json"
    assert history.read_text(encoding="utf-8") == '{"en": {}}\n'


def test_modified_tracked_file_blocks_the_sync(repo: Path) -> None:
    _commit(repo, "public change", {"new.txt": "new\n"})
    (repo / "code.txt").write_text("uncommitted\n", encoding="utf-8")
    master = _git(repo, "rev-parse", "master")

    result = _run_sync(repo)

    assert result.returncode == 1
    assert "code.txt" in result.stderr
    assert _git(repo, "rev-parse", "master") == master
    assert _branch(repo) == PERSONAL
    assert (repo / "code.txt").read_text(encoding="utf-8") == "uncommitted\n"


def test_edit_of_private_file_with_non_ascii_name_does_not_block(repo: Path) -> None:
    name = "eval/golden/05_anattā_restlessness.md"
    _commit(repo, "private", {name: "one\n"})
    _git(repo, "tag", "-f", "sync-point")
    _commit(repo, "mixed edit", {name: "two\n", "code.txt": "changed\n"})

    result = _run_sync(repo)

    assert result.returncode == 0, result.stderr
    origin = repo.parent / "origin.git"
    published = _git(origin, "ls-tree", "-r", "--name-only", "master").splitlines()
    assert sorted(published) == ["code.txt", "scripts/cl/transcribe-sync-main"]


def test_private_file_committed_on_master_by_hand_is_not_pushed(repo: Path) -> None:
    _git(repo, "checkout", "master")
    _commit(repo, "manual mistake", {"output/x.json": "private\n"})
    _git(repo, "checkout", PERSONAL)

    result = _run_sync(repo)

    assert result.returncode == 1
    assert "output/x.json" in result.stderr
    origin = repo.parent / "origin.git"
    assert _git(origin, "log", "--format=%s", "master") == "base"
    assert _branch(repo) == PERSONAL


def test_public_remote_without_tracking_ref_is_fetched(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    origin = repo.parent / "origin.git"
    _git(repo, "remote", "add", "public", str(origin))
    monkeypatch.setenv("PUBLIC_REMOTE", "public")
    _commit(repo, "public change", {"code.txt": "changed\n"})

    result = _run_sync(repo)

    assert result.returncode == 0, result.stderr
    assert _git(origin, "show", "master:code.txt") == "changed"


def test_conflict_stops_and_returns_to_personal_branch(repo: Path) -> None:
    _commit(repo, "not transferred", {"later.txt": "one\n"})
    _git(repo, "tag", "-f", "sync-point")
    _commit(repo, "edit missing file", {"later.txt": "two\n"})
    sync_point = _git(repo, "rev-parse", "sync-point")

    result = _run_sync(repo)

    assert result.returncode == 1
    assert "later.txt" in result.stderr
    assert _branch(repo) == PERSONAL
    assert _git(repo, "rev-parse", "sync-point") == sync_point
    assert _git(repo, "status", "--porcelain") == ""
