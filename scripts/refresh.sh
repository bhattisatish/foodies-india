#!/usr/bin/env bash
# Pull new videos and rebuild the site. Every step is cached, so only new
# videos are fetched and only new places are looked up on Google/OSM.
set -euo pipefail
cd "$(dirname "$0")/.."
# API keys (YOUTUBE_API_KEY, GOOGLE_MAPS_API_KEY); in CI they come from repository secrets
if [[ -f .env ]]; then set -a; . ./.env; set +a; fi

uv run scripts/fetch_videos.py --comments   # new videos (+ pinned comment when the description has no ratings)
uv run scripts/parse.py
uv run scripts/review_queue.py              # anything the parser is unsure about -> data/review/
uv run scripts/resolve_maps.py
uv run scripts/check_status.py
uv run scripts/build.py

if compgen -G "data/review/batch_*.json" >/dev/null; then
  echo
  echo "Some new videos need a manual check: see data/review/batch_*.json."
  echo "Write corrections to data/overrides/<video_id>.json, then run: uv run scripts/parse.py && uv run scripts/build.py"
fi
