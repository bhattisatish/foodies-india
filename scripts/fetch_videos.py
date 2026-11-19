"""Fetch metadata (description, date, views, …) for every video on the channel.

With YOUTUBE_API_KEY set, uses the YouTube Data API v3 (reliable from CI, where
YouTube often blocks scrapers). Otherwise uses yt-dlp, which talks to YouTube's
InnerTube API with no key.
Results are cached per video in data/raw/videos/<id>.json, so re-runs only
fetch new videos. Pass --comments to also fetch the pinned comment for videos
whose description has no ratings.
"""

import argparse
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import httpx
import yt_dlp

from channels import CHANNELS, add_channel_arg, data_dir

ROOT = Path(__file__).resolve().parent.parent
DATA = data_dir("foodloverstv")
RAW = DATA / "raw" / "videos"
CHANNEL = "https://www.youtube.com/@FoodLoversTV/videos"
CHANNEL_ID = "UC-Lq6oBPTgTXT_K-ylWL6hg"


def set_channel(slug: str) -> None:
    global DATA, RAW, CHANNEL, CHANNEL_ID
    c = CHANNELS[slug]
    DATA, CHANNEL_ID = data_dir(slug), c["id"]
    RAW, CHANNEL = DATA / "raw" / "videos", f"https://www.youtube.com/{c['handle']}/videos"
YT_API = "https://www.googleapis.com/youtube/v3"
KEEP = [
    "id", "title", "description", "upload_date", "timestamp", "duration",
    "view_count", "like_count", "comment_count", "thumbnail", "tags",
    "categories", "webpage_url", "location", "chapters",
]
RATING_RE = re.compile(r"\d+(?:\.\d+)?\s*/\s*10")


def list_ids() -> list[str]:
    opts = {"extract_flat": True, "quiet": True, "skip_download": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(CHANNEL, download=False)
    return [e["id"] for e in info["entries"]]


def fetch(vid: str, comments: bool) -> str:
    out = RAW / f"{vid}.json"
    existing = json.loads(out.read_text()) if out.exists() else None
    if existing and (not comments or "pinned_comment" in existing):
        return "cached"
    if existing and comments and RATING_RE.search(existing.get("description") or ""):
        return "cached"  # description already has ratings; no need for comments
    opts = {"quiet": True, "skip_download": True, "no_warnings": True}
    if comments:
        opts["getcomments"] = True
        opts["extractor_args"] = {
            "youtube": {"comment_sort": ["top"], "max_comments": ["20", "20", "0", "0"]}
        }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False)
    rec = {k: info.get(k) for k in KEEP}
    if comments:
        pinned = [c for c in info.get("comments") or [] if c.get("is_pinned")]
        rec["pinned_comment"] = pinned[0]["text"] if pinned else None
    elif existing and "pinned_comment" in existing:
        rec["pinned_comment"] = existing["pinned_comment"]
    out.write_text(json.dumps(rec, ensure_ascii=False, indent=1))
    return "fetched"


def iso_duration(d: str) -> int:
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", d or "")
    if not m:
        return 0
    dd, h, mi, se = (int(x or 0) for x in m.groups())
    return ((dd * 24 + h) * 60 + mi) * 60 + se


def api_fetch(key: str) -> None:
    """Data API path: uploads playlist -> new ids -> videos.list (50 per call, ~1 quota unit each)."""
    with httpx.Client(timeout=30) as c:
        ids, token = [], None
        while True:
            r = c.get(f"{YT_API}/playlistItems", params={
                "part": "contentDetails", "playlistId": "UU" + CHANNEL_ID[2:], "maxResults": 50,
                "key": key, **({"pageToken": token} if token else {})})
            r.raise_for_status()
            j = r.json()
            ids += [i["contentDetails"]["videoId"] for i in j["items"]]
            token = j.get("nextPageToken")
            if not token:
                break
        print(f"{len(ids)} uploads on channel (API)", flush=True)
        skip_file = DATA / "raw" / "skipped_ids.json"  # Shorts/streams already seen
        skipped = set(json.loads(skip_file.read_text())) if skip_file.exists() else set()
        new = [v for v in ids if not (RAW / f"{v}.json").exists() and v not in skipped]
        print(f"{len(new)} new", flush=True)
        for i in range(0, len(new), 50):
            r = c.get(f"{YT_API}/videos", params={
                "part": "snippet,contentDetails,statistics,liveStreamingDetails", "id": ",".join(new[i:i + 50]), "key": key})
            r.raise_for_status()
            for v in r.json()["items"]:
                sn, st = v["snippet"], v.get("statistics", {})
                dur = iso_duration(v["contentDetails"].get("duration", ""))
                text = f"{sn['title']} {sn.get('description', '')}".lower()
                if sn.get("liveBroadcastContent") not in (None, "none") or "liveStreamingDetails" in v or dur <= 180 \
                        or "#shorts" in text:
                    skipped.add(v["id"])  # live/upcoming streams and Shorts (not on the channel's Videos tab)
                    continue
                rec = {
                    "id": v["id"], "title": sn["title"], "description": sn.get("description", ""),
                    "upload_date": sn["publishedAt"][:10].replace("-", ""), "timestamp": None,
                    "duration": iso_duration(v["contentDetails"].get("duration", "")),
                    "view_count": int(st["viewCount"]) if "viewCount" in st else None,
                    "like_count": int(st["likeCount"]) if "likeCount" in st else None,
                    "comment_count": int(st["commentCount"]) if "commentCount" in st else None,
                    "thumbnail": (sn.get("thumbnails", {}).get("high") or {}).get("url"),
                    "tags": sn.get("tags"), "categories": None,
                    "webpage_url": f"https://www.youtube.com/watch?v={v['id']}", "location": None, "chapters": None,
                    "pinned_comment": None,  # the Data API does not expose which comment is pinned
                    "fetched_via": "youtube-data-api",
                }
                (RAW / f"{v['id']}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1))
        skip_file.write_text(json.dumps(sorted(skipped)))
        print(f"{len(skipped)} Shorts/streams skipped in total", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--comments", action="store_true")
    ap.add_argument("--workers", type=int, default=8)
    add_channel_arg(ap)
    args = ap.parse_args()
    set_channel(args.channel)
    RAW.mkdir(parents=True, exist_ok=True)
    if key := os.environ.get("YOUTUBE_API_KEY"):
        api_fetch(key)
        return
    ids = list_ids()
    print(f"{len(ids)} videos on channel", flush=True)
    (DATA / "raw" / "video_ids.json").write_text(json.dumps(ids))
    done = errors = 0
    with ThreadPoolExecutor(args.workers) as pool:
        futs = {pool.submit(fetch, v, args.comments): v for v in ids}
        for f in as_completed(futs):
            done += 1
            try:
                f.result()
            except Exception as e:  # noqa: BLE001 - keep going, report at end
                errors += 1
                print(f"ERR {futs[f]}: {e}", file=sys.stderr, flush=True)
            if done % 50 == 0:
                print(f"{done}/{len(ids)} ({errors} errors)", flush=True)
    print(f"done: {done} videos, {errors} errors")


if __name__ == "__main__":
    main()
