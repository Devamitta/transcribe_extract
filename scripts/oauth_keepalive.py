"""Keep the shared Google OAuth client alive by exchanging its refresh tokens.

Google deletes OAuth clients that stay inactive for six months. Only *token
exchanges* (or edits to the client configuration) count as activity — API calls
made with an unexpired access token do not reset the clock. This script forces a
token exchange for every stored token file, which is the cheapest way to keep
the `youtube-uploads` client from being deleted.

Run it every few months, or when Google sends an OAuth inactivity warning email.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from googleapiclient.discovery import build

from tools.printer import printer as pr
from tools.uploader_common import (
    TokenRefreshResult,
    check_api_probe,
    load_pickled_credentials,
    refresh_token_file,
)

TOKEN_FILES: dict[str, Path] = {
    "youtube_en": Path("youtube_token_en.json"),
    "youtube_ru": Path("youtube_token_ru.json"),
    "gdrive": Path("gdrive_token.json"),
}

YOUTUBE_TOKENS: frozenset[str] = frozenset({"youtube_en", "youtube_ru"})


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI parser."""
    parser = argparse.ArgumentParser(
        description=(
            "Exchange stored Google refresh tokens for access tokens, which "
            "resets the 6-month OAuth client inactivity clock."
        )
    )
    parser.add_argument(
        "--only",
        nargs="+",
        choices=sorted(TOKEN_FILES),
        metavar="TOKEN",
        help="only refresh the named token files (default: all of them)",
    )
    parser.add_argument(
        "--probe",
        action="store_true",
        help="also make a 1-unit YouTube API call to confirm the credentials work",
    )
    return parser


def probe_youtube(token_path: Path) -> tuple[bool, str]:
    """Confirm a refreshed YouTube token can actually reach the API."""
    try:
        creds = load_pickled_credentials(token_path)
    except (OSError, ValueError, TypeError) as e:
        return False, f"Could not reload {token_path.name}: {e}"
    youtube = build("youtube", "v3", credentials=creds, cache_discovery=False)
    return check_api_probe(youtube)


def main(argv: list[str] | None = None) -> int:
    """Refresh every configured token file and report per-file status."""
    args = build_parser().parse_args(argv)
    selected: dict[str, Path] = {
        name: path
        for name, path in TOKEN_FILES.items()
        if not args.only or name in args.only
    }

    pr.green_title("Google OAuth keep-alive — token exchange")
    failures = 0
    for name, token_path in selected.items():
        pr.green(f"{name}: exchanging refresh token from {token_path.name}")
        pr.bip()
        result: TokenRefreshResult = refresh_token_file(token_path)
        if result.ok:
            pr.yes(f"{token_path.name} — {result.message}")
        else:
            failures += 1
            pr.no(f"{token_path.name} — {result.message}")

        if args.probe and result.ok and name in YOUTUBE_TOKENS:
            pr.bip()
            probe_ok, probe_msg = probe_youtube(token_path)
            if probe_ok:
                pr.yes(f"{name} probe — {probe_msg}")
            else:
                failures += 1
                pr.no(f"{name} probe — {probe_msg}")

    if failures:
        pr.amber(
            f"{failures} token(s) failed — run a YouTube/Drive dry-run to redo the "
            "browser sign-in flow (that also counts as client activity)"
        )
        return 1

    pr.green(
        f"All {len(selected)} token(s) refreshed — OAuth client inactivity clock reset"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
