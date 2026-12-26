# YouTube Upload Setup

Auth setup for uploading to YouTube. Both YouTube and Google Drive uploads share the same GCP project — complete this doc first, then follow [upload-gdrive.md](upload-gdrive.md) for Drive setup.

---

## Account Architecture

| Role | Uploads to | Token file |
|------|-----------|-----------|
| **YouTube Account** | YouTube channel | `youtube_token_ru.json` / `youtube_token_en.json` |
| **Drive Account** | Google Drive | `gdrive_token.json` |

Both use the same `client_secret.json` from a single GCP project owned by the YouTube Account.

---

## Step 1: GCP Project Setup (YouTube Account)

1. Log in to [console.cloud.google.com](https://console.cloud.google.com) using your **YouTube Account**.
2. Create a new project named "Dhamma Uploader".
3. Enable APIs:
   - "YouTube Data API v3"
   - "Google Drive API"
4. Create Credentials → OAuth 2.0 Client ID → **Desktop app** → name "Dhamma Uploader".
5. Download the JSON, rename it to `client_secret.json`, place in the project root.

---

## Step 2: OAuth Consent Screen (CRITICAL)

1. Go to "OAuth consent screen" → **Audience** tab.
2. Set User Type: **External** if not already set.
3. Fill in App name ("Dhamma Uploader") and support/developer email under the **Branding** tab.
4. Under **Audience**, set Publishing status to **In production** (not "Testing").

> **Why production?** Apps left in Testing mode issue refresh tokens that expire after 7 days, forcing re-authentication every week or two. Production mode tokens persist until explicitly revoked.

Both the YouTube Account and Drive Account log in separately to authorize the app for their own service — no test-user list needed once the app is in production.

---

## Step 3: Initial YouTube Login

Run a dry-run to trigger the browser OAuth flow:

```fish
uv run python scripts/yt_upload.py --lang ru --dry-run --force --limit 1
uv run python scripts/yt_upload.py --lang en --dry-run --force --limit 1
```

Each shows a token status line, then asks **"Probe API quota? [y/N]:"** — answer `y` to open the browser. Log in as your **YouTube Account** → creates `youtube_token_ru.json` / `youtube_token_en.json`.

> `--force --limit 1` is needed when upload history already exists; without it the script exits before reaching auth.

---

## Keeping the OAuth Client Alive

Google deletes OAuth clients that stay **inactive for 6 months** ([OAuth 2.0 policies](https://developers.google.com/identity/protocols/oauth2/policies)). Inactivity is measured by **token exchanges** (or edits to the client configuration) — an API call with an unexpired access token does *not* count, because the access token lives for an hour and no token request happens.

A Google warning email ("OAuth clients inactive for at least 5 months") means the deletion clock is running. Run the keep-alive script to reset it:

```fish
uv run python scripts/oauth_keepalive.py            # exchange all 3 refresh tokens
uv run python scripts/oauth_keepalive.py --probe    # + 1-unit YouTube API call per YouTube token
uv run python scripts/oauth_keepalive.py --only gdrive
```

It forces a token exchange for `youtube_token_en.json`, `youtube_token_ru.json` and `gdrive_token.json`, re-pickles the fresh access token, and exits non-zero when a token needs a new browser sign-in (`invalid_grant` / revoked). Running a real upload stage also refreshes the token and counts as activity — but only if you actually upload at least twice a year, which is why this script exists.

If the client is deleted anyway, it stays restorable in the Cloud Console for 30 days and a restored client keeps its `client_id`, so the three token files keep working. A *new* client means a new `client_id` and a redone browser flow for every token file.

---

## Upload History Protection

`output/youtube_history.json` and `output/gdrive_history.json` prevent duplicate uploads. `output/thumbnail_subjects.json` keeps thumbnail subjects varied. They are written atomically: a failed write leaves the old file in place.

If one of them is unreadable, the script stops with `State file ... is corrupt` and overwrites nothing. It also stops when the file is missing but is committed on `personal/reviews`, for example while another branch is checked out. A file that was never committed or created still means an empty history. Restore the last committed version, then add any later uploads again:

```fish
git restore output/youtube_history.json
```

This works only when the file is tracked on the current branch (`personal/reviews`). `output/` is gitignored, so the first commit of a state file needs `git add -f`. After each upload, commit the changed history files together with the review data:

```fish
git add -u -- reviews/ output/youtube_history.json output/gdrive_history.json output/thumbnail_subjects.json
git commit -m "uploads: update history"
```

Then push to the private remote:

```fish
git push private personal/reviews
```

With the push hook installed (`scripts/cl/pre-push`), this command runs all tests except one paid live call, then publishes the code to public `master` with `transcribe-sync-main`. If the tests or the sync fail, the push stops. Commit all changes to tracked files first. Do not push while `yt_run.sh` is running.

Install the hook once per clone. Without it, the push only makes the backup: no tests run and public `master` is not updated.

```fish
ln -s ../../scripts/cl/pre-push .git/hooks/pre-push
```

`./scripts/cl/transcribe-sync-main` never publishes `output/` or `eval/`, and stops before the push if a private path is on `master`. It refuses to start while tracked files are modified. Upload only from `personal/reviews`, and not while a sync runs: on other branches the history files are not on disk.

`./scripts/cl/yt-ardmk` stops when the current branch has commits that are not on `origin/master`. On `personal/reviews`, run `./yt_run.sh` directly.

---

## Files Reference

| File | Purpose | Commit? |
|------|---------|---------|
| `client_secret.json` | OAuth app identity — shared by both services | ⛔ Never |
| `youtube_token_ru.json` | YouTube RU upload token | ⛔ Never |
| `youtube_token_en.json` | YouTube EN upload token | ⛔ Never |
