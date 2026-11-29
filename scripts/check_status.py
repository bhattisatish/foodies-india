"""Look up each restaurant's current status.

* Google Places API (New) Text Search, biased to the coordinates from the
  video's Maps link -> businessStatus, Google rating, place id.
  Needs GOOGLE_MAPS_API_KEY (skipped otherwise).
* OpenStreetMap Overpass (opt-in: --osm or OSM_LOOKUPS=1): food amenities within 150 m with a
  similar name -> OSM id, plus lifecycle tags (disused:/was:/closed) when present. Off by default:
  the public Overpass server is at capacity (25-40 s per query in Nov 2026) and asks automated
  users to run their own instance. When on, a run stops after --osm-budget seconds or after
  10 failures in a row; the cache is kept and the next run continues.

Results cached in data/raw/status_google.json and data/raw/status_osm.json.
"""

import argparse
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from math import asin, cos, radians, sin, sqrt
from pathlib import Path

import httpx

from channels import CHANNELS, add_channel_arg, data_dir

ROOT = Path(__file__).resolve().parent.parent
DATA = data_dir("foodloverstv")
RAW = DATA / "raw"
G_CACHE = RAW / "status_google.json"
O_CACHE = RAW / "status_osm.json"
FIELDS = ",".join(
    "places." + f for f in [
        "id", "displayName", "businessStatus", "formattedAddress", "location",
        "rating", "userRatingCount", "googleMapsUri", "primaryTypeDisplayName",
    ]
)


def dist_m(a_lat, a_lng, b_lat, b_lng) -> float:
    dlat, dlng = radians(b_lat - a_lat), radians(b_lng - a_lng)
    h = sin(dlat / 2) ** 2 + cos(radians(a_lat)) * cos(radians(b_lat)) * sin(dlng / 2) ** 2
    return 2 * 6371000 * asin(sqrt(h))


def norm(s: str) -> str:
    s = s.lower()
    for w in ["restaurant", "hotel", "the ", "bakery", "cafe", "café", "&", "'", "’", "."]:
        s = s.replace(w, " ")
    return " ".join(s.split())


def name_sim(a: str, b: str) -> float:
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    if a in b or b in a:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


def key_of(r: dict) -> str:
    """Stable per-place key, so re-parsing (which renumbers rows) keeps the cache valid."""
    return r.get("maps_link") or f"{(r.get('name') or '').strip().lower()}|{(r.get('address') or '').strip().lower()}"


def google_lookup(client: httpx.Client, api_key: str, r: dict) -> dict:
    name = r.get("gmaps_name") or r.get("name") or ""
    body: dict = {"textQuery": f"{name}, {r.get('address') or r.get('city') or ''}".strip(", ")}
    if r.get("lat") is not None:
        body["locationBias"] = {"circle": {"center": {"latitude": r["lat"], "longitude": r["lng"]}, "radius": 300.0}}
    for attempt in range(6):  # default quota is per-minute; back off on 429
        resp = client.post(
            "https://places.googleapis.com/v1/places:searchText",
            headers={"X-Goog-Api-Key": api_key, "X-Goog-FieldMask": FIELDS},
            json=body,
        )
        if resp.status_code != 429:
            break
        time.sleep(15 * (attempt + 1))
    resp.raise_for_status()
    places = resp.json().get("places", [])
    best, best_score = None, -1.0
    for p in places[:5]:
        pname = p.get("displayName", {}).get("text", "")
        sim = max(name_sim(pname, name), name_sim(pname, r.get("name") or ""))
        d = None
        if r.get("lat") is not None and p.get("location"):
            d = dist_m(r["lat"], r["lng"], p["location"]["latitude"], p["location"]["longitude"])
        score = sim + (1.0 if d is not None and d < 75 else 0.5 if d is not None and d < 400 else 0)
        if score > best_score:
            best, best_score, best_d, best_sim = p, score, d, sim
    if not best:
        return {"match": None}
    if r.get("lat") is None:  # matched on name + address text only
        confidence = "high" if best_sim >= 0.85 else "medium" if best_sim >= 0.6 else "low"
    else:
        confidence = "high" if best_score >= 1.6 else "medium" if best_score >= 1.0 else "low"
    return {
        "match": {
            "place_id": best["id"],
            "name": best.get("displayName", {}).get("text"),
            "business_status": best.get("businessStatus"),
            "address": best.get("formattedAddress"),
            "rating": best.get("rating"),
            "rating_count": best.get("userRatingCount"),
            "maps_uri": best.get("googleMapsUri"),
            "type": best.get("primaryTypeDisplayName", {}).get("text"),
            "distance_m": round(best_d) if best_d is not None else None,
            "lat": (best.get("location") or {}).get("latitude"),
            "lng": (best.get("location") or {}).get("longitude"),
            "name_similarity": round(best_sim, 2),
        },
        "confidence": confidence,
    }


