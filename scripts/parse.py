"""Parse cached video metadata into restaurants + rated dishes.

Input : data/raw/videos/*.json  (from fetch_videos.py)
        data/overrides/*.json   (optional manual/LLM corrections, keyed by video id)
Output: data/restaurants.json, data/videos.json

Heuristics (descriptions span ~10 years of formats):
* Text is cut at boilerplate (support/membership/subscribe sections).
* A rating is "N/10" (also "N.N /10", "N out of 10").  Its dish is the first
  line of the paragraph the rating sits in, or the text on the same line
  ("Dish - 8/10").  A "Rs." line in the paragraph is the price; other lines
  are tasting notes.
* Each Google Maps link (maps.app.goo.gl, goo.gl/maps, google.com/maps)
  anchors one restaurant.  Its name/address come from the address line
  ("ADDRESS - Name, street…", "📍 Details:\\nName, street…", "Name\\nAddress: …").
* With several restaurants, a dish goes to the restaurant whose name heading
  most recently preceded it; the address section is excluded from that scan.
"""

import argparse
import json
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).parent))
from channels import add_channel_arg, data_dir  # noqa: E402

DATA = data_dir("foodloverstv")
RAW = DATA / "raw" / "videos"
OVERRIDES = DATA / "overrides"


def set_channel(slug: str) -> None:
    global DATA, RAW, OVERRIDES
    DATA = data_dir(slug)
    RAW, OVERRIDES = DATA / "raw" / "videos", DATA / "overrides"

RATING_RE = re.compile(r"(?<![\d.])(\d{1,2}(?:\.\d{1,2})?)\s*(?:/|out of)\s*10(?![\d])", re.I)
MAPS_RE = re.compile(
    r"https?://(?:maps\.app\.goo\.gl/[\w-]++(?!\.\.\.|…)|goo\.gl/maps/[\w-]++(?!\.\.\.|…)|g\.page/[\w-]+(?:/\w+)?|g\.co/kgs/[\w-]+|share\.google/[\w-]+|(?:www\.)?google\.[a-z.]+/maps[^\s)]*|maps\.google\.[a-z.]+[^\s)]*)"
)
PRICE_RE = re.compile(r"(?:₹|\bRs\.?|\bINR)\s*\d", re.I)
PHONE_RE = re.compile(r"(?:tel|ph|phone|mob|contact)\s*[:;.\-]?\s*(\+?[\d][\d\s/,\-]{6,}\d)", re.I)
CUT_MARKERS = [  # everything after these is channel boilerplate
    "❤️ SUPPORT", "SUPPORT FOOD LOVERS", "If you enjoyed this video, please consider supporting",
    "Our vision at Food Lovers TV", "More Ways to Follow Us",
]
DROP_PARA_RE = re.compile(  # boilerplate paragraphs that can appear before the details
    r"(Subscribe To our second channel|youtube\.com/(?:c/|channel/|playlist)|patreon\.com|^🔗|instagram\.com|"
    r"please do subscribe|help us grow|LIKE, SHARE and SUBSCRIBE|Video time ?stamps|^\s*\d{1,2}:\d{2}\s)",
    re.I | re.M,
)
ADDR_LABEL_RE = re.compile(
    r"^\s*(?:📍\s*)?(?:details|address(?:es)?|location(?: tag)?|google maps|maps?|where)\s*[:\-–]*\s*",
    re.I,
)
SKIP_HEAD_RE = re.compile(
    r"^(?:what (?:i|we) (?:ate|had|tried)|happy eating|kripal amanna|gourmet on the road|food lovers tv|note|ps\b|"
    r"timings?|address|location|details|tel|phone|google maps|📍|#|http|rs\.?\s*\d|₹|\d+(?:\.\d+)?\s*/\s*10)",
    re.I,
)
STATE_RE = re.compile(
    r"\b(Karnataka|Tamil Nadu|Kerala|Maharashtra|Delhi|Telangana|Andhra Pradesh|Goa|West Bengal|Uttar Pradesh|"
    r"Rajasthan|Gujarat|Punjab|Madhya Pradesh|Odisha|Puducherry|Pondicherry|Bihar|Haryana|Assam|Meghalaya|"
    r"Sikkim|Jammu|Himachal Pradesh|Uttarakhand|Chhattisgarh|Jharkhand|Nagaland|Manipur|Mizoram|Tripura|"
    r"Arunachal Pradesh|Singapore|Malaysia|Sri Lanka|Dubai|Thailand|Nepal)\b"
)


