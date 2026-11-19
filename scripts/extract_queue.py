"""Build reading batches for the detailed (description + transcript) extraction.

For channels with a site country (e.g. India), every video in that country without an
override yet goes into data/<channel>/review/extract_XX.json with its title, date,
description (boilerplate links removed, map links kept) and transcript. The extraction
rules are in docs/extraction.md; results go to data/<channel>/overrides/<id>.json.
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from channels import CHANNELS, add_channel_arg, data_dir  # noqa: E402

KEEP_LINK = re.compile(r"maps\.app\.goo\.gl|goo\.gl/maps|google\.[a-z.]+/maps|g\.page|share\.google|g\.co/kgs")


def trim_description(d: str, limit: int = 6000) -> str:
    lines = []
    for l in (d or "").replace("\r", "").split("\n"):
        if re.search(r"https?://", l) and not KEEP_LINK.search(l):
            l = re.sub(r"https?://\S+", "", l).strip(" :-–|►🔗")
            if len(l) < 25:
                continue  # social/merch link lines
        lines.append(l)
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()[:limit]


def main() -> None:
    ap = argparse.ArgumentParser()
    add_channel_arg(ap)
    ap.add_argument("--max-chars", type=int, default=260_000, help="approx size per batch")
    ap.add_argument("--only-with-transcript", action="store_true", help="skip videos whose transcript isn't downloaded yet")
    args = ap.parse_args()
    data = data_dir(args.channel)
    want = CHANNELS[args.channel]["site_country"]
    countries = json.loads((data / "country.json").read_text())
    out = data / "review"
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("extract_*.json"):
        old.unlink()
    # new videos the country pass hasn't seen yet: list them so a reviewer classifies them first
    seen = set(countries)
    unclassified = []
    for f in sorted((data / "raw" / "videos").glob("*.json")):
        if f.stem not in seen:
            v = json.loads(f.read_text())
            unclassified.append({"id": v["id"], "title": v["title"], "date": v["upload_date"]})
    (out / "unclassified.json").write_text(json.dumps(unclassified, ensure_ascii=False, indent=1))
    items = []
    for vid, c in sorted(countries.items()):
        if want and c.get("country") != want:
            continue
        if (data / "overrides" / f"{vid}.json").exists():
            continue
        v = json.loads((data / "raw" / "videos" / f"{vid}.json").read_text())
        tf = data / "raw" / "transcripts" / f"{vid}.txt"
        if args.only_with_transcript and not tf.exists():
            continue
        items.append({
            "id": vid, "title": v["title"], "date": v["upload_date"], "duration_s": v.get("duration"),
            "place_hint": c.get("place"),
            # without a transcript the description is all there is, so keep it whole
            "description": trim_description(v.get("description"), 6000 if tf.exists() and tf.stat().st_size else 20000),
            "transcript": tf.read_text() if tf.exists() else "",
        })
    batches, cur, size = [], [], 0
    for it in items:
        n = len(it["description"]) + len(it["transcript"])
        if cur and size + n > args.max_chars:
            batches.append(cur)
            cur, size = [], 0
        cur.append(it)
        size += n
    if cur:
        batches.append(cur)
    for i, b in enumerate(batches):
        (out / f"extract_{i:02d}.json").write_text(json.dumps(b, ensure_ascii=False, indent=1))
    no_tx = sum(1 for it in items if not it["transcript"])
    print(f"{args.channel}: {len(items)} videos in {len(batches)} batches ({no_tx} without transcript); "
          f"{len(unclassified)} new videos need a country (review/unclassified.json)")


if __name__ == "__main__":
    main()
