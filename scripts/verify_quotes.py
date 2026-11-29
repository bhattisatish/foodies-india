"""Check that every verdict quote in data/<channel>/overrides/ really is in the video.

A quote passes when its words appear (case/punctuation-insensitive, allowing small caption
differences) in the transcript or description. If a timestamp is given and the quote is in
the transcript, the stamp must be within 90 s of where it was found; otherwise the stamp is
corrected. Quotes that can't be found are removed and their verdicts marked unverified.

Transcripts are a local-only cache (gitignored, not in the repo). For a video without a local
transcript file (always in CI or a fresh clone; also channels verified from descriptions, like
markwiens), quotes are only checked against the description and reported, never edited: a quote
not in the description goes to report["unverified_items"] instead of being removed.

Writes data/<channel>/raw/quote_check.json (a report, gitignored) and updates the override files
in place.
"""

import argparse
import json
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from channels import add_channel_arg, data_dir  # noqa: E402


def words(s: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", s.lower())


def to_sec(ts: str | None) -> int | None:
    if not ts or not re.fullmatch(r"\d{1,2}(:\d{2}){1,2}", ts.strip()):
        return None
    return sum(int(x) * 60 ** i for i, x in enumerate(reversed(ts.strip().split(":"))))


def fmt(sec: int) -> str:
    return f"{sec // 3600}:{sec // 60 % 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60:02d}:{sec % 60:02d}"


def index_transcript(tx: str) -> tuple[list[str], list[int]]:
    """Flatten transcript to words, remembering each word's paragraph start time."""
    ws, times = [], []
    for line in tx.splitlines():
        m = re.match(r"\[(\d+):(\d{2})\]\s*(.*)", line)
        if not m:
            continue
        t = int(m.group(1)) * 60 + int(m.group(2))
        for w in words(m.group(3)):
            ws.append(w)
            times.append(t)
    return ws, times


def find(q: list[str], ws: list[str]) -> int | None:
    """Index in ws where quote q best matches (>= 0.8 similarity), else None."""
    if not q or not ws:
        return None
    n = len(q)
    key = " ".join(q)
    first = set(q[:3])
    best, best_i = 0.0, None
    for i in range(0, max(1, len(ws) - n + 1)):
        if ws[i] not in first and i + 1 < len(ws) and ws[i + 1] not in first:
            continue
        cand = " ".join(ws[i:i + n])
        r = SequenceMatcher(None, key, cand).ratio()
        if r > best:
            best, best_i = r, i
            if r > 0.97:
                break
    return best_i if best >= 0.8 else None


def main() -> None:
    ap = argparse.ArgumentParser()
    add_channel_arg(ap)
    args = ap.parse_args()
    data = data_dir(args.channel)
    report = {"checked": 0, "ok": 0, "retimed": 0, "removed": 0, "unverified": 0, "removed_items": [], "unverified_items": []}
    for f in sorted((data / "overrides").glob("*.json")):
        o = json.loads(f.read_text())
        if o.get("source") != "transcript":
            continue
        vid = f.stem
        tf = data / "raw" / "transcripts" / f"{vid}.txt"
        have_tx = tf.exists()  # local-only cache; without it, check and report but never edit
        tx = tf.read_text() if have_tx else ""
        ws, times = index_transcript(tx)
        raw = json.loads((data / "raw" / "videos" / f"{vid}.json").read_text())
        dws = words(raw.get("description") or "")
        changed = False
        targets = []
        for r in o.get("restaurants", []):
            targets.append(r)
            targets += r.get("dishes", [])
        for t in targets:
            q = t.get("quote")
            if not q:
                continue
            report["checked"] += 1
            qw = words(q)
            i = find(qw, ws)
            if i is not None:
                found = times[i]
                given = to_sec(t.get("t"))
                if given is None or abs(given - found) > 90:
                    t["t"] = fmt(found)
                    report["retimed"] += 1
                    changed = True
                report["ok"] += 1
            elif find(qw, dws) is not None:
                t["t"] = None  # quote is from the description
                report["ok"] += 1
                changed = True
            elif not have_tx:
                report["unverified"] += 1  # may be in the transcript we don't have here
                report["unverified_items"].append({"video": vid, "quote": q})
            else:
                report["removed"] += 1
                report["removed_items"].append({"video": vid, "quote": q})
                t["quote"], t["t"] = None, None
                t["verdict_unverified"] = True
                changed = True
        if changed and have_tx:
            f.write_text(json.dumps(o, ensure_ascii=False, indent=1))
    (data / "raw" / "quote_check.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
    print(f"{args.channel}: {report['checked']} quotes, {report['ok']} found, "
          f"{report['retimed']} timestamps corrected, {report['removed']} removed (not in transcript), "
          f"{report['unverified']} unverified (no local transcript, not in description)")


if __name__ == "__main__":
    main()
