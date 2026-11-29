"""Merge parsed restaurants, resolved Maps links and status lookups into the site.

Writes data/site_data.json and site/index.html (template + inlined data, so the
page works from file://, any static host, or as a single-file artifact).
"""

import json
import re
import argparse
import sys
from difflib import SequenceMatcher
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).parent))
from channels import CHANNELS, add_channel_arg, data_dir  # noqa: E402

LEVELS = {5: "Highlight", 4: "Loved it", 3: "Good", 2: "Mixed", 1: "Not for me"}

CITY_ALIASES = {
    "bangalore": "Bengaluru", "bengaluru": "Bengaluru", "mysore": "Mysuru", "mysuru": "Mysuru",
    "mangalore": "Mangaluru", "mangaluru": "Mangaluru", "bombay": "Mumbai", "madras": "Chennai",
    "calcutta": "Kolkata", "new delhi": "Delhi", "panaji": "Panjim", "trivandrum": "Thiruvananthapuram",
    "calicut": "Kozhikode", "cochin": "Kochi", "ernakulam": "Kochi", "pondicherry": "Puducherry",
}
STATES = (
    "Karnataka|Tamil Nadu|Kerala|Maharashtra|Delhi|Telangana|Andhra Pradesh|Goa|West Bengal|Uttar Pradesh|"
    "Rajasthan|Gujarat|Punjab|Madhya Pradesh|Odisha|Puducherry|Bihar|Haryana|Assam|Meghalaya|Sikkim|"
    "Jammu and Kashmir|Himachal Pradesh|Uttarakhand|Chhattisgarh|Jharkhand"
)


FOOD_TYPE_RE = re.compile(
    r"restaurant|caf[eé]|bakery|food|sweet|tea|coffee|dhaba|mess|bar\b|pub|eatery|ice cream|juice|snack|meal|"
    r"biryani|diner|canteen|confection|dessert|hotel|stall|kitchen|deli|chaat|pizza|burger|brew|dining",
    re.I,
)


def trusted(g: dict, conf: str | None) -> bool:
    """Use a Google match only when the name agrees, or it is a nearby food business with a similar name."""
    if not g or conf not in ("high", "medium"):
        return False
    sim, dist = g.get("name_similarity") or 0, g.get("distance_m")
    food = bool(FOOD_TYPE_RE.search(f"{g.get('type') or ''} {g.get('name') or ''}"))
    if sim >= 0.6:
        return food or sim >= 0.85
    return sim >= 0.43 and dist is not None and dist <= 30 and food


def load(p: Path, default):
    return json.loads(p.read_text()) if p.exists() else default


COUNTRIES = {"Thailand", "Singapore", "Malaysia", "Sri Lanka", "Nepal", "Bhutan", "United Arab Emirates", "UAE",
             "Indonesia", "Vietnam", "United Kingdom", "United States", "Australia", "Japan", "Maldives"}
STATE_ALIASES = {"pondicherry": "Puducherry", "new delhi": "Delhi", "orissa": "Odisha", "j&k": "Jammu and Kashmir"}
STATE_RE = re.compile(rf"\b({STATES}|Pondicherry|New Delhi|Orissa)\b", re.I)


def state_of(*addresses: str | None) -> str | None:
    """First Indian state named in the addresses (Google's formatted address first), else the foreign country."""
    for a in addresses:
        if not a:
            continue
        # the state sits near the end ("…, Bengaluru, Karnataka 560009, India"); scan from the right
        hits = list(STATE_RE.finditer(a))
        if hits:
            st = hits[-1].group(1)
            st = STATE_ALIASES.get(st.lower(), st)
            return next((x for x in STATES.split("|") if x.lower() == st.lower()), st)
        last = a.rsplit(",", 1)[-1].strip()
        if last in COUNTRIES:
            return last  # abroad: "…, Bangkok 10110, Thailand"
    return None


def city_from_google(addr: str | None) -> str | None:
    """'…, Gandhi Nagar, Bengaluru, Karnataka 560009, India' -> 'Bengaluru'."""
    if not addr:
        return None
    parts = [p.strip() for p in addr.split(",")]
    for i, p in enumerate(parts):
        if re.match(rf"^({STATES})\b", p) and i > 0:
            return re.sub(r"\s*\d{6}$", "", parts[i - 1])
    if len(parts) >= 3 and parts[-1] not in ("India",):
        # abroad: "…, Bangkok 10110, Thailand" -> Bangkok
        return re.sub(r"\s*\d{4,6}$", "", parts[-2]).strip() or None
    return None


