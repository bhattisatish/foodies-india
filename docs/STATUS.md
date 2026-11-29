# Status (2026-11-29)

Read this first when picking the project up in a new session.

## Where each channel stands

| Channel | Videos (long-form) | Site-country videos | Published entries | State |
|---|---|---|---|---|
| foodloverstv | 1,039 (from 2019-04) | all | 755 eateries / 2,997 dishes from 621 videos | Done, refreshed 2026-11-21. 90 overrides. Status: 664 open, 41 closed, 8 temp. closed, 42 unknown |
| markwiens | 1,422 | 57 India | 138 eateries from 50 videos | Done from **descriptions only** (no transcripts). 203/203 quotes verified. 1,371 non-India places kept in data |
| dailymax | 267 | 109 India | 283 eateries from 70 videos | 73 videos done from transcripts. **36 India videos have no transcript** (24 are food videos) |
| chrislewis | 159 | 125 India | 25 eateries from 14 videos | **Placeholder** from the heuristic parser. 5 of 125 transcripts. Needs captions + reading pass |

All 4 `country.json` files are complete (every video classified). Refresh 2026-11-29: Food Lovers
TV +1 eatery (Manjanna Military Hotel, `ARar2HQZ-NE`; the other new upload, `blGjBnfxzG8`, is a
77 s Short and correctly skipped), Mark Wiens +2 videos (France, Canada; nothing for the India page),
nothing new for dailymax or chrislewis.

## Open items (session closed 2026-11-29; nothing in progress)

Nothing is half-done: `main` and `gh-pages` are pushed, and CI is green. Candidates for later,
not yet chosen:

1. **Boss Cafe in Karachi**: add a country/city sanity check on Google-fallback coordinates
   (`resolve_maps.py` / `check_status.py` / `build.py`), so a wrong-country match is dropped to
   "no coordinates" instead of showing on Near me. Details below under Open place data.
2. **3 Food Lovers TV parser-junk entries** (`cYKbOWpPEeo-0`, `k5VZhQF3hqs-0`, `vezw2q2fMbY-0`):
   drop each via an override.
3. **Foursquare OS Places test**: needs the user to accept the terms on Hugging Face and put a
   read token in `.env` as `HF_TOKEN`; then rerun the Overture-style match test.
4. **Captions by hand**: Chris Lewis (120 videos) and Daily Max (36), per
   `data/manual_captions.md` and "Next step" below.
5. **One Chris Lewis place** (`maps.app.goo.gl/7sBMxRMWYtDoe9Rp8`) gets 400 from Places on every
   run; harmless, but it's retried each time.
6. **Back up the transcripts**: the only copy is on this machine (see below).

## Near me page (added 2026-11-29)

Live: https://blog.satishbhat.com/foodies-india/near/ (1 / 2 / 3 / 5 km). CI run 46235236125 on
2026-11-29: all steps green in ~40 s, no Node 20 warnings, "No changes" (CI output byte-identical
to the local build).

`site/near/index.html` from `site/near_template.html` via `scripts/build_near.py` (run after
`build.py`; `refresh.sh` does). 812 places (1,026 entries with coordinates; 214 repeat visits merged:
same Google place when Google calls it a food business, else same name within ~100 m). Channel
pages accept `#id=<eatery id>` and open that entry. Map is Leaflet 1.9.4 from unpkg + OSM tiles,
loaded only when "Show map" is tapped. Not published as a claude.ai artifact (artifacts block
geolocation). Mobile tests: scratchpad `near_test.py` (Playwright, phone viewport, fake GPS).

## Open place data as a status source (evaluated 2026-11-29, not adopted)

- **Overture Maps places** (release 2026-11-18.0, S3, no account; DuckDB pulled 698,825 places
  within ~1 km of our 1,016 India places in 56 s). `operating_status` is empty for 99.8% of them,
  so it can't say "closed". Matching (food category, name ≥ 90 or ≥ 82 within 60 m, ~95% precise
  by eye) found 56% of our places: 58% of Google-open, 16% of Google-closed. Present → 98% open;
  absent says nothing (42% of open places are absent). Gain: ~12 of the 37 Google-unknown places
  with coordinates confirmed as listed; of the 176 places without coordinates (mostly unnamed
  stalls) only 4 got coordinates (Usman Dry Gobi, Swad-n-Swad, Pandit Raja Thandai, Shree Lassi
  Corner). Famous places like Britannia & Co. are missing. Not worth wiring in.
- **Foursquare OS Places** (Apache 2.0, has `date_closed`): S3 bucket is now empty; data is a
  gated Hugging Face dataset (`foursquare/fsq-os-places`, needs an HF account, accepting the
  terms and a read token). Not tested yet. Overture's Foursquare-sourced records matched only 6
  of our places, so coverage may be thin.
- **Public Overpass mirrors** (Kumi, private.coffee, openstreetmap.ru: timeout; mail.ru: 504).
  For OSM data use Geofabrik India zone extracts (105-535 MB each) + osmium, matched offline.
