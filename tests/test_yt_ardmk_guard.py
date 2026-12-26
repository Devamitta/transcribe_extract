"""Tests that yt-ardmk refuses to reset a clone holding unpublished commits."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
WRAPPER = PROJECT_ROOT / "scripts" / "cl" / "yt-ardmk"
STUB_MARKER = "stub_ran"


def _git(cwd: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    )
    return result.stdout.strip()


def _write_executable(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(0o755)


def _commit(repo: Path, filename: str, content: str) -> None:
    path = repo / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    _git(repo, "add", filename)
    _git(repo, "commit", "-m", f"add {filename}")


@pytest.fixture
def repos(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """Return (publisher, clone), both connected to one temporary bare origin."""
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@example.invalid")

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _write_executable(bin_dir / "uv", "#!/bin/sh\nexit 0\n")
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")

    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "--bare", "-b", "master", str(origin))
    publisher = tmp_path / "publisher"
    _git(tmp_path, "init", "-b", "master", str(publisher))
    _git(publisher, "remote", "add", "origin", str(origin))
    (publisher / "scripts" / "cl").mkdir(parents=True)
    shutil.copy2(WRAPPER, publisher / "scripts" / "cl" / "yt-ardmk")
    _write_executable(
        publisher / "yt_run.sh", f"#!/bin/sh\ntouch ../{STUB_MARKER}\nexit 0\n"
    )
    (publisher / "reviews").mkdir()
    (publisher / "reviews" / "english_review.md").write_text("base\n", encoding="utf-8")
    _git(publisher, "add", ".")
    _git(publisher, "commit", "-m", "base")
    _git(publisher, "push", "origin", "master")

    clone = tmp_path / "clone"
    _git(tmp_path, "clone", str(origin), str(clone))
    return publisher, clone


def _run_wrapper(clone: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", "scripts/cl/yt-ardmk"],
        cwd=clone,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_clone_with_unpublished_commit_is_left_untouched(
    repos: tuple[Path, Path],
) -> None:
    _, clone = repos
    _commit(clone, "local.txt", "unpublished\n")
    review = clone / "reviews" / "english_review.md"
    review.write_text("uncommitted edit\n", encoding="utf-8")
    head = _git(clone, "rev-parse", "HEAD")

    result = _run_wrapper(clone)

    assert _git(clone, "rev-parse", "HEAD") == head, result.stdout
    assert result.returncode == 1
    assert "1 local commit(s) are not on origin/master" in result.stderr
    assert review.read_text(encoding="utf-8") == "uncommitted edit\n"
    assert _git(clone, "stash", "list") == ""
    assert not (clone.parent / STUB_MARKER).exists()


def test_clone_behind_origin_updates_and_keeps_review_edits(
    repos: tuple[Path, Path],
) -> None:
    publisher, clone = repos
    _commit(publisher, "update.txt", "new\n")
    _git(publisher, "push", "origin", "master")
    review = clone / "reviews" / "english_review.md"
    review.write_text("uncommitted edit\n", encoding="utf-8")

    result = _run_wrapper(clone)

    assert result.returncode == 0, result.stderr
    assert _git(clone, "rev-parse", "HEAD") == _git(publisher, "rev-parse", "HEAD")
    assert review.read_text(encoding="utf-8") == "uncommitted edit\n"
    assert (clone.parent / STUB_MARKER).exists()
