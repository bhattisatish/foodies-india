# Food vlog eatery index

Searchable, unofficial indexes of the eateries in four YouTube food channels, each entry linked
to its video, with dishes, prices and whether the place is still open:

| Channel | Page | Published | Ratings |
|---|---|---|---|
| [Food Lovers TV](https://www.youtube.com/@FoodLoversTV) | `site/index.html` | all eateries | Kripal Amanna's scores out of 10 (descriptions) |
| [Mark Wiens](https://www.youtube.com/@MarkWiens) | `site/markwiens/` | India only | verdict labels quoted from descriptions |
| [Daily Max](https://www.youtube.com/@dailymax24) | `site/dailymax/` | India only | verdict labels quoted from captions, linked to the second |
| [Chris Lewis](https://www.youtube.com/@chrismixxlewis) | `site/chrislewis/` | India only | verdict labels quoted from captions |

**Near me** (`site/near/`, built by `scripts/build_near.py` from every channel's `site_data.json`):
uses the phone's location, typed coordinates or a pasted Google Maps link, and lists the places
within 1, 2, 3 or 5 km, nearest first, with directions, the video and a link to the full entry
(`<channel page>#id=<eatery id>`). Repeat visits to one place are merged into one card. Location
needs HTTPS (GitHub Pages has it); it never leaves the browser.

Data for every country is kept in `data/<channel>/`; only the page is limited to India
(`site_country` in `scripts/channels.py`). Each page is a single self-contained HTML file.

**Current state, blockers and next steps: [`docs/STATUS.md`](docs/STATUS.md).**

### Verdict channels

These channels don't score dishes, so each eatery and dish gets a verdict label (Highlight,
Loved it, Good, Mixed, Not for me) taken from the host's own words, with the quote and the
timestamp. Steps: `country.json` (where each video was filmed) → `fetch_transcripts.py`
(English captions for site-country videos) → `extract_queue.py` (reading batches) → a reading
pass following `docs/extraction.md` writes `data/<channel>/overrides/<id>.json` →
`verify_quotes.py` (removes any quote not found in the transcript/description, fixes timestamps).

### Reviewing new videos

`refresh.sh` (and the Action's summary page) lists what needs a human or Claude:
- `data/foodloverstv/review/batch_*.json`: parser unsure → write `data/foodloverstv/overrides/<id>.json`.
- `data/<channel>/review/unclassified.json`: add each video to `data/<channel>/country.json`.
- `data/<channel>/review/extract_*.json`: run the reading pass per `docs/extraction.md`.
Ask Claude: "process the review queue". Then re-run `./scripts/refresh.sh`.

## Refreshing

```sh
./scripts/refresh.sh
```

Fetches new videos for every channel and rebuilds `site/`. Anything listed under
`data/<channel>/review/` needs a review (see above); then run `parse.py` + `build.py` again.

Caption downloads (`fetch_transcripts.py`) are rate-limited by YouTube per IP, and retrying while
limited keeps the block going. The script waits a random 20–40 s between videos
(`CAPTION_PAUSE_MIN`/`CAPTION_PAUSE_MAX`), requests at most 25 videos per run (`--max` or
`CAPTION_MAX`), and stops at the first 429 with exit code 2; re-running continues from the cache.
Set `CAPTION_PROXY` in `.env` to send the requests through a (rotating residential) proxy. If this
machine stays blocked, run the step elsewhere and copy `data/<channel>/raw/transcripts/` back,
or download captions by hand (checklist: `data/manual_captions.md`; SRT files go in
`data/<channel>/raw/captions_manual/` and are converted into `raw/transcripts/`).
Transcripts are a local cache and are never committed (gitignored): the repo is public and they
are the creators' full text. Everything else works without them (see `docs/STATUS.md`).
The YouTube Data API can't help here: `captions.download` only works for the video's owner.
For full-strength yt-dlp, install `yt-dlp[default,curl-cffi]` and a JS runtime (deno, or
`--js-runtimes node`).

## Pipeline

```sh
# every script takes --channel foodloverstv|markwiens|dailymax|chrislewis (default foodloverstv)
uv run scripts/fetch_videos.py             # 1. all channel videos -> data/raw/videos/<id>.json (yt-dlp, no key)
uv run scripts/fetch_videos.py --comments  #    + pinned comment for videos with no ratings in the description
uv run scripts/parse.py                    # 2. descriptions -> data/restaurants.json, data/videos.json
uv run scripts/review_queue.py             # 3. list videos the parser is unsure about -> data/review/batch_*.json
                                           #    (fix them by writing data/overrides/<video_id>.json, then re-run parse.py)
uv run scripts/resolve_maps.py             # 4. Maps short links -> name, coordinates, Google place ids
set -a; . ./.env; set +a
uv run scripts/check_status.py             # 5. Google Places businessStatus + OpenStreetMap match
uv run scripts/build.py                    # 6. merge -> data/site_data.json, site/index.html
```

Every step caches, so re-running only fetches new videos and looks up new places.

* `.env` holds `GOOGLE_MAPS_API_KEY` (Places API (New) key,
  restricted to `places.googleapis.com`). Without it step 5 has no status source unless OSM is
  turned on (`--osm`; off by default because the public Overpass server is at capacity).
* `goo.gl` short links are resolved through Google's DNS-over-HTTPS because some ISPs
  answer `goo.gl` with a block page.

## Data sources

| Field | Source |
|---|---|
| Video list, title, date, views, description | YouTube via yt-dlp (InnerTube API) |
| Dishes, ratings, prices, notes, address, phone | Video description (heuristic parser + reviewed overrides) |
| Coordinates, Google place id | Redirect target of the Maps link in the description |
| Open / closed, Google rating | Google Places API (New) Text Search, biased to those coordinates |
| OSM id, closed tags | OpenStreetMap Overpass API, food places within 150 m (opt-in, `--osm`) |

Status shown on the site: Google `businessStatus` when the Google match is medium/high
confidence; otherwise "Closed" if OSM marks the place disused; otherwise "Status unknown".

## Overrides

`data/overrides/<video_id>.json` replaces the parser output for one video:

```json
{
  "source": "review",
  "note": "optional caveat shown on the site",
  "restaurants": [
    {"name": "…", "address": "…", "phone": "…", "city": "…", "maps_link": "https://maps.app.goo.gl/…",
     "dishes": [{"name": "…", "rating": 8.5, "price": "Rs. 120", "notes": "…"}]}
  ]
}
```

## GitHub (weekly refresh)

`.github/workflows/refresh.yml` runs every Monday 03:30 UTC (and on demand from the Actions tab):
`refresh.sh` → commit `data/` + `site/` to the default branch → publish `site/` to the `gh-pages` branch.
Videos the parser is unsure about are listed in the run's summary page.

After pushing the repo:
1. Add repository secrets `YOUTUBE_API_KEY` (YouTube Data API v3; GitHub runners are often blocked by
   YouTube when scraping) and `GOOGLE_MAPS_API_KEY` (Places API (New)).
2. Settings → Pages → Deploy from branch `gh-pages`, folder `/`.
3. Settings → Actions → General → Workflow permissions: "Read and write".