OVERPASS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]
FOOD = "restaurant|cafe|fast_food|bar|pub|food_court|ice_cream|biergarten"


def osm_lookup(client: httpx.Client, r: dict) -> dict:
    lat, lng = r["lat"], r["lng"]
    q = f"""[out:json][timeout:25];
(
  nwr(around:150,{lat},{lng})[amenity~"^({FOOD})$"][name];
  nwr(around:150,{lat},{lng})[shop~"^(bakery|confectionery|pastry|deli|butcher)$"][name];
  nwr(around:150,{lat},{lng})["disused:amenity"];
  nwr(around:150,{lat},{lng})["was:amenity"];
);
out center tags;"""
    last: Exception | None = None
    for attempt in range(6):
        url = OVERPASS[attempt % len(OVERPASS)]
        try:
            resp = client.post(url, data={"data": q})
        except httpx.TransportError as e:
            last = e
            time.sleep(3)
            continue
        if resp.status_code in (429, 502, 503, 504):
            last = RuntimeError(f"{url}: HTTP {resp.status_code}")
            time.sleep(5 * (attempt + 1))
            continue
        resp.raise_for_status()
        time.sleep(1)  # be polite to the public instance
        break
    else:
        raise last or RuntimeError("overpass failed")
    best, best_sim = None, 0.0
    names = [n for n in (r.get("name"), r.get("gmaps_name")) if n] or [""]
    for el in resp.json().get("elements", []):
        t = el.get("tags", {})
        cand = t.get("name") or t.get("disused:name") or t.get("was:name") or t.get("old_name") or ""
        sim = max(name_sim(cand, n) for n in names)
        if sim > best_sim:
            best, best_sim = el, sim
    if not best or best_sim < 0.6:
        return {"match": None}
    t = best["tags"]
    closed = any(k.startswith(("disused:", "was:", "abandoned:")) for k in t) or t.get("opening_hours") == "closed"
    return {
        "match": {
            "osm_url": f"https://www.openstreetmap.org/{best['type']}/{best['id']}",
            "name": t.get("name") or t.get("disused:name") or t.get("was:name"),
            "closed": closed,
            "cuisine": t.get("cuisine"),
            "opening_hours": t.get("opening_hours"),
            "name_similarity": round(best_sim, 2),
        }
    }


