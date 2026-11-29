#!/usr/bin/env bash
# Pull new videos for every channel and rebuild the site. Every step is cached, so only
# new videos are fetched and only new places are looked up on Google/OSM.
set -euo pipefail
cd "$(dirname "$0")/.."
# API keys (YOUTUBE_API_KEY, GOOGLE_MAPS_API_KEY); in CI they come from repository secrets
if [[ -f .env ]]; then set -a; . ./.env; set +a; fi

for ch in foodloverstv markwiens dailymax chrislewis; do
  echo "=== $ch"
  uv run scripts/fetch_videos.py --channel "$ch" --comments
  if [[ "$ch" == foodloverstv ]]; then
    uv run scripts/parse.py --channel "$ch"
    uv run scripts/review_queue.py --channel "$ch"   # videos the parser is unsure about -> data/$ch/review/
  else
    uv run scripts/fetch_transcripts.py --channel "$ch" || echo "captions unavailable right now; continuing"
    uv run scripts/extract_queue.py --channel "$ch"  # new videos needing country + reading pass -> data/$ch/review/
    uv run scripts/verify_quotes.py --channel "$ch"
    uv run scripts/parse.py --channel "$ch"
  fi
  uv run scripts/resolve_maps.py --channel "$ch"
  uv run scripts/check_status.py --channel "$ch"
  uv run scripts/build.py --channel "$ch"
done
uv run scripts/build_near.py   # site/near/: places from every channel by distance

# count with nullglob, not `ls | wc -l`: ls exits 2 when a pattern matches nothing, which under
# `set -o pipefail` would end the script with an error after all the work is done
shopt -s nullglob
batches=(data/*/review/batch_*.json data/*/review/extract_*.json)
lists=(data/*/review/unclassified.json)
shopt -u nullglob
pending=${#batches[@]}
unclassified=0
if (( ${#lists[@]} )); then unclassified=$(jq -s 'map(length) | add // 0' "${lists[@]}"); fi
if [[ "$pending" -gt 0 || "$unclassified" -gt 0 ]]; then
  echo
  echo "Manual follow-up: $pending review batch file(s), $unclassified new video(s) without a country."
  echo "See README > Reviewing new videos."
fi