- Found on the way: Daily Max "The Boss Cafe" (Delhi, `kYvzVZiG7tY-0`, `pwZMufxv50g-19`) has
  Google-fallback coordinates of a Boss Cafe in **Karachi** (no country check on Google matches);
  Food Lovers TV parser junk entries `cYKbOWpPEeo-0` ("Note: Closed on Mondays…"),
  `k5VZhQF3hqs-0` ("UG 70A N FF 69A"), `vezw2q2fMbY-0` ("No. 43").
- Prototype scripts were in the session scratchpad (`geo/code/`: pull_overture.py, match.py,
  geocode_nocoord.py); not kept in the repo.

## Transcripts are local only

`data/*/raw/transcripts/`, `data/*/raw/captions_manual/` and `data/*/raw/quote_check.json` are
gitignored and were stripped from history before the first push (2026-11-29): the repo is public
and the transcripts are the creators' full text. The 78 files live only on this machine
(73 dailymax, 5 chrislewis); back them up yourself. A pre-strip bundle was made in a session
scratchpad, which is not durable.

Scripts work with or without them: `extract_queue.py` includes a transcript when present;
`verify_quotes.py` verifies and fixes overrides when the transcript is present, and when it isn't
(CI, a fresh clone) only checks the description and reports, never editing an override. A fresh
clone without transcripts builds byte-identical `site/` and data (tested 2026-11-29).

## Next step: captions downloaded by hand

YouTube blocks automated caption downloads from this machine (see "Caption blocker" below), so
the user is downloading them by hand from subtitle.to (DownSub) in their browser.

- **Checklist:** `data/manual_captions.md`. It lists the 156 India videos without a transcript,
  sorted from title and description: **100 food** (76 chrislewis, 24 dailymax) with subtitle.to
  links, **5 unsure** (no description), **51 skipped** as not about food (massages, hotels,
  shopping, taxis). The user ticks items off as they go.
- **Where files go:** `data/<channel>/raw/captions_manual/<video id>.srt`, English SRT
  (YouTube's auto-translation from Hindi is fine). The folders exist but are empty.
- **To do when files arrive:**
  1. Write a small SRT → transcript converter (none exists yet). It writes
     `data/<channel>/raw/transcripts/<id>.txt` in the same format as `json3_to_text` in
     `scripts/fetch_transcripts.py`: `[mm:ss] text` paragraphs of about 300 characters, with
     repeated lines and `[Music]` dropped. `fetch_transcripts.py` then treats them as cached.
  2. Run the pipeline below for the videos that have transcripts.
  3. Commit `data/manual_captions.md` with the first batch of captions.
- Expect rough quotes: most Chris Lewis captions are auto-generated Hindi machine-translated into
  English.
- Skipped videos have no transcript file, so `fetch_transcripts.py` still counts them as missing.
  That's harmless (it stops at the first 429); the food/not-food split exists only in the checklist.

## Pipeline once transcripts are in

```sh
uv run scripts/extract_queue.py --channel chrislewis --only-with-transcript --max-chars 200000
# reading pass: one agent per data/chrislewis/review/extract_XX.json, rules in docs/extraction.md,
# host "Chris Lewis"; each writes data/chrislewis/overrides/<id>.json
uv run scripts/verify_quotes.py --channel chrislewis
uv run scripts/parse.py --channel chrislewis
uv run scripts/resolve_maps.py --channel chrislewis
set -a; . ./.env; set +a
uv run scripts/check_status.py --channel chrislewis   # Google only; OSM is opt-in (--osm)
uv run scripts/build.py --channel chrislewis
```
Same for dailymax (only videos without an override get queued). Then republish the artifacts,
commit, and rebuild `gh-pages` (see "Publishing / git").

## Caption blocker (why captions are manual)

YouTube answers `429 Too Many Requests` (a "Sorry…" CAPTCHA page) on `/api/timedtext` from this
machine. Video metadata and watching in a browser still work. On 2026-11-21, 5 Chris Lewis
transcripts came through in a short window, then the block returned. All of these failed that day:

| Tried | Result |
|---|---|
| yt-dlp 2026.10.26 (latest stable) and the 2026-11-20 nightly | 429 |
| Signed-in Chrome cookies (`cookiesfrombrowser`, needs `secretstorage`) | 429 |
| `youtube-transcript-api` 1.2.5 | lists tracks; download fails with `IpBlocked` |
| Headless Chrome via Playwright, signed out and signed in, with the player's own `pot` token | 429 |
| Original `hi-orig` track instead of the English translation | 429 |
| Forced over IPv6 (`yt-dlp -6`) | 429 |
| Full yt-dlp setup: `yt-dlp[default,curl-cffi]` (impersonation) + `--js-runtimes node` | 429 |
| YouTube Data API `captions.download` | needs OAuth *and* edit rights on the video; no use for other channels |
| Webshare rotating proxy (`CAPTION_PROXY` in `.env`) | this network can't connect to `p.webshare.io` on port 80 or 1080 |
| subtitle.to / downsub.com from a script | Cloudflare bot check; don't try to get around it. Fine by hand in a browser |

Conclusion: the limit is on this connection, for automated caption requests. Don't retry from
here (it extends the block). Claude Code's auto mode also refuses rate-limit workarounds
(IPv6, impersonation); the user ran those tests in their own shell.

Automated routes that should still work, if manual download gets too slow:
1. **The user's server** (ask for the SSH host; default directory `~/foodlovers-tv`). rsync the
   repo without `.env`, `.venv/` and `data/_work/`, copy `.env` separately (`chmod 600`), and
   install `uv`. Test one video first, then run `fetch_transcripts.py` per channel and rsync
   `data/<ch>/raw/transcripts/` back.
2. **The GitHub Action** once a repo exists (`refresh.sh` already runs the caption step).

For either: install `yt-dlp[default,curl-cffi]` plus a JS runtime (deno, or `--js-runtimes node`);
the project currently installs bare `yt-dlp`, which runs degraded. Set `CAPTION_PROXY` if the
server's IP is blocked too.

`fetch_transcripts.py` stops at the first 429 (exit 2), waits 20–40 s between videos
(`CAPTION_PAUSE_MIN`/`MAX`), caps each run at 25 (`--max`, `CAPTION_MAX`), downloads through
yt-dlp's own session, and honours `CAPTION_PROXY`.

## Published pages (claude.ai artifacts, private)

| Channel | URL | Source file to republish |
|---|---|---|
| foodloverstv | https://claude.ai/code/artifact/5369a681-2330-4f43-90d9-523c237c8675 | `data/foodloverstv/artifact.html` (republished 2026-11-21) |
| markwiens | https://claude.ai/code/artifact/e75c72f6-e9a9-4434-b272-fa4c52abfb71 | `data/markwiens/artifact.html` |
| dailymax | https://claude.ai/code/artifact/43b0e845-6c44-46d6-b48d-b9c78a4d4994 | `data/dailymax/artifact.html` |
| chrislewis | not published yet ("Chris Lewis India Eats", icon `restaurant`) | `data/chrislewis/artifact.html` |

A new session must republish with `url` set to the link above (read it first), not create a new one.

## Publishing / git

- Repo: `git@github.com:bhattisatish/foodies-india.git` (public), pushed over SSH: the gh
  OAuth token lacks the `workflow` scope, so HTTPS pushes touching `.github/workflows/` fail.
- GitHub Pages from `gh-pages` `/`: https://blog.satishbhat.com/foodies-india/ (account custom
  domain; also bhattisatish.github.io/foodies-india/). Pages: `/`, `markwiens/`, `dailymax/`,
  `chrislewis/` (placeholder).
