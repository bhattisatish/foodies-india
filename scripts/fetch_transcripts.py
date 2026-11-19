"""Download English captions (manual if present, else auto-generated) as plain text.

Only for videos listed in data/<channel>/country.json with the channel's site country
(e.g. India), since transcripts are used for the detailed extraction on those.
Cached in data/<channel>/raw/transcripts/<id>.txt (empty file = no captions available).
Uses yt-dlp (the Data API only serves captions to the video's owner).
"""

import argparse
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import yt_dlp

sys.path.insert(0, str(Path(__file__).parent))
from channels import CHANNELS, add_channel_arg, data_dir  # noqa: E402


PAUSE = float(__import__("os").environ.get("CAPTION_PAUSE", "4"))  # seconds between caption downloads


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


def fetch(client: httpx.Client, vid: str, out: Path) -> str:
    if out.exists():
        return "cached"
    with yt_dlp.YoutubeDL({"quiet": True, "skip_download": True, "no_warnings": True}) as ydl:
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False)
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
    for attempt in range(5):  # the caption endpoint rate-limits bursts; back off and retry
        r = client.get(url)
        if r.status_code != 429:
            break
        time.sleep(int(__import__("os").environ.get("CAPTION_BACKOFF", "30")) * (attempt + 1))
    r.raise_for_status()
    out.write_text(json3_to_text(r.json()))
    time.sleep(PAUSE)
    return "ok"


def main() -> None:
    ap = argparse.ArgumentParser()
    add_channel_arg(ap)
    ap.add_argument("--workers", type=int, default=1)
    args = ap.parse_args()
    data = data_dir(args.channel)
    want = CHANNELS[args.channel]["site_country"]
    countries = json.loads((data / "country.json").read_text())
    ids = [v for v, c in countries.items() if not want or c.get("country") == want]
    outdir = data / "raw" / "transcripts"
    outdir.mkdir(parents=True, exist_ok=True)
    stats: dict[str, int] = {}
    with httpx.Client(timeout=60) as client, ThreadPoolExecutor(args.workers) as pool:
        def job(v):
            try:
                return fetch(client, v, outdir / f"{v}.txt")
            except Exception as e:  # noqa: BLE001
                print(f"ERR {v}: {str(e)[:150]}", file=sys.stderr, flush=True)
                return "error"
        for res in pool.map(job, ids):
            stats[res] = stats.get(res, 0) + 1
    print(f"{args.channel}: {len(ids)} videos -> {stats}")


if __name__ == "__main__":
    main()