def clean_desc(d: str) -> str:
    d = d.replace("\r", "")
    cut = len(d)
    for m in CUT_MARKERS:
        i = d.find(m)
        if 0 < i < cut:
            cut = i
    d = d[:cut]
    paras = re.split(r"\n\s*\n", d)
    keep = []
    for para in paras:
        if DROP_PARA_RE.search(para) and not MAPS_RE.search(para) and not RATING_RE.search(para):
            continue
        if MAPS_RE.search(para):  # keep the address but drop stray boilerplate lines in it
            para = "\n".join(l for l in para.split("\n") if not DROP_PARA_RE.search(l) or MAPS_RE.search(l))
        keep.append(para)
    return "\n\n".join(keep)


SIGNOFF_RE = re.compile(r"^(happy eating|kripal amanna|gourmet on the road|food lovers tv|team fltv|ps\.?\b|p\.s\.)", re.I)


def summary_of(text: str) -> str | None:
    """The narrative write-up: prose paragraphs, minus hashtags, SEO keyword lists, dishes and sign-offs."""
    out = []
    for _, lines in paragraphs(text):
        para = " ".join(lines)
        if para.startswith("#") or RATING_RE.search(para) or MAPS_RE.search(para) or SIGNOFF_RE.match(para):
            continue
        if re.match(r"^(what (i|we) (ate|had)|details|address|location|timings?|note)\b", para, re.I):
            continue
        words = para.split()
        if len(words) < 12:
            continue
        # SEO keyword lists: lots of commas, almost no sentence punctuation, mostly lowercase
        if para.count(",") > len(words) / 5 and para.count(". ") < 2:
            continue
        out.append("\n".join(lines))
    return "\n\n".join(out) or None


def paragraphs(text: str) -> list[tuple[int, list[str]]]:
    """Return (char offset, lines) for blank-line separated paragraphs."""
    out, pos = [], 0
    for block in re.split(r"(\n\s*\n)", text):
        if block.strip() and not re.fullmatch(r"\n\s*\n", block):
            lines = [l.strip() for l in block.split("\n") if l.strip()]
            out.append((pos, lines))
        pos += len(block)
    return out


def to_float(s: str) -> float | None:
    try:
        v = float(s)
    except ValueError:
        return None
    return v if 0 <= v <= 10 else None


def strip_bullets(s: str) -> str:
    return re.sub(r"^[\s\-–•*·:>\d.)]*(?=[A-Za-z])", "", s).strip(" -–:|,")


def parse_dishes(text: str) -> list[dict]:
    dishes = []
    for off, lines in paragraphs(text):
        rating_idx = [i for i, l in enumerate(lines) if RATING_RE.search(l)]
        if not rating_idx:
            continue
        # A paragraph can hold several "Dish\nRs\n8/10" groups without blank lines
        # between them; split into groups ending at each rating line, but when the
        # rating is the first line of a paragraph, the dish header is above it.
        groups: list[list[str]] = []
        start = 0
        for k, ri in enumerate(rating_idx):
            line = lines[ri]
            before = RATING_RE.split(line)[0].strip(" -–:|")
            same_line_name = bool(re.search(r"[A-Za-z]{3}", before)) and not PRICE_RE.match(before)
            if same_line_name:
                if start < ri:  # anything above belongs to the previous group or is notes
                    if groups:
                        groups[-1].extend(lines[start:ri])
                    else:
                        groups.append(lines[start:ri])
                        groups[-1].append("\x00")  # marker: no rating, drop later
                groups.append(lines[ri:ri + 1])
                start = ri + 1
            else:
                groups.append(lines[start:ri + 1])
                start = ri + 1
        if start < len(lines) and groups:
            # trailing notes after last rating (e.g. "Dish\n8/10\nRs. 120\nnotes")
            groups[-1].extend(lines[start:])
        for g in groups:
            if "\x00" in g:
                continue
            dish = build_dish(g)
            if dish:
                dish["offset"] = off + sum(len(x) for x in lines[: lines.index(g[0])]) if g[0] in lines else off
                dishes.append(dish)
    return dishes


