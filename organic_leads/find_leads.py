#!/usr/bin/env python3
"""Find small and medium organic / natural / gourmet food businesses in
Panama City and extract their contact emails.

Discovery (no scraping, so nothing to get banned from):
  1. OpenStreetMap via the Overpass API: free, open data, one query per run.
  2. Google Places API (optional, if GOOGLE_PLACES_API_KEY is set): the
     official API, so Google never blocks it. It finds far more businesses
     than OSM, because most Panamanian shops are on Google Maps but not OSM.

Email extraction: each business's own website, a few pages, politely
(see email_extract.py).

Big chains are dropped by a name blocklist, OSM brand tags, and a rule that
any name seen at more than MAX_BRANCHES locations is a chain.

Usage:
  python organic_leads/find_leads.py --out leads.csv
  python organic_leads/find_leads.py --out leads.csv --no-crawl   # discovery only
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import sys
import time
import unicodedata
from collections import Counter
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from email_extract import PoliteCrawler, rank_emails  # noqa: E402

# Panama City metro: Albrook/Clayton to Costa del Este / Juan Díaz.
BBOX = {"south": 8.93, "west": -79.60, "north": 9.10, "east": -79.38}
MAX_BRANCHES = 3

# Public Overpass servers are often busy (HTTP 429/502/504), so try several,
# several times, with growing pauses.
OVERPASS_URLS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)
OVERPASS_ROUNDS = 4

# Google Places text searches (Spanish first: that's how shops list themselves).
PLACES_QUERIES = (
    "tienda orgánica", "productos orgánicos", "tienda naturista",
    "tienda de productos naturales", "mercado saludable", "tienda saludable",
    "tienda vegana", "productos locales", "tienda gourmet", "deli gourmet",
    "minisuper gourmet", "abarrotes finos", "panadería artesanal",
    "café brunch", "restaurante orgánico", "restaurante farm to table",
    "restaurante vegetariano", "carnicería gourmet", "quesería",
    "mercado de agricultores", "tienda keto", "tienda sin gluten",
)

# Large Panamanian / international chains: not the target customer.
CHAIN_BLOCKLIST = {
    "super 99", "riba smith", "el rey", "supermercados rey", "rey", "romero",
    "supermercado romero", "el machetazo", "machetazo", "xtra", "super xtra",
    "pricesmart", "el fuerte", "super carnes", "supercarnes", "metro plus",
    "super kosher", "jumbo", "mr precio", "felix b maduro", "conway",
    "arrocha", "farmacias arrocha", "farmacia metro", "novey", "do it center",
    "mcdonald's", "mcdonalds", "kfc", "subway", "burger king", "starbucks",
    "dunkin", "dunkin donuts", "pizza hut", "domino's", "dominos", "popeyes",
    "cinnabon", "dairy queen", "krispy kreme", "pio pio", "melo", "pedidosya",
    "cafe britt", "juan valdez", "wendy's", "wendys", "taco bell", "papa john's",
    "7-eleven", "on the run", "super 7", "mini super 99", "machetazo express",
}

# Words that mark a good prospect (eggs, produce, natural products).
GOOD_WORDS = (
    "organic", "organico", "natural", "naturista", "saludable", "healthy",
    "vegan", "vegano", "vegetariano", "bio", "eco", "gourmet", "artesanal",
    "local", "granja", "farm", "huevo", "egg", "deli", "mercado", "market",
    "brunch", "panaderia", "bakery", "keto", "fit", "verde", "fresh", "fresco",
)


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9' ]", " ", s.lower())).strip()


def is_chain(name: str) -> bool:
    n = norm(name)
    return n in CHAIN_BLOCKLIST or any(
        n.startswith(c + " ") for c in CHAIN_BLOCKLIST if len(c) > 4
    )


def score(lead: dict) -> int:
    hay = norm(" ".join([lead["name"], lead["category"], lead.get("website", "")]))
    s = sum(2 for w in GOOD_WORDS if w in hay)
    if lead["category"] in ("organic", "health_food", "farm", "greengrocer", "deli"):
        s += 4
    if lead["source"].startswith("google_places"):
        s += 2  # came from a targeted search ("tienda orgánica", …)
    return s


# --------------------------------------------------------------------------- OSM
def overpass_query() -> str:
    b = f'({BBOX["south"]},{BBOX["west"]},{BBOX["north"]},{BBOX["east"]})'
    shops = ("organic|health_food|greengrocer|farm|deli|convenience|supermarket|"
             "bakery|butcher|cheese|food|frozen_food|spices|nutrition_supplements|"
             "dairy|coffee|wholesale")
    return f"""
