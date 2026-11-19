"""Resolve Google Maps short links (maps.app.goo.gl / goo.gl/maps) found in
data/restaurants.json into place name + coordinates + CID.

Only follows the HTTP redirect (no page scraping). Cached in
data/raw/maps_links.json.
"""

import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import parse_qs, unquote_plus, urlparse

import httpx

from channels import add_channel_arg, data_dir

ROOT = Path(__file__).resolve().parent.parent
CACHE = data_dir("foodloverstv") / "raw" / "maps_links.json"


def parse_maps_url(url: str) -> dict:
    """Pull name / coordinates / place ids out of the URL a short link redirects to.

    Seen forms: /maps/place/<Name>/@lat,lng/data=…!1s0x..:0x..!3dLAT!4dLNG,
    /maps/place/<Name,+address>/data=…, /maps?q=<Name,+address>&ftid=…,
    /maps?cid=…, and google.com/search?q=<name>&ludocid=<cid> | &kgmid=/g/… (g.page, g.co/kgs, share.google).
    """
    out: dict = {"resolved_url": url}
    qs = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
    if m := re.search(r"/maps/place/([^/@]+)", url):
        out["gmaps_name"] = unquote_plus(m.group(1))
    elif qs.get("q") and not re.fullmatch(r"-?\d+\.\d+,\s*-?\d+\.\d+", qs["q"]):
        out["gmaps_name"] = qs["q"]
    if "gmaps_name" in out:  # "Name, street, city" -> name + address; drop plus-code prefix
        n = re.sub(r"^[23456789CFGHJMPQRVWX]{4,8}\+[23456789CFGHJMPQRVWX]{2,3}\s+", "", out["gmaps_name"])
        parts = [x.strip() for x in n.split(",")]
        if len(parts) > 2 and re.match(r"^(shop|no\.?|#?\d)", parts[0], re.I):
            parts = parts[1:]  # "107, Trouser Kadai Restaurant, …"
        out["gmaps_name"] = parts[0]
        if len(parts) > 1:
            out["gmaps_address"] = ", ".join(parts[1:])
    if m := re.search(r"!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)", url):
        out["lat"], out["lng"] = float(m.group(1)), float(m.group(2))
    elif m := re.search(r"@(-?\d+\.\d+),(-?\d+\.\d+)", url):
        out["lat"], out["lng"] = float(m.group(1)), float(m.group(2))
    elif m := re.search(r"[?&](?:q|query|ll)=(-?\d+\.\d+),\s*(-?\d+\.\d+)", url):
        out["lat"], out["lng"] = float(m.group(1)), float(m.group(2))
    if m := re.search(r"!1s(0x[0-9a-f]+:0x[0-9a-f]+)|[?&]ftid=(0x[0-9a-f]+:0x[0-9a-f]+)", url):
        out["ftid"] = m.group(1) or m.group(2)
        out["cid"] = str(int(out["ftid"].split(":")[1], 16))
    elif qs.get("cid") or qs.get("ludocid"):
        out["cid"] = qs.get("cid") or qs.get("ludocid")
    if m := re.search(r"!16s(%2Fg%2F[^!?&]+|/g/[^!?&]+)", url):
        out["kgid"] = unquote_plus(m.group(1))
    elif qs.get("kgmid"):
        out["kgid"] = qs["kgmid"]
    return out


_GOOGL_IP: list[str] = []


def googl_ip(client: httpx.Client) -> str:
    """Some ISPs answer goo.gl DNS queries with a block page; ask Google's DNS-over-HTTPS instead."""
    if not _GOOGL_IP:
        ans = client.get("https://dns.google/resolve", params={"name": "goo.gl", "type": "A"}).json()
        _GOOGL_IP.append(next(a["data"] for a in ans["Answer"] if a.get("type") == 1))
    return _GOOGL_IP[0]


def resolve_googl(client: httpx.Client, link: str) -> str:
    out = subprocess.run(
        ["curl", "-s", "-o", "/dev/null", "-w", "%{redirect_url}", "--max-time", "20",
         "--resolve", f"goo.gl:443:{googl_ip(client)}", link],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    if not out:
        raise RuntimeError("no redirect from goo.gl")
    return out


def resolve(client: httpx.Client, link: str) -> dict:
    url = resolve_googl(client, link) if "://goo.gl/" in link else link
    if "://g.page/" in url:  # only the ?share form redirects with the place id (ludocid)
        url = url.rstrip("/") + "/?share"
    for _ in range(6):  # follow redirects manually; stop once on google.com/maps
        r = client.get(url, follow_redirects=False)
        loc = r.headers.get("location")
        if r.status_code in (301, 302, 303, 307, 308) and loc:
            url = loc
            host = urlparse(url).netloc
            if ("/maps" in url or "/search" in url) and "google." in host and "consent." not in host:
                break
        else:
            break
    if "consent.google" in url and (m := re.search(r"continue=([^&]+)", url)):
        url = unquote_plus(m.group(1))
    return parse_maps_url(url)


def main() -> None:
    global CACHE
    import argparse
    ap = argparse.ArgumentParser()
    add_channel_arg(ap)
    data = data_dir(ap.parse_args().channel)
    CACHE = data / "raw" / "maps_links.json"
    restaurants = json.loads((data / "restaurants.json").read_text())
    links = sorted({r["maps_link"] for r in restaurants if r.get("maps_link")})
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    cache = {l: v for l, v in cache.items() if l in links}  # drop links no longer referenced
    todo = [l for l in links if l not in cache or "error" in cache[l] or ("g.page/" in l and "cid" not in cache[l])]
    for l in links:  # re-parse cached URLs with the current parser (no network)
        if l in cache and "resolved_url" in cache[l]:
            cache[l] = parse_maps_url(cache[l]["resolved_url"])
    print(f"{len(links)} links, {len(todo)} to resolve")
    headers = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"}
    with httpx.Client(headers=headers, timeout=20) as client, ThreadPoolExecutor(8) as pool:
        def job(link):
            try:
                return link, resolve(client, link)
            except Exception as e:  # noqa: BLE001
                return link, {"error": str(e)}
        for link, res in pool.map(job, todo):
            cache[link] = res
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1))
    bad = [l for l, v in cache.items() if "lat" not in v]
    print(f"resolved; {len(bad)} without coordinates")


if __name__ == "__main__":
    main()