def build_dish(lines: list[str]) -> dict | None:
    rating = None
    name = None
    price = []
    notes = []
    for l in lines:
        m = RATING_RE.search(l)
        if m and rating is None:
            rating = to_float(m.group(1))
            before = l[: m.start()].strip(" -–:|")
            after = l[m.end():].strip(" -–:|;,")
            if re.search(r"[A-Za-z]{3}", before) and not PRICE_RE.match(before):
                # "Dish - Rs 120 - 8/10" -> split price out of the name part
                pm = PRICE_RE.search(before)
                if pm:
                    price.append(before[pm.start():].strip(" -–:|"))
                    before = before[: pm.start()]
                name = name or strip_bullets(before)
            if after:
                (price if PRICE_RE.search(after) else notes).append(after)
            continue
        if PRICE_RE.search(l) and len(l) < 160:
            price.append(l)
        elif name is None and not SKIP_HEAD_RE.match(l) and len(l) <= 90:
            name = strip_bullets(l)
        else:
            notes.append(l)
    if rating is None or not name:
        return None
    if SKIP_HEAD_RE.match(name) or len(name) < 2:
        return None
    return {
        "name": name,
        "rating": rating,
        "price": "; ".join(price) or None,
        "notes": " ".join(notes) or None,
    }


def guess_city(address: str | None) -> str | None:
    if not address:
        return None
    m = STATE_RE.search(address)
    if not m:
        return None
    parts = [p.strip() for p in re.split(r"[,;]", address[: m.start()]) if p.strip()]
    for p in reversed(parts):
        if re.search(r"[A-Za-z]{3}", p) and not re.search(r"\d{3}", p):
            return re.sub(r"\s+\d+$", "", p)
    return None


def parse_restaurants(text: str, title: str) -> list[dict]:
    """Find restaurants anchored on Maps links (or ADDRESS lines when no link)."""
    lines = text.split("\n")
    rests = []
    for i, line in enumerate(lines):
        links = MAPS_RE.findall(line)
        if not links:
            continue
        for link in links:
            link = link.rstrip(".,;)")
            # address: same line before the link, else the nearest preceding
            # non-empty line(s) that are not the restaurant header
            same = MAPS_RE.split(line)[0].rstrip(" (")
            same = re.sub(r"(?:google maps|location tag|maps?|location)\s*[:\-–]*\s*$", "", same, flags=re.I).strip(" ;,-–:")
            addr_lines = []
            if re.search(r"\d|,", same) and len(same) > 15:
                addr_lines.append(same)
            j = i - 1
            while j >= 0 and len(addr_lines) < 3:
                l = lines[j].strip()
                if not l:
                    if addr_lines:
                        break
                    j -= 1
                    continue
                if MAPS_RE.search(l) or RATING_RE.search(l):
                    break
                addr_lines.insert(0, l)
                if re.search(r"(?:details|address|📍)", l, re.I) or "," in l:
                    if ADDR_LABEL_RE.match(l) and ADDR_LABEL_RE.sub("", l).strip() == "":
                        break
                    if l.count(",") >= 2:
                        # name may sit on the line above the address ("ADDRESS: Hotel Sagar\n<street…>")
                        above = lines[j - 1].strip() if j > 0 else ""
                        if above and len(above) < 70 and "," not in above and not MAPS_RE.search(above) \
                                and not RATING_RE.search(above) and not PRICE_RE.search(above) and not SKIP_HEAD_RE.match(ADDR_LABEL_RE.sub("", above) or "#"):
                            addr_lines.insert(0, above)
                        break
                j -= 1
            name, address, header = None, None, None
            # header line directly above the address (plum-cake style)
            for k, l in enumerate(addr_lines):
                body = ADDR_LABEL_RE.sub("", l).strip()
                if not body:
                    continue
                if body.count(",") >= 2 or PHONE_RE.search(body) or re.search(r"\d{6}|\d{3} \d{3}", body):
                    address = body
                    if k > 0:
                        header = ADDR_LABEL_RE.sub("", addr_lines[k - 1]).strip() or None
                    break
            if address:
                head = address.split(",")[0].strip()
                labelled = re.match(r"^\s*address", next((l for l in addr_lines if address in l or l.endswith(address)), ""), re.I)
                if header and not PRICE_RE.search(header) and not labelled and len(header) < 70:
                    name = header
                elif header and labelled and not PRICE_RE.search(header) and len(header) < 70 and not re.match(r"^\d", head):
                    name = header
                elif not re.match(r"^[\d#]", head) and len(head) < 70:
                    name = head
                elif header and len(header) < 70 and not PRICE_RE.search(header):
                    name = header
            # "• CCBC Café https://maps…" (places-featured lists): the text before the link is the name
            if not name and not address and same and len(same) < 70 and same.count(",") < 2 and not PHONE_RE.search(same):
                name = strip_bullets(same) or None
            phone = None
            if address and (pm := PHONE_RE.search(address)):
                phone = pm.group(1).strip(" ,/-")
                address = address[: pm.start()].strip(" ;,")
            rests.append({"name": name, "address": address, "phone": phone, "maps_link": link, "line": i})
    if not rests:
        # older episodes: "ADDRESS - Name, street, city; tel" with no link
        for i, line in enumerate(lines):
            m = re.match(r"^\s*(?:📍\s*)?address(?:es)?\s*[:\-–]+\s*(.*)$", line, re.I)
            if m:
                body = m.group(1).strip() or (lines[i + 1].strip() if i + 1 < len(lines) else "")
                if not body:
                    continue
                phone = None
                if pm := PHONE_RE.search(body):
                    phone = pm.group(1).strip(" ,/-")
                    body = body[: pm.start()].strip(" ;,")
                head = body.split(",")[0].strip()
                rests.append({"name": head if len(head) < 70 else None, "address": body, "phone": phone, "maps_link": None, "line": i})
    # de-duplicate identical links
    seen, out = set(), []
    for r in rests:
        k = r["maps_link"] or r["address"]
        if k in seen:
            continue
        seen.add(k)
        out.append(r)
    return out


