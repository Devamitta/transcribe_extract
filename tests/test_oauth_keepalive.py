"""Tests the OAuth keep-alive refresh path without touching the network."""

from __future__ import annotations

import pickle
from datetime import datetime, timedelta, timezone
from pathlib import Path

from google.auth.exceptions import RefreshError, TransportError
from google.oauth2.credentials import Credentials

from scripts import oauth_keepalive
from scripts.oauth_keepalive import TOKEN_FILES, main
from tools.uploader_common import (
    TokenRefreshResult,
    TokenRefreshStatus,
    load_pickled_credentials,
    refresh_token_file,
)

TOKEN_URI = "https://oauth2.googleapis.com/token"


def make_credentials(refresh_token: str | None = "refresh-token") -> Credentials:
    """Build an expired-but-refreshable credentials object."""
    return Credentials(  # type: ignore[no-untyped-call]
        token="stale-access-token",
        refresh_token=refresh_token,
        token_uri=TOKEN_URI,
        client_id="client-id",
        client_secret="client-secret",
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
        expiry=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=5),
    )


def write_token(path: Path, creds: Credentials) -> Path:
    """Pickle credentials to `path`, matching the real token file format."""
    path.write_bytes(pickle.dumps(creds))
    return path


def test_refresh_token_file_exchanges_and_persists(tmp_path: Path, monkeypatch) -> None:
    token_path = write_token(tmp_path / "youtube_token_en.json", make_credentials())
    calls: list[str] = []

    def fake_refresh(self: Credentials, request: object) -> None:
        calls.append("refresh")
        self.token = "fresh-access-token"
        self.expiry = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)

    monkeypatch.setattr(Credentials, "refresh", fake_refresh)

    result = refresh_token_file(token_path)

    assert result.ok
    assert result.status is TokenRefreshStatus.REFRESHED
    assert calls == ["refresh"], "token exchange must happen unconditionally"
    saved = load_pickled_credentials(token_path)
    assert saved.token == "fresh-access-token"
    assert saved.refresh_token == "refresh-token"
    assert result.expires == datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)


def test_refresh_token_file_reports_missing_file(tmp_path: Path) -> None:
    result = refresh_token_file(tmp_path / "absent.json")

    assert not result.ok
    assert result.status is TokenRefreshStatus.MISSING_FILE
    assert "absent.json" in result.message


def test_refresh_token_file_reports_unreadable_file(tmp_path: Path) -> None:
    token_path = tmp_path / "youtube_token_ru.json"
    token_path.write_bytes(b"\x80\x04not-a-pickle")

    result = refresh_token_file(token_path)

    assert not result.ok
    assert result.status is TokenRefreshStatus.UNREADABLE


def test_refresh_token_file_requires_refresh_token(tmp_path: Path) -> None:
    token_path = write_token(tmp_path / "gdrive_token.json", make_credentials(None))

    result = refresh_token_file(token_path)

    assert not result.ok
    assert result.status is TokenRefreshStatus.NO_REFRESH_TOKEN
    assert "sign-in required" in result.message


def test_refresh_token_file_reports_revoked_token(tmp_path: Path, monkeypatch) -> None:
    token_path = write_token(tmp_path / "gdrive_token.json", make_credentials())

    def fake_refresh(self: Credentials, request: object) -> None:
        raise RefreshError("invalid_grant: Token has been expired or revoked.")

    monkeypatch.setattr(Credentials, "refresh", fake_refresh)

    result = refresh_token_file(token_path)

    assert not result.ok
    assert result.status is TokenRefreshStatus.REVOKED
    assert "invalid_grant" in result.message


def test_refresh_token_file_reports_network_error(tmp_path: Path, monkeypatch) -> None:
    token_path = write_token(tmp_path / "gdrive_token.json", make_credentials())

    def fake_refresh(self: Credentials, request: object) -> None:
        raise TransportError("connection reset")

    monkeypatch.setattr(Credentials, "refresh", fake_refresh)

    result = refresh_token_file(token_path)

    assert not result.ok
    assert result.status is TokenRefreshStatus.NETWORK_ERROR


def test_main_refreshes_every_token_file(tmp_path: Path, monkeypatch) -> None:
    paths = {
        name: write_token(tmp_path / path.name, make_credentials())
        for name, path in TOKEN_FILES.items()
    }
    monkeypatch.setattr(oauth_keepalive, "TOKEN_FILES", paths)
    monkeypatch.setattr(
        Credentials,
        "refresh",
        lambda self, request: setattr(self, "token", "fresh"),
    )

    assert main([]) == 0
    for token_path in paths.values():
        assert load_pickled_credentials(token_path).token == "fresh"


def test_main_returns_failure_when_a_token_is_revoked(
    tmp_path: Path, monkeypatch
) -> None:
    paths = {
        name: write_token(tmp_path / path.name, make_credentials())
        for name, path in TOKEN_FILES.items()
    }
    monkeypatch.setattr(oauth_keepalive, "TOKEN_FILES", paths)

    def fake_refresh(self: Credentials, request: object) -> None:
        raise RefreshError("invalid_grant")

    monkeypatch.setattr(Credentials, "refresh", fake_refresh)

    assert main(["--only", "gdrive"]) == 1


def test_main_honours_only_selection(tmp_path: Path, monkeypatch) -> None:
    paths = {
        name: write_token(tmp_path / path.name, make_credentials())
        for name, path in TOKEN_FILES.items()
    }
    monkeypatch.setattr(oauth_keepalive, "TOKEN_FILES", paths)
    monkeypatch.setattr(
        Credentials, "refresh", lambda self, request: setattr(self, "token", "fresh")
    )

    assert main(["--only", "youtube_en"]) == 0
    assert load_pickled_credentials(paths["youtube_en"]).token == "fresh"
    assert load_pickled_credentials(paths["gdrive"]).token == "stale-access-token"


def test_probe_reports_api_status(tmp_path: Path, monkeypatch) -> None:
    token_path = write_token(tmp_path / "token.json", make_credentials())
    monkeypatch.setattr(
        oauth_keepalive, "check_api_probe", lambda youtube: (True, "API accessible")
    )
    monkeypatch.setattr(oauth_keepalive, "build", lambda *a, **kw: object())

    ok, message = oauth_keepalive.probe_youtube(token_path)

    assert ok
    assert message == "API accessible"


def test_youtube_token_names_exclude_drive() -> None:
    assert set(oauth_keepalive.YOUTUBE_TOKENS) <= set(TOKEN_FILES)
    assert "gdrive" not in oauth_keepalive.YOUTUBE_TOKENS


def test_token_refresh_result_ok_flag() -> None:
    refreshed = TokenRefreshResult(TokenRefreshStatus.REFRESHED, "ok")
    failed = TokenRefreshResult(TokenRefreshStatus.REVOKED, "no")

    assert refreshed.ok
    assert not failed.ok