- Secrets `YOUTUBE_API_KEY`, `GOOGLE_MAPS_API_KEY` set; Actions default token is read/write.
- The Action (`refresh.yml`, Mondays 03:30 UTC, or Run workflow) commits data to `main` and
  publishes `site/` to `gh-pages` itself. Pull before working locally.
- Manual `gh-pages` build (if needed): git plumbing with a temporary `GIT_INDEX_FILE`,
  `--work-tree=site`, excluding `template.html`, adding `.nojekyll`, then removing
  `site/.nojekyll` again.

## Keys

`.env` (gitignored, chmod 600):
- `YOUTUBE_API_KEY` and `GOOGLE_MAPS_API_KEY`, both in the same GCP project, restricted by
  API (youtube.googleapis.com / places.googleapis.com), not by IP.
- `CAPTION_PROXY`: Webshare rotating residential proxy URL. Its password was pasted in chat on
  2026-11-21; the user was advised to rotate it.

## Environment quirks on this machine

- ISP DNS blocks `goo.gl`; `resolve_maps.py` resolves it via Google DNS-over-HTTPS + `curl --resolve`.
- OSM Overpass (checked 2026-11-29): reachable, but the public server is at capacity (25-40 s per
  query, 502 "at capacity" on /api/status), answers 406 without a real User-Agent, and asks automated
  users to run their own instance. So OSM lookups are off by default everywhere, CI included
  (`check_status.py --osm` or `OSM_LOOKUPS=1` to turn on; stops after `--osm-budget` s, default 1200,
  or 10 failures in a row). Open/closed status comes from Google Places. The 2026-11-29 CI run spent
  47 min on Food Lovers TV's 730 OSM lookups without finishing 50; it was cancelled.
- One chrislewis place (`maps.app.goo.gl/7sBMxRMWYtDoe9Rp8`) gets 400 from Places text search on
  every run; harmless (one call), not yet fixed.
- Outbound connections to Webshare's proxy ports time out.
- YouTube caption downloads are blocked (above).
- Python only through `uv`.
