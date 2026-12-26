"""Tests that scripts with their own history reader stop on a corrupt history file."""

from pathlib import Path

import pytest

from scripts import yt_review_dedup, yt_set_covers
from tools.uploader_common import HistoryCorruptError


@pytest.fixture
def corrupt_history(tmp_path: Path) -> Path:
    path = tmp_path / "youtube_history.json"
    path.write_text('["not an object"]', encoding="utf-8")
    return path


def test_review_dedup_stops_on_corrupt_history(
    corrupt_history: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(yt_review_dedup, "YT_HISTORY_PATH", corrupt_history)

    with pytest.raises(HistoryCorruptError):
        yt_review_dedup.load_yt_history("en")


def test_set_covers_stops_on_corrupt_history(
    corrupt_history: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(yt_set_covers, "HISTORY_PATH", corrupt_history)

    with pytest.raises(HistoryCorruptError):
        yt_set_covers.load_history()
