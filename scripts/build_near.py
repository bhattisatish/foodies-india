"""Build site/near/index.html: one "near me" page across every channel.

Reads data/<channel>/site_data.json (written by build.py, so run that first), keeps the places
that have coordinates, and inlines a compact copy into site/near_template.html. The page finds
the viewer's location (or takes typed coordinates / a pasted Google Maps link) and lists the
places within 1-3 km, nearest first.
"""

import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).parent))
from build import FOOD_TYPE_RE  # noqa: E402
from channels import CHANNELS, data_dir  # noqa: E402


def norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def best_name(names: list[str]) -> str:
    """Cleanest spelling among repeat visits: no stray URL or "Tag-" prefix, not ALL CAPS."""
    def clean(n: str) -> str:
        return re.sub(r"\s*https?://\S+", "", re.sub(r"^Tag-\s*", "", n)).strip() or n
    cands = [clean(n) for n in names]
    return max(cands, key=lambda n: (not n.isupper(), -cands.index(n)))


LEVELS = {5: "Highlight", 4: "Loved it", 3: "Good", 2: "Mixed", 1: "Not for me"}


def main() -> None:
    chans, places, videos = [], {}, {}
    for slug, ch in CHANNELS.items():
        f = data_dir(slug) / "site_data.json"
        if not f.exists():
            print(f"{slug}: no site_data.json yet (run build.py --channel {slug}); skipped")
            continue
        d = json.loads(f.read_text())
        mode = d["mode"]
        chans.append({"slug": slug, "name": ch["name"], "host": ch["host"], "mode": mode,
                      "page": "../" if slug == "foodloverstv" else f"../{slug}/"})
        n = 0
        for r in d["restaurants"]:
            if r.get("lat") is None or r.get("lng") is None or not r.get("name"):
                continue
            rated = sorted((x for x in r["dishes"] if x.get("r") is not None), key=lambda x: -x["r"])
            top = [[x["n"], x["r"]] for x in rated[:3]] or [[x["n"], None] for x in r["dishes"][:3]]
            if mode == "score":
                rating = f"{r['best']:g}/10" if r.get("best") is not None else None
            else:
                rating = r.get("verdict") or (LEVELS.get(r["best"]) if r.get("best") else None)
            v = d["videos"].get(r["v"]) or {}
            videos[r["v"]] = [v.get("t"), v.get("d")]
            ep = {"c": len(chans) - 1, "id": r["id"], "v": r["v"], "ts": r.get("ts"), "rt": rating,
                  "rs": r.get("best"), "top": top, "q": r.get("q"), "d": v.get("d") or ""}
            # one entry per place: repeat visits (same Google place, or same name within ~100 m) merge
            # (Google's place only when it is a food business: stalls matched to "Juhu Beach" or a
            # market stay separate)
            cid = re.search(r"cid=(\d+)", r.get("gmaps") or "")
            if cid and FOOD_TYPE_RE.search(f"{r.get('gtype') or ''} {r.get('gname') or ''}"):
                key = f"cid:{cid.group(1)}"
            else:
                key = f"{norm(r['name'])}@{r['lat']:.3f},{r['lng']:.3f}"
            n += 1
            if key in places:
                places[key]["eps"].append(ep)
                places[key]["names"].append(r["name"])
                continue
            places[key] = {
                "names": [r["name"]],
                "w": ", ".join(x for x in (r.get("area"), r.get("city")) if x) or r.get("state") or "",
                "la": round(r["lat"], 6), "lo": round(r["lng"], 6), "s": r["status"],
                "gm": r.get("gmaps") or r.get("maps"), "eps": [ep],
            }
        print(f"{slug}: {n} of {len(d['restaurants'])} places have coordinates")
    out_places = list(places.values())
    for pl in out_places:
        pl["eps"].sort(key=lambda e: e["d"], reverse=True)  # latest visit first
        pl["n"] = best_name(pl.pop("names"))
    merged = sum(len(pl["eps"]) - 1 for pl in out_places)
    print(f"{len(out_places)} places after merging {merged} repeat visits")
    places = out_places
    data = {"generated": date.today().isoformat(), "channels": chans, "places": places, "videos": videos}
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    tpl = (ROOT / "site" / "near_template.html").read_text()
    out = ROOT / "site" / "near" / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(tpl.replace("/*__DATA__*/null", blob))
    print(f"{out.relative_to(ROOT)}: {len(places)} places, {len(blob) / 1e6:.2f} MB of data")


if __name__ == "__main__":
    main()
