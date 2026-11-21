"""Download English captions (manual if present, else auto-generated) as plain text.

Only for videos listed in data/<channel>/country.json with the channel's site country
(e.g. India), since transcripts are used for the detailed extraction on those.
Cached in data/<channel>/raw/transcripts/<id>.txt (empty file = no captions available).
Uses yt-dlp (the Data API only serves captions to the video's owner).

YouTube rate-limits the caption endpoint per IP, and retrying while limited keeps the block
going. So: one video at a time, a random 20-40 s pause between videos, at most --max videos
per run, and the run stops at the first 429 (exit code 2). Cached files are never re-fetched,
so re-running continues where it stopped. CAPTION_PROXY (e.g. a rotating residential proxy
URL) routes all requests through that proxy.
"""

import argparse
import json
import os
import random
import re
import sys
import time
from pathlib import Path

import yt_dlp
import yt_dlp.networking.exceptions

sys.path.insert(0, str(Path(__file__).parent))
from channels import CHANNELS, add_channel_arg, data_dir  # noqa: E402


# seconds between videos, picked at random in this range
PAUSE_MIN = float(os.environ.get("CAPTION_PAUSE_MIN", "20"))
PAUSE_MAX = float(os.environ.get("CAPTION_PAUSE_MAX", "40"))


def json3_to_text(j: dict) -> str:
    """json3 caption events -> '[mm:ss] text' lines, one per ~sentence chunk, no repeats."""
    out, last = [], ""
    for ev in j.get("events", []):
        segs = ev.get("segs")
        if not segs:
            continue
        t = "".join(s.get("utf8", "") for s in segs).replace("\n", " ").strip()
        t = re.sub(r"\s+", " ", t)
        if not t or t == last or t in ("[Music]", "[Applause]"):
            continue
        last = t
        ms = ev.get("tStartMs", 0)
        out.append(f"[{ms // 60000:02d}:{ms // 1000 % 60:02d}] {t}")
    # merge into ~20 s paragraphs to keep it compact
    merged, cur, cur_start = [], [], None
    for line in out:
        stamp, text = line[:7], line[8:]
        if cur_start is None:
            cur_start = stamp
        cur.append(text)
        if sum(len(x) for x in cur) > 300:
            merged.append(f"{cur_start} {' '.join(cur)}")
            cur, cur_start = [], None
    if cur:
        merged.append(f"{cur_start} {' '.join(cur)}")
    return "\n".join(merged)


class Blocked(Exception):
    """YouTube refused a request with 429: this IP is rate-limited, so stop the whole run."""


def fetch(ydl: yt_dlp.YoutubeDL, vid: str, out: Path) -> str:
    try:
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False)
    except yt_dlp.utils.DownloadError as e:
        if "429" in str(e):
            raise Blocked(str(e)) from e
        raise
    tracks = None
    for src in (info.get("subtitles") or {}, info.get("automatic_captions") or {}):
        for lang in ("en", "en-US", "en-GB", "en-orig", "en-IN"):
            if lang in src:
                tracks = src[lang]
                break
        if tracks:
            break
    url = next((t["url"] for t in tracks or [] if t.get("ext") == "json3"), None)
    if not url:
        out.write_text("")
        return "none"
    # through yt-dlp's own session, so the proxy and headers match the page request
    try:
        body = ydl.urlopen(url).read()
    except yt_dlp.networking.exceptions.HTTPError as e:
        if e.status == 429:
            raise Blocked(f"429 on captions for {vid}") from e
        raise
    out.write_text(json3_to_text(json.loads(body)))
    return "ok"


def main() -> None:
    ap = argparse.ArgumentParser()
    add_channel_arg(ap)
    ap.add_argument("--max", type=int, default=int(os.environ.get("CAPTION_MAX", "25")),
                    help="most videos to request per run (default 25, env CAPTION_MAX)")
    args = ap.parse_args()
    data = data_dir(args.channel)
    want = CHANNELS[args.channel]["site_country"]
    countries = json.loads((data / "country.json").read_text())
    ids = [v for v, c in countries.items() if not want or c.get("country") == want]
    outdir = data / "raw" / "transcripts"
    outdir.mkdir(parents=True, exist_ok=True)
    todo = [v for v in ids if not (outdir / f"{v}.txt").exists()]
    opts = {"quiet": True, "skip_download": True, "no_warnings": True, "ignore_no_formats_error": True}
    if os.environ.get("CAPTION_PROXY"):
        opts["proxy"] = os.environ["CAPTION_PROXY"]
    stats: dict[str, int] = {"cached": len(ids) - len(todo)}
    blocked = False
    with yt_dlp.YoutubeDL(opts) as ydl:
        for i, v in enumerate(todo[: args.max]):
            if i:
                time.sleep(random.uniform(PAUSE_MIN, PAUSE_MAX))
            try:
                res = fetch(ydl, v, outdir / f"{v}.txt")
            except Blocked as e:
                print(f"STOP {v}: rate-limited by YouTube ({str(e)[:120]}); not retrying", file=sys.stderr, flush=True)
                blocked = True
                break
            except Exception as e:  # noqa: BLE001
                print(f"ERR {v}: {str(e)[:150]}", file=sys.stderr, flush=True)
                res = "error"
            stats[res] = stats.get(res, 0) + 1
            print(f"{v}: {res}", flush=True)
    left = sum(1 for v in ids if not (outdir / f"{v}.txt").exists())
    print(f"{args.channel}: {len(ids)} videos -> {stats}; {left} still without a transcript")
    if blocked:
        sys.exit(2)


if __name__ == "__main__":
    main()