def run(cache_path: Path, items: list[dict], fn, workers: int,
        budget_s: float | None = None, max_fail_streak: int | None = None) -> None:
    """Look up items not yet cached (or cached as errors). Optional time budget and failure
    cut-off stop the run early; whatever was looked up is saved either way."""
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    todo = [r for r in items if key_of(r) not in cache or "error" in cache[key_of(r)]]
    print(f"{cache_path.name}: {len(todo)} to look up", flush=True)
    start, streak, stop = time.monotonic(), 0, threading.Event()

    def job(r):
        if stop.is_set():
            return key_of(r), None
        try:
            return key_of(r), fn(r)
        except Exception as e:  # noqa: BLE001
            return key_of(r), {"error": str(e)[:300]}

    with ThreadPoolExecutor(workers) as pool:
        for i, (k, v) in enumerate(pool.map(job, todo), 1):
            if v is None:  # skipped after a stop
                continue
            cache[k] = v
            streak = streak + 1 if "error" in v else 0
            if not stop.is_set():
                if max_fail_streak and streak >= max_fail_streak:
                    print(f"  {streak} failures in a row; stopping this run (last: {v['error'][:120]})", flush=True)
                    stop.set()
                elif budget_s and time.monotonic() - start > budget_s:
                    print(f"  time budget ({budget_s:.0f} s) used after {i} lookups; the rest next run", flush=True)
                    stop.set()
            if i % 50 == 0:
                cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=1))
                print(f"  {i}/{len(todo)}", flush=True)
    cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=1))
    errs = sum(1 for v in cache.values() if "error" in v)
    print(f"  done ({errs} errors)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-google", action="store_true")
    ap.add_argument("--osm", action="store_true", default=os.environ.get("OSM_LOOKUPS") == "1",
                    help="also look up OpenStreetMap (off by default; env OSM_LOOKUPS=1)")
    ap.add_argument("--skip-osm", action="store_true", help="no-op, OSM is off unless --osm (kept for old commands)")
    ap.add_argument("--osm-budget", type=float, default=float(os.environ.get("OSM_BUDGET_S", "1200")),
                    help="stop OSM lookups after this many seconds (default 1200, env OSM_BUDGET_S)")
    add_channel_arg(ap)
    args = ap.parse_args()
    global DATA, RAW, G_CACHE, O_CACHE
    DATA = data_dir(args.channel)
    RAW, G_CACHE, O_CACHE = DATA / "raw", DATA / "raw" / "status_google.json", DATA / "raw" / "status_osm.json"
    items = json.loads((DATA / "restaurants.json").read_text())
    links = json.loads((RAW / "maps_links.json").read_text()) if (RAW / "maps_links.json").exists() else {}
    for r in items:
        ml = links.get(r.get("maps_link") or "", {})
        r["lat"], r["lng"], r["gmaps_name"] = ml.get("lat"), ml.get("lng"), ml.get("gmaps_name")
    items = [r for r in items if r.get("name") or r.get("gmaps_name") or r.get("address")]
    want = CHANNELS[args.channel]["site_country"]
    if want:  # only places that will be published; the rest stay in the data without lookups
        vcountry = {v["id"]: v.get("country") for v in json.loads((DATA / "videos.json").read_text())}
        items = [r for r in items if (r.get("country") or vcountry.get(r["video_id"])) == want]
    headers = {"User-Agent": "foodlovers-tv-index/0.1 (personal research script)"}
    with httpx.Client(headers=headers, timeout=60) as client:
        key = os.environ.get("GOOGLE_MAPS_API_KEY")
        if key and not args.skip_google:
            run(G_CACHE, items, lambda r: google_lookup(client, key, r), workers=2)
        elif not args.skip_google:
            print("GOOGLE_MAPS_API_KEY not set; skipping Google Places")
        if args.osm and not args.skip_osm:
            goog = json.loads(G_CACHE.read_text()) if G_CACHE.exists() else {}
            for r in items:  # fall back to Google's coordinates when the video link didn't resolve
                g = goog.get(key_of(r), {})
                if r.get("lat") is None and g.get("confidence") in ("high", "medium") and g["match"].get("lat"):
                    r["lat"], r["lng"] = g["match"]["lat"], g["match"]["lng"]
            with_coords = [r for r in items if r.get("lat") is not None]
            run(O_CACHE, with_coords, lambda r: osm_lookup(client, r), workers=1,
                budget_s=args.osm_budget, max_fail_streak=10)


if __name__ == "__main__":
    main()