def norm_city(c: str | None) -> str | None:
    if not c:
        return None
    c = re.sub(r"\s+", " ", c).strip(" .")
    return CITY_ALIASES.get(c.lower(), c)


def site_path(slug: str) -> Path:
    return ROOT / "site" / ("index.html" if slug == "foodloverstv" else f"{slug}/index.html")


def main() -> None:
    ap = argparse.ArgumentParser()
    add_channel_arg(ap)
    slug = ap.parse_args().channel
    ch = CHANNELS[slug]
    DATA = data_dir(slug)
    RAW = DATA / "raw"
    want_country = ch["site_country"]
    rests = load(DATA / "restaurants.json", [])
    videos = {v["id"]: v for v in load(DATA / "videos.json", [])}
    links = load(RAW / "maps_links.json", {})
    goog = load(RAW / "status_google.json", {})
    osm = load(RAW / "status_osm.json", {})

    def key_of(r: dict) -> str:  # must match check_status.key_of
        return r.get("maps_link") or f"{(r.get('name') or '').strip().lower()}|{(r.get('address') or '').strip().lower()}"

    out = []
    hidden = 0
    for r in rests:
        vid = videos.get(r["video_id"], {})
        ml = links.get(r.get("maps_link") or "", {})
        k = key_of(r)
        g = (goog.get(k) or {}).get("match") or {}
        gconf = (goog.get(k) or {}).get("confidence")
        if not trusted(g, gconf):
            g, gconf = {}, None
        o = (osm.get(k) or {}).get("match") or {}
        status, source = "UNKNOWN", None
        if g.get("business_status") and gconf in ("high", "medium"):
            status, source = g["business_status"], "google"
        elif o.get("closed"):
            status, source = "CLOSED_PERMANENTLY", "osm"
        elif g and not g.get("business_status") and gconf == "high":
            status, source = "UNKNOWN", "google"
        name = (r.get("name") or "").split(";")[0].strip() or ml.get("gmaps_name") or g.get("name")
        if name and g.get("name"):
            a, b = name.lower(), g["name"].lower()
            if not (a in b or b in a) and SequenceMatcher(None, a, b).ratio() < 0.45:
                # parsed name is probably an address fragment; the Maps link pointed at Google's place
                name = g["name"]
        country = r.get("country") or vid.get("country")
        if g.get("address", "").endswith(", India"):
            country = "India"
        if want_country and country != want_country:
            hidden += 1  # kept in data/<slug>/restaurants.json, not published
            continue
        dishes = r.get("dishes") or []
        ratings = [d["rating"] for d in dishes if d.get("rating") is not None]
        out.append({
            "id": r["id"],
            "v": r["video_id"],
            "name": name,
            "gname": g.get("name") if g.get("name") and g.get("name") != name else None,
            "address": r.get("address") or g.get("address"),
            "phone": r.get("phone"),
            "city": norm_city(city_from_google(g.get("address")) if gconf in ("high", "medium") else None)
            or norm_city(r.get("city")) or norm_city(vid.get("place")),
            "state": r.get("state") or state_of(g.get("address"), r.get("address"), ml.get("gmaps_address")),
            "area": r.get("area"),
            "verdict": r.get("verdict"), "q": r.get("quote"), "ts": r.get("t"),
            "lat": ml.get("lat") or (g.get("lat") if gconf in ("high", "medium") else None),
            "lng": ml.get("lng") or (g.get("lng") if gconf in ("high", "medium") else None),
            "maps": r.get("maps_link"),
            "gmaps": g.get("maps_uri") if gconf in ("high", "medium") else None,
            "status": status,
            "status_src": source,
            "grating": g.get("rating") if gconf in ("high", "medium") else None,
            "gcount": g.get("rating_count") if gconf in ("high", "medium") else None,
            "gtype": g.get("type") if gconf in ("high", "medium") else None,
            "osm": o.get("osm_url"),
            "_key": (g.get("place_id") if gconf in ("high", "medium") else None) or ml.get("cid")
            or f"{(name or '').lower().strip()}|{(r.get('city') or '').lower()}",
            "cuisine": o.get("cuisine"),
            "dishes": [
                {k: v for k, v in {"n": d["name"], "r": d.get("rating"), "p": d.get("price"), "t": d.get("notes"),
                                   "q": d.get("quote"), "ts": d.get("t")}.items() if v is not None}
                for d in dishes
            ],
            "best": max(ratings) if ratings else {v: k for k, v in LEVELS.items()}.get(r.get("verdict")),
            "avg": round(sum(ratings) / len(ratings), 2) if ratings else None,
        })

    # fill missing states from other eateries in the same city
    city_state: dict[str, dict[str, int]] = {}
    for r in out:
        if r["city"] and r["state"]:
            city_state.setdefault(r["city"], {}).setdefault(r["state"], 0)
            city_state[r["city"]][r["state"]] += 1
    for r in out:
        if not r["state"] and r["city"] in city_state:
            r["state"] = max(city_state[r["city"]].items(), key=lambda kv: kv[1])[0]

    # same place reviewed in several episodes -> cross-link
    groups: dict[str, list[dict]] = {}
    for r in out:
        if r["name"]:
            groups.setdefault(r.pop("_key"), []).append(r)
        else:
            r.pop("_key")
    for g in groups.values():
        if len({x["v"] for x in g}) > 1:
            for r in g:
                r["also"] = [x["id"] for x in g if x["v"] != r["v"]]
    used = {r["v"] for r in out}
    vids = {
        vid: {
            "t": v["title"], "d": v["date"], "views": v.get("views"), "dur": v.get("duration"),
            "s": v.get("summary"), "src": v.get("ratings_source"),
            "rerun": v.get("rerun") or None, "filmed": v.get("filmed_year"), "note": v.get("note"),
        }
        for vid, v in videos.items() if vid in used
    }
    mode = "score" if slug == "foodloverstv" else "verdict"
    data = {
        "generated": date.today().isoformat(),
        "slug": slug,
        "mode": mode,  # score: dishes rated out of 10; verdict: levels 1-5 from the host's own words
        "levels": LEVELS if mode == "verdict" else None,
        "channel": f"https://www.youtube.com/{ch['handle']}",
        "channel_name": ch["name"],
        "host": ch["host"],
        "country": want_country,
        "n_videos_scanned": len(videos),
        "restaurants": out,
        "videos": vids,
    }
    (DATA / "site_data.json").write_text(json.dumps(data, ensure_ascii=False, indent=1))
    tpl = (ROOT / "site" / "template.html").read_text()
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    title = "Rated Eats Index" if slug == "foodloverstv" else f"{ch['name']} {want_country or ''} Eats".replace("  ", " ")
    page = tpl.replace("/*__DATA__*/null", blob).replace("__TITLE__", title)
    # standalone document for static hosting (GitHub Pages, file://)
    head = (
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
        '<link rel="icon" href="data:,">\n'
        '<style>:root{padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px)}'
        'body{margin:0}img{max-width:100%}[hidden]{display:none!important}</style>\n'
    )
    i = page.index("<div class=\"wrap\">")
    out_path = site_path(slug)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    # links between the channel pages (static site only; an artifact has no sibling pages)
    rel = "" if slug == "foodloverstv" else "../"
    nav = " · ".join(
        f'<a href="{rel}{"" if s2 == "foodloverstv" else s2 + "/"}index.html"'
        + (' aria-current="page"' if s2 == slug else "") + f">{c2['name']}</a>"
        for s2, c2 in CHANNELS.items()
    ) + f' · <a href="{rel}near/index.html">Near me</a>'
    static = page.replace("<!--NAV-->", f'<nav class="chnav" aria-label="Channels">{nav}</nav>')
    out_path.write_text(head + static[:i] + "</head>\n<body>\n" + static[i:] + "\n</body>\n</html>\n")
    # fragment for hosts that supply their own document skeleton (claude.ai artifact)
    (DATA / "artifact.html").write_text(page)
    st = {}
    for r in out:
        st[r["status"]] = st.get(r["status"], 0) + 1
    print(f"{len(out)} restaurants from {len(vids)} videos; status: {st}"
          + (f"; {hidden} outside {want_country} kept in data only" if want_country else ""))
    print(f"{out_path.relative_to(ROOT)}: {len(blob) / 1e6:.2f} MB of data")


if __name__ == "__main__":
    main()
