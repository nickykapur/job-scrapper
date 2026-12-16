#!/usr/bin/env python3
"""Find local business leads for a campaign (see campaigns.py):
  panama        organic/gourmet food shops in Panama City, emails from their websites
  dublin-south  independent South Dublin businesses with no website

Discovery (no scraping, so nothing to get banned from):
  1. OpenStreetMap via the Overpass API: free, open data, one query per run.
  2. Google Places API (optional, if GOOGLE_PLACES_API_KEY is set): the
     official API, so Google never blocks it. It finds far more businesses
     than OSM, because most Panamanian shops are on Google Maps but not OSM.

Email extraction: each business's own website, a few pages, politely
(see email_extract.py).

Big chains are dropped by a name blocklist, OSM brand tags, and a rule that
any name seen at more than max_branches locations is a chain.

Usage:
  python organic_leads/find_leads.py --campaign panama --out leads.csv
  python organic_leads/find_leads.py --campaign dublin-south --out leads.csv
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

from campaigns import CAMPAIGNS, PANAMA, Campaign, is_social, norm  # noqa: E402

# Public Overpass servers are often busy (HTTP 429/502/504), so try several,
# several times, with growing pauses.
OVERPASS_URLS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)
OVERPASS_ROUNDS = 4

C: Campaign = PANAMA  # the active campaign; main() sets it from --campaign


def set_campaign(c: Campaign) -> None:
    global C
    C = c


def is_chain(name: str) -> bool:
    n = norm(name)
    return n in C.chains or any(n.startswith(c + " ") for c in C.chains if len(c) > 4)


def score(lead: dict) -> int:
    return C.score(lead)


# --------------------------------------------------------------------------- OSM
def overpass_query() -> str:
    b = f'({C.bbox["south"]},{C.bbox["west"]},{C.bbox["north"]},{C.bbox["east"]})'
    return C.osm_query(b)


def parse_osm(elements: list[dict]) -> list[dict]:
    leads = []
    for el in elements:
        t = el.get("tags", {})
        name = t.get("name") or t.get("name:es") or t.get("name:en")
        if not name:
            continue
        if t.get("brand:wikidata") or t.get("brand:wikipedia"):
            continue  # OSM brand tags mark real chains
        center = el.get("center", el)
        leads.append({
            "name": name,
            "category": (t.get("shop") or t.get("craft") or t.get("amenity")
                         or t.get("healthcare") or t.get("office") or ""),
            "website": (t.get("website") or t.get("contact:website") or t.get("url")
                        or t.get("contact:facebook") or ""),
            "emails": ";".join(filter(None, [t.get("email"), t.get("contact:email")])),
            "phone": t.get("phone") or t.get("contact:phone", ""),
            "instagram": t.get("contact:instagram", ""),
            "address": " ".join(filter(None, [t.get("addr:housenumber"), t.get("addr:street"),
                                              t.get("addr:suburb") or t.get("addr:city"),
                                              t.get("addr:postcode")])),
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
                                  headers={"User-Agent": "LocalLeads/1.0"})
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


def fetch_places(api_key: str) -> list[dict]:
    leads, seen = [], set()
    bb = C.bbox
    for q in C.places_queries:
        token = None
        for _ in range(C.places_pages):
            body = {
                "textQuery": f"{q}{C.places_suffix}",
                "languageCode": C.language, "regionCode": C.region, "pageSize": 20,
                "locationRestriction": {"rectangle": {
                    "low": {"latitude": bb["south"], "longitude": bb["west"]},
                    "high": {"latitude": bb["north"], "longitude": bb["east"]},
                }},
            }
            if token:
                body["pageToken"] = token
            r = requests.post("https://places.googleapis.com/v1/places:searchText",
                              json=body, timeout=30,
                              headers={"X-Goog-Api-Key": api_key,
                                       "X-Goog-FieldMask": PLACES_FIELDS})
            if r.status_code in (403, 429):
                # Key not allowed / daily limit reached: the rest would fail too.
                print(f"  Places -> HTTP {r.status_code}; stopping Google searches")
                return leads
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
    # Chain rule: same name at more than C.max_branches places.
    name_counts = Counter(norm(l["name"]) for l in leads)
    by_key: dict[str, dict] = {}
    for l in leads:
        n = norm(l["name"])
        if is_chain(l["name"]) or l.get("brand") and is_chain(l["brand"]):
            stats["dropped_chain_blocklist"] += 1
            continue
        if name_counts[n] > C.max_branches:
            stats["dropped_many_branches"] += 1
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
    kept = []
    for l in by_key.values():
        if not C.keep(l):
            stats["dropped_has_website_or_no_contact"] += 1
            continue
        if is_social(l.get("website", "")):
            l["crawl_status"] = "social-only"
        l["score"] = score(l)
        if l["score"] < min_score:
            stats["dropped_low_relevance"] += 1
            continue
        kept.append(l)
    return sorted(kept, key=lambda x: -x["score"]), stats


COLUMNS = ["name", "category", "score", "emails", "phone", "whatsapp", "instagram",
           "website", "address", "lat", "lon", "crawl_status", "source", "maps_url"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--campaign", choices=sorted(CAMPAIGNS), default="panama")
    ap.add_argument("--out", default="leads.csv")
    ap.add_argument("--no-crawl", action="store_true", help="skip website email extraction")
    ap.add_argument("--min-score", type=int, default=None,
                    help="relevance threshold (default depends on the campaign)")
    ap.add_argument("--max-sites", type=int, default=250, help="cap on websites crawled")
    ap.add_argument("--site-dir", default="",
                    help="also write the encrypted results page here, updating it as "
                         "the run goes (needs LEADS_PASSWORD); pushed to gh-pages in Actions")
    ap.add_argument("--publish-every", type=float, default=480,
                    help="seconds between page updates during the run")
    ap.add_argument("--pages-subdir", default="",
                    help="folder of the gh-pages branch this campaign owns ('' = root)")
    args = ap.parse_args()
    set_campaign(CAMPAIGNS[args.campaign])
    min_score = C.default_min_score if args.min_score is None else args.min_score
    print(f"Campaign: {C.title}")

    pub = None
    if args.site_dir:
        from publish import Publisher
        pub = Publisher(args.site_dir, os.environ["LEADS_PASSWORD"], COLUMNS,
                        every=args.publish_every, subdir=args.pages_subdir,
                        title=C.title, lang=C.language, region=C.region)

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

    leads, stats = merge_and_filter(leads, min_score)
    for k, v in sorted(stats.items()):
        print(f"   {k}: {v}")
    print(f"   {len(leads)} businesses kept")

    targets = [] if (args.no_crawl or not C.crawl) else [l for l in leads if l["website"]][: args.max_sites]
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
            s.write(f"### {C.title}\n\n| | |\n|---|---|\n"
                    f"| Leads | {len(leads)} |\n| With email | {with_email} |\n"
                    f"| With any contact | {with_any} |\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