def assign(dishes: list[dict], rests: list[dict], text: str) -> None:
    """Attach dishes to restaurants (in place)."""
    if not rests:
        return
    if len(rests) == 1:
        rests[0]["dishes"] = dishes
        return
    for r in rests:
        r["dishes"] = []
    # where does each restaurant's name appear as a heading before its address block?
    first_addr_line = min(r["line"] for r in rests)
    head_text = "\n".join(text.split("\n")[: max(0, first_addr_line - 2)])
    positions = []
    for idx, r in enumerate(rests):
        if not r["name"]:
            continue
        nm = r["name"].lower()
        best = None
        for m in re.finditer(r"^.*$", head_text, re.M):
            l = m.group(0).strip().lower()
            if not l or len(l) > 90 or RATING_RE.search(l):
                continue
            sim = 1.0 if (nm in l or (l in nm and len(l) > 4)) else SequenceMatcher(None, nm, l).ratio()
            if sim >= 0.75:
                best = m.start()  # keep last heading occurrence before dishes? use first
                break
        if best is not None:
            positions.append((best, idx))
    positions.sort()
    for d in dishes:
        owner = None
        for pos, idx in positions:
            if pos <= d["offset"]:
                owner = idx
        if owner is None:
            # dish appears after the address section (plum-cake style) -> nearest preceding address line
            dline = text[: d["offset"]].count("\n")
            prev = [r for r in rests if r["line"] <= dline]
            nxt = [r for r in rests if r["line"] > dline]
            if prev and dline > first_addr_line:
                owner = rests.index(prev[-1])
            elif nxt and not positions:
                owner = None
        if owner is None:
            rests[0].setdefault("unassigned", []).append(d)
        else:
            rests[owner]["dishes"].append(d)


FILMED_RE = re.compile(r"(?:filmed|shot|recorded)\s+(?:in|during|back in)\s+(?:\w+\s+)?((?:19|20)\d{2})", re.I)
RERUN_RE = re.compile(r"\b(throwback|re-?run|re-?telecast|from the archives?|special telecast)\b", re.I)


def filming_info(title: str, desc: str, upload_date: str | None) -> dict:
    """Throwback/rerun episodes: the review is older than the upload date."""
    text = f"{title}\n{desc}"
    m = FILMED_RE.search(text)
    filmed = m.group(1) if m else None
    if not filmed and re.search(r"filmed (?:last year|a year ago)", text, re.I) and upload_date:
        filmed = str(int(upload_date[:4]) - 1)
    return {"rerun": bool(RERUN_RE.search(text)), "filmed_year": filmed}


