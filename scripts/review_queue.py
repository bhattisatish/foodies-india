"""List videos whose heuristic parse is doubtful, for manual/LLM correction.

Writes data/review/<batch>.json: [{id, title, date, text, parsed}] where text is
the trimmed description (+ pinned comment). Corrections go to
data/overrides/<video_id>.json (see OVERRIDE_FORMAT in README).
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import parse  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
_ap = __import__("argparse").ArgumentParser()
_ap.add_argument("batch", nargs="?", type=int, default=40)
parse.add_channel_arg(_ap)
_args = _ap.parse_args()
BATCH = _args.batch
parse.set_channel(_args.channel)


def reasons(video: dict, rests: list[dict], raw: dict) -> list[str]:
    why = []
    nd = video["n_dishes"]
    if video["unassigned_dishes"]:
        why.append("unassigned dishes")
    if nd and not rests:
        why.append("ratings but no restaurant")
    if len(rests) > 1 and nd:
        why.append("multiple restaurants")
    if any(not r["name"] for r in rests):
        why.append("restaurant without name")
    if any(r["name"] and (len(r["name"]) > 60 or r["name"][0].isdigit()) for r in rests):
        why.append("suspicious name")
    text = parse.clean_desc(raw.get("description") or "")
    if not nd and parse.RATING_RE.search(text + (raw.get("pinned_comment") or "")):
        why.append("rating text not parsed")
    for r in rests:
        for d in r["dishes"]:
            if len(d["name"]) > 70 or d["name"].lower().startswith(("rs", "price", "address")):
                why.append("suspicious dish name")
                break
    return sorted(set(why))


def main() -> None:
    queue = []
    for f in sorted(parse.RAW.glob("*.json")):
        raw = json.loads(f.read_text())
        if (parse.OVERRIDES / f.name).exists():
            continue
        video, rests = parse.parse_video(raw)
        why = reasons(video, rests, raw)
        if not why:
            continue
        text = parse.clean_desc(raw.get("description") or "")
        if raw.get("pinned_comment"):
            text += "\n\n--- PINNED COMMENT ---\n" + raw["pinned_comment"]
        queue.append({
            "id": raw["id"], "title": raw["title"], "date": video["date"], "why": why, "text": text.strip(),
            "parsed": [{k: r[k] for k in ("name", "address", "maps_link", "dishes")} for r in rests],
        })
    out = parse.DATA / "review"
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("batch_*.json"):
        old.unlink()
    for i in range(0, len(queue), BATCH):
        (out / f"batch_{i // BATCH:02d}.json").write_text(json.dumps(queue[i:i + BATCH], ensure_ascii=False, indent=1))
    counts: dict[str, int] = {}
    for q in queue:
        for w in q["why"]:
            counts[w] = counts.get(w, 0) + 1
    print(f"{len(queue)} videos need review in {(len(queue) + BATCH - 1) // BATCH} batches: {counts}")


if __name__ == "__main__":
    main()
