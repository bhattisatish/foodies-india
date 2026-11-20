# Status (2026-11-20)

Read this first when picking the project up in a new session.

## Where each channel stands

| Channel | Videos (long-form) | Site-country videos | Published entries | State |
|---|---|---|---|---|
| foodloverstv | 1,038 (from 2019-04) | all | 753 eateries / 2,992 dishes from 620 videos | Done. 88 overrides. Status: 662 open, 41 closed, 8 temp. closed, 42 unknown |
| markwiens | 1,422 | 57 India | 138 eateries from 50 videos | Done from **descriptions only** (no transcripts). 203/203 quotes verified. 1,371 non-India places kept in data |
| dailymax | 267 | 109 India | 283 eateries from 70 videos | 73 videos done from transcripts. **36 India videos still have no transcript** |
| chrislewis | 159 | 125 India | 25 eateries from 14 videos | **Placeholder** from the heuristic parser. Needs transcripts + reading pass |

All 4 `country.json` files are complete (every video classified).

## Blocker: YouTube caption downloads

YouTube returns `429 Too Many Requests` on `/api/timedtext` from this machine's IP
(`fetch_transcripts.py`, via yt-dlp). Slow pacing (`CAPTION_PAUSE=15 CAPTION_BACKOFF=120`)
did not help: 0 of 125 Chris Lewis transcripts in several hours. The job was stopped.

Plan agreed with the user, in order:
1. **Run the fetch on the user's own server** (host not given yet; ask for the SSH host,
   default directory `~/foodlovers-tv`):
   - rsync the repo without `.env`, `.venv/`, `data/_work/`; install `uv` there if missing;
   - copy `.env` separately (user asked for the keys to go too), `chmod 600`;
   - test one video first (data-centre IPs are often blocked too), then
     `uv run scripts/fetch_transcripts.py --channel chrislewis` and `--channel dailymax`;
   - rsync `data/<ch>/raw/transcripts/` back.
   - Optional: offer to restrict the Places key to the server IP afterwards.
2. Else retry from this machine (a one-day retry was scheduled in the old session; it does
   not survive a restart).
3. Else push to GitHub and let the Action fetch captions (refresh.sh already does this).

## After transcripts arrive

```sh
uv run scripts/extract_queue.py --channel chrislewis --only-with-transcript --max-chars 200000
# reading pass: one agent per data/chrislewis/review/extract_XX.json, rules in docs/extraction.md,
# host "Chris Lewis"; each writes data/chrislewis/overrides/<id>.json
uv run scripts/verify_quotes.py --channel chrislewis
uv run scripts/parse.py --channel chrislewis
uv run scripts/resolve_maps.py --channel chrislewis
uv run scripts/check_status.py --channel chrislewis --skip-osm   # OSM unreachable from here
uv run scripts/build.py --channel chrislewis
```
Same for dailymax (only the 36 new videos get queued). Then republish artifacts, commit, and
rebuild `gh-pages` (see "Publishing" below).

## Published pages (claude.ai artifacts, private)

| Channel | URL | Source file to republish |
|---|---|---|
| foodloverstv | https://claude.ai/code/artifact/5369a681-2330-4f43-90d9-523c237c8675 | `data/foodloverstv/artifact.html` |
| markwiens | https://claude.ai/code/artifact/e75c72f6-e9a9-4434-b272-fa4c52abfb71 | `data/markwiens/artifact.html` |
| dailymax | https://claude.ai/code/artifact/43b0e845-6c44-46d6-b48d-b9c78a4d4994 | `data/dailymax/artifact.html` |
| chrislewis | not published yet ("Chris Lewis India Eats", icon `restaurant`) | `data/chrislewis/artifact.html` |

A new session must republish with `url` set to the link above (read it first), not create a new one.

## Publishing / git

- `main` is committed locally (latest: `48ca959`). No remote yet; the user will pick the repo.
- `gh-pages` is built locally with git plumbing (temporary `GIT_INDEX_FILE`, `--work-tree=site`,
  excluding `template.html`, adding `.nojekyll`). It holds all four pages; chrislewis is the placeholder.
- When a repo is chosen: push both branches, `gh secret set YOUTUBE_API_KEY` and
  `GOOGLE_MAPS_API_KEY` from `.env`, enable Pages from `gh-pages`, set Actions to read/write.

## Keys

`.env` (gitignored, chmod 600): `YOUTUBE_API_KEY` and `GOOGLE_MAPS_API_KEY`, both in GCP project
`the GCP project`, restricted by API (youtube.googleapis.com / places.googleapis.com), not by IP.

## Environment quirks on this machine

- ISP DNS blocks `goo.gl`; `resolve_maps.py` resolves it via Google DNS-over-HTTPS + `curl --resolve`.
- OSM Overpass is unreachable; use `check_status.py --skip-osm` locally (CI does OSM).
- Python only through `uv`.
