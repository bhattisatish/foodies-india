# Food Lovers TV eatery index

A searchable index of every eatery reviewed on the
[Food Lovers TV](https://www.youtube.com/@FoodLoversTV) YouTube channel: the dishes Kripal
Amanna rated (out of 10), the prices quoted, the episode write-up, a link to the video, and
whether the place is still open.

Open `site/index.html` in a browser (it is self-contained, data inlined).

## Refreshing

```sh
./scripts/refresh.sh
```

Fetches new videos and rebuilds `site/index.html`. If it reports videos in `data/review/`, write
corrections to `data/overrides/` (format below) and run `parse.py` + `build.py` again.

## Pipeline

```sh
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

* `.env` holds `GOOGLE_MAPS_API_KEY` (Places API (New) key, project `the GCP project`,
  restricted to `places.googleapis.com`). Without it step 5 runs OSM only.
* `goo.gl` short links are resolved through Google's DNS-over-HTTPS because some ISPs
  answer `goo.gl` with a block page.

## Data sources

| Field | Source |
|---|---|
| Video list, title, date, views, description | YouTube via yt-dlp (InnerTube API) |
| Dishes, ratings, prices, notes, address, phone | Video description (heuristic parser + reviewed overrides) |
| Coordinates, Google place id | Redirect target of the Maps link in the description |
| Open / closed, Google rating | Google Places API (New) Text Search, biased to those coordinates |
| OSM id, closed tags | OpenStreetMap Overpass API, food places within 150 m |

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