[out:json][timeout:120];
(
  nwr["shop"~"^({shops})$"]{b};
  nwr["amenity"~"^(restaurant|cafe)$"]["organic"~"yes|only"]{b};
  nwr["amenity"~"^(restaurant|cafe)$"]["diet:vegan"~"yes|only"]{b};
  nwr["amenity"~"^(restaurant|cafe)$"]["diet:vegetarian"~"yes|only"]{b};
  nwr["amenity"~"^(restaurant|cafe)$"]["name"~"organic|org[aá]nic|natural|saludable|healthy|brunch|farm|granja|vegan|bio",i]{b};
  nwr["amenity"="marketplace"]{b};
);
out center tags;
"""


def parse_osm(elements: list[dict]) -> list[dict]:
    leads = []
    for el in elements:
        t = el.get("tags", {})
        name = t.get("name") or t.get("name:es")
        if not name:
            continue
        if t.get("brand:wikidata") or t.get("brand:wikipedia"):
            continue  # OSM brand tags mark real chains
        center = el.get("center", el)
        leads.append({
            "name": name,
            "category": t.get("shop") or t.get("amenity", ""),
            "website": t.get("website") or t.get("contact:website") or t.get("url", ""),
            "emails": ";".join(filter(None, [t.get("email"), t.get("contact:email")])),
            "phone": t.get("phone") or t.get("contact:phone", ""),
            "instagram": t.get("contact:instagram", ""),
            "address": " ".join(filter(None, [t.get("addr:street"), t.get("addr:housenumber"),
                                              t.get("addr:suburb") or t.get("addr:city")])),
            "lat": center.get("lat", ""), "lon": center.get("lon", ""),
            "source": "openstreetmap",
            "maps_url": f"https://www.openstreetmap.org/{el['type']}/{el['id']}",
            "brand": t.get("brand", ""),
        })
    return leads


def fetch_osm() -> list[dict] | None:
    """Leads from OpenStreetMap, or None if every server failed every time."""
    q = overpass_query()
    for rnd in range(OVERPASS_ROUNDS):
        for url in OVERPASS_URLS:
            host = url.split("/")[2]
            try:
                r = requests.post(url, data={"data": q}, timeout=150,
                                  headers={"User-Agent": "PanamaOrganicLeads/1.0"})
            except (requests.RequestException, ValueError) as e:
                print(f"  {host}: {type(e).__name__}, trying next")
                time.sleep(5)
                continue
            if r.status_code == 400:
                # The query itself is wrong: retrying can't help. Show why.
                msg = re.sub(r"<[^>]+>", " ", r.text)
                msg = " ".join(msg.split())[:400]
                raise SystemExit(f"::error::Overpass rejected the query (HTTP 400): {msg}")
            if r.status_code != 200:
                print(f"  {host}: HTTP {r.status_code}, trying next")
                time.sleep(5)
                continue
            try:
                data = r.json()
            except ValueError:
                print(f"  {host}: invalid JSON, trying next")
                continue
            remark = data.get("remark", "")
            if remark and not data.get("elements"):
                print(f"  {host}: server remark: {remark[:200]}, trying next")
                continue
            print(f"  {host}: OK")
            return parse_osm(data.get("elements", []))
        wait = 60 * (rnd + 1)
        if rnd < OVERPASS_ROUNDS - 1:
            print(f"  all servers busy; waiting {wait}s before round {rnd + 2}")
            time.sleep(wait)
    return None


# ------------------------------------------------------------------ Google Places
PLACES_FIELDS = ",".join([
    "places.id", "places.displayName", "places.formattedAddress", "places.websiteUri",
    "places.nationalPhoneNumber", "places.primaryType", "places.googleMapsUri",
    "places.location", "places.businessStatus", "nextPageToken",
])


def fetch_places(api_key: str, max_pages: int = 2) -> list[dict]:
    leads, seen = [], set()
    for q in PLACES_QUERIES:
        token = None
        for _ in range(max_pages):
            body = {
                "textQuery": f"{q} en Ciudad de Panamá",
                "languageCode": "es", "regionCode": "PA", "pageSize": 20,
                "locationRestriction": {"rectangle": {
                    "low": {"latitude": BBOX["south"], "longitude": BBOX["west"]},
                    "high": {"latitude": BBOX["north"], "longitude": BBOX["east"]},
                }},
            }
            if token:
                body["pageToken"] = token
            r = requests.post("https://places.googleapis.com/v1/places:searchText",
                              json=body, timeout=30,
                              headers={"X-Goog-Api-Key": api_key,
                                       "X-Goog-FieldMask": PLACES_FIELDS})
            if r.status_code != 200:
                print(f"  Places query '{q}' -> HTTP {r.status_code}")
                break
            data = r.json()
            for p in data.get("places", []):
                if p["id"] in seen or p.get("businessStatus", "OPERATIONAL") != "OPERATIONAL":
                    continue
                seen.add(p["id"])
                loc = p.get("location", {})
                leads.append({
                    "name": p.get("displayName", {}).get("text", ""),
                    "category": p.get("primaryType", ""),
                    "website": p.get("websiteUri", ""),
                    "emails": "", "phone": p.get("nationalPhoneNumber", ""),
                    "instagram": "", "address": p.get("formattedAddress", ""),
                    "lat": loc.get("latitude", ""), "lon": loc.get("longitude", ""),
                    "source": f"google_places:{q}", "maps_url": p.get("googleMapsUri", ""),
                    "brand": "",
                })
            token = data.get("nextPageToken")
            if not token:
                break
            time.sleep(2)
    return leads


# ----------------------------------------------------------------------- pipeline
def merge_and_filter(leads: list[dict], min_score: int) -> tuple[list[dict], Counter]:
    stats: Counter = Counter()
    # Chain rule: same name at more than MAX_BRANCHES places.
    name_counts = Counter(norm(l["name"]) for l in leads)
    by_key: dict[str, dict] = {}
    for l in leads:
        n = norm(l["name"])
        if is_chain(l["name"]) or l.get("brand") and is_chain(l["brand"]):
            stats["dropped_chain_blocklist"] += 1
            continue
        if name_counts[n] > MAX_BRANCHES:
            stats["dropped_many_branches"] += 1
            continue
        l["score"] = score(l)
        if l["score"] < min_score:
            stats["dropped_low_relevance"] += 1
            continue
        key = n  # one row per business name; keep the richer record
        if key in by_key:
            old = by_key[key]
            for f in ("website", "emails", "phone", "instagram", "address"):
                old[f] = old[f] or l[f]
            old["source"] = ";".join(sorted(set(old["source"].split(";") + [l["source"]])))
            stats["merged_duplicates"] += 1
        else:
            by_key[key] = l
    return sorted(by_key.values(), key=lambda x: -x["score"]), stats


COLUMNS = ["name", "category", "score", "emails", "phone", "whatsapp", "instagram",
           "website", "address", "lat", "lon", "crawl_status", "source", "maps_url"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default="leads.csv")
    ap.add_argument("--no-crawl", action="store_true", help="skip website email extraction")
    ap.add_argument("--min-score", type=int, default=2,
                    help="relevance threshold; 0 keeps every non-chain food business")
    ap.add_argument("--max-sites", type=int, default=250, help="cap on websites crawled")
    ap.add_argument("--site-dir", default="",
                    help="also write the encrypted results page here, updating it as "
                         "the run goes (needs LEADS_PASSWORD); pushed to gh-pages in Actions")
    ap.add_argument("--publish-every", type=float, default=480,
                    help="seconds between page updates during the run")
    args = ap.parse_args()

    pub = None
    if args.site_dir:
        from publish import Publisher
        pub = Publisher(args.site_dir, os.environ["LEADS_PASSWORD"], COLUMNS,
                        every=args.publish_every)

    print("1) OpenStreetMap discovery…")
    osm = fetch_osm()
    if osm is None:
        print("   OpenStreetMap unavailable right now")
    leads = osm or []
    print(f"   {len(leads)} candidates")

    key = os.environ.get("GOOGLE_PLACES_API_KEY")
    if key:
        print("2) Google Places discovery…")
        places = fetch_places(key)
        print(f"   {len(places)} candidates")
        leads += places
    else:
        print("2) Google Places skipped (no GOOGLE_PLACES_API_KEY)")

    if not leads:
        # Fail instead of replacing the results page with an empty one.
        print("::error::No businesses found: the map servers were unavailable"
              + ("" if key else " and no GOOGLE_PLACES_API_KEY is set")
              + ". Nothing was published; run the workflow again later.")
        return 1

    leads, stats = merge_and_filter(leads, args.min_score)
    for k, v in sorted(stats.items()):
        print(f"   {k}: {v}")
    print(f"   {len(leads)} small/medium businesses kept")

    targets = [] if args.no_crawl else [l for l in leads if l["website"]][: args.max_sites]
    if pub:  # first version of the page: every business, emails still to come
        pub.publish(leads, {"state": "running", "checked": 0, "total": len(targets)},
                    force=True)

    try:
        if targets:
            crawler = PoliteCrawler()
            print(f"3) Crawling {len(targets)} websites (2-5 s between requests)…")
            for i, l in enumerate(targets, 1):
                res = crawler.crawl(l["website"])
                existing = set(filter(None, l["emails"].split(";")))
                l["emails"] = ";".join(rank_emails(existing | res["emails"], l["website"]))
                l["whatsapp"] = ";".join(sorted(res["whatsapp"]))
                l["instagram"] = l["instagram"] or ";".join(sorted(res["instagram"]))
                l["crawl_status"] = res["status"]
                if i % 20 == 0:
                    print(f"   {i}/{len(targets)} done")
                if pub and i < len(targets):
                    pub.publish(leads, {"state": "running", "checked": i, "total": len(targets)})

    except BaseException:
        if pub:  # leave an honest status on the page, then fail the run
            done = sum(1 for l in targets if l.get("crawl_status"))
            pub.publish(leads, {"state": "stopped", "checked": done, "total": len(targets)},
                        force=True)
        raise

    with open(args.out, "w", newline="", encoding="utf-8-sig") as f:  # BOM: Excel-friendly
        w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
        w.writeheader()
        for l in leads:
            w.writerow({c: l.get(c, "") for c in COLUMNS})

    if pub:
        pub.publish(leads, {"state": "done", "checked": len(targets), "total": len(targets)},
                    force=True)

    # Counts only: the repository's Actions logs are public.
    with_email = sum(1 for l in leads if l.get("emails"))
    with_any = sum(1 for l in leads if l.get("emails") or l.get("phone") or l.get("whatsapp"))
    print(f"\nDone: {len(leads)} leads, {with_email} with email, "
          f"{with_any} with some contact. Written to {args.out}")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as s:
            s.write(f"### Panama organic leads\n\n| | |\n|---|---|\n"
                    f"| Leads | {len(leads)} |\n| With email | {with_email} |\n"
                    f"| With any contact | {with_any} |\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