def parse_video(v: dict) -> tuple[dict, list[dict]]:
    desc = v.get("description") or ""
    text = clean_desc(desc)
    pinned = v.get("pinned_comment") or ""
    dishes = parse_dishes(text)
    source = "description"
    if not dishes and RATING_RE.search(pinned):
        dishes = parse_dishes(pinned)
        source = "pinned_comment"
    rests = parse_restaurants(text, v["title"])
    if not rests and pinned:
        rests = parse_restaurants(pinned, v["title"])
    assign(dishes, rests, text if source == "description" else pinned)
    unassigned = []
    for r in rests:
        unassigned += r.pop("unassigned", [])
    video = {
        "id": v["id"],
        "title": v["title"],
        "url": f"https://www.youtube.com/watch?v={v['id']}",
        "date": f"{v['upload_date'][:4]}-{v['upload_date'][4:6]}-{v['upload_date'][6:]}" if v.get("upload_date") else None,
        "views": v.get("view_count"),
        "likes": v.get("like_count"),
        "duration": v.get("duration"),
        "thumbnail": f"https://i.ytimg.com/vi/{v['id']}/mqdefault.jpg",
        "summary": summary_of(text),
        **filming_info(v["title"], desc, v.get("upload_date")),
        "ratings_source": source if dishes else None,
        "n_restaurants": len(rests),
        "n_dishes": len(dishes),
        "unassigned_dishes": [{k: d[k] for k in ("name", "rating", "price", "notes")} for d in unassigned],
    }
    out = []
    for n, r in enumerate(rests):
        ds = r.get("dishes", [])
        out.append({
            "id": f"{v['id']}-{n}",
            "video_id": v["id"],
            "name": r["name"],
            "address": r["address"],
            "phone": r["phone"],
            "city": guess_city(r["address"]),
            "maps_link": r["maps_link"],
            "dishes": [{k: d[k] for k in ("name", "rating", "price", "notes")} for d in ds],
        })
    return video, out


VERDICTS = {  # verdict label -> sortable level, for channels that don't score out of 10
    "Highlight": 5, "Loved it": 4, "Good": 3, "Mixed": 2, "Not for me": 1,
}


def norm_dish(d: dict) -> dict:
    out = {k: d.get(k) for k in ("name", "rating", "price", "notes")}
    if d.get("verdict") in VERDICTS:
        out["verdict"] = d["verdict"]
        out["rating"] = VERDICTS[d["verdict"]] if d.get("rating") is None else d["rating"]
    for k in ("quote", "t"):
        if d.get(k):
            out[k] = d[k]
    return out


def apply_override(vid: str, video: dict, rests: list[dict]) -> tuple[dict, list[dict]]:
    f = OVERRIDES / f"{vid}.json"
    if not f.exists():
        return video, rests
    o = json.loads(f.read_text())
    if "restaurants" in o:
        rests = []
        for n, r in enumerate(o["restaurants"]):
            rec = {
                "id": f"{vid}-{n}", "video_id": vid, "name": r.get("name"), "address": r.get("address"),
                "phone": r.get("phone"), "city": r.get("city") or guess_city(r.get("address")),
                "maps_link": r.get("maps_link"), "dishes": [norm_dish(d) for d in r.get("dishes", [])],
            }
            for k in ("area", "state", "country", "quote", "t"):
                if r.get(k):
                    rec[k] = r[k]
            if r.get("verdict") in VERDICTS:
                rec["verdict"] = r["verdict"]
            rests.append(rec)
        video["n_restaurants"] = len(rests)
        video["n_dishes"] = sum(len(r["dishes"]) for r in rests)
        video["unassigned_dishes"] = []
        video["override"] = o.get("source", "manual")
        video["note"] = o.get("note")
        for k in ("country", "place", "summary"):
            if o.get(k):
                video[k] = o[k]
    return video, rests


def main() -> None:
    ap = argparse.ArgumentParser()
    add_channel_arg(ap)
    set_channel(ap.parse_args().channel)
    videos, restaurants = [], []
    cfile = DATA / "country.json"  # {video_id: {country, place}} from the classification pass
    countries = json.loads(cfile.read_text()) if cfile.exists() else {}
    for f in sorted(RAW.glob("*.json")):
        v = json.loads(f.read_text())
        video, rests = parse_video(v)
        if v["id"] in countries:
            video["country"] = countries[v["id"]].get("country")
            video["place"] = countries[v["id"]].get("place")
        video, rests = apply_override(v["id"], video, rests)
        videos.append(video)
        restaurants += rests
    videos.sort(key=lambda x: x["date"] or "", reverse=True)
    (DATA / "videos.json").write_text(json.dumps(videos, ensure_ascii=False, indent=1))
    (DATA / "restaurants.json").write_text(json.dumps(restaurants, ensure_ascii=False, indent=1))
    nd = sum(len(r["dishes"]) for r in restaurants)
    print(f"{len(videos)} videos -> {len(restaurants)} restaurants, {nd} rated dishes")
    print(f"  videos with ratings: {sum(1 for v in videos if v['n_dishes'])}")
    print(f"  videos with no restaurant found: {sum(1 for v in videos if not v['n_restaurants'])}")
    print(f"  restaurants without name: {sum(1 for r in restaurants if not r['name'])}")
    print(f"  videos with unassigned dishes: {sum(1 for v in videos if v['unassigned_dishes'])}")


if __name__ == "__main__":
    main()
