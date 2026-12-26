# Google Drive Upload Setup

Auth setup for uploading to Google Drive. Requires GCP project and OAuth consent screen already configured — see [upload-youtube.md](upload-youtube.md) first.

---

## Step 1: Get the Drive Folder ID

1. Log in to Google Drive with your **Drive Account**.
2. Find or create the folder for video/audio backups.
3. Copy the Folder ID from the URL (`.../folders/<FOLDER_ID>`).
4. Add to `.env`:
   ```
   GDRIVE_FOLDER_ID_RU=your_ru_folder_id
   GDRIVE_FOLDER_ID_EN=your_en_folder_id
   ```

---

## Step 2: Initial Drive Login

Run a dry-run to trigger the browser OAuth flow:

```fish
uv run python scripts/gdrive_upload.py --lang ru --dry-run --force --limit 1
```

Browser opens → log in as your **Drive Account** → creates `gdrive_token.json`.

> `--force --limit 1` is needed when upload history already exists; without it the script exits before reaching auth.

Drive upload stores media under `video/` and `audio/` in the configured language root. Video files always go under `video/`; audio files always go under `audio/`. `**Selected Playlist:**` is the only field that can add a subfolder inside those base folders. When one playlist is selected, that playlist name becomes the matching subfolder in both places. When multiple playlists are selected, Drive asks which single subfolder to use. If `Selected Playlist` is blank, no extra subfolder is used.

`yt_run.sh --gdrive` is resumable. It scans the selected output folder and skips media already marked uploaded in `output/gdrive_history.json`. Dry-runs still use `--files-from-log` so stub traces do not fall back to backlog scanning. Direct `gdrive_upload.py --files-from-log <path>` remains available for manual scoped uploads.

Drive history comparisons normalize Unicode to NFC, including Pāli diacritics and Russian characters such as `Ё`, `ё`, `Й`, and `й`, so decomposed macOS filenames do not trigger duplicate uploads.

---

## Files Reference

| File | Purpose | Commit? |
|------|---------|---------|
| `gdrive_token.json` | Drive Account access token | ⛔ Never |

`gdrive_token.json` belongs to the same OAuth client as the YouTube tokens, so keep the client from being deleted for inactivity by running `uv run python scripts/oauth_keepalive.py` every few months — see [Keeping the OAuth Client Alive](upload-youtube.md#keeping-the-oauth-client-alive).
