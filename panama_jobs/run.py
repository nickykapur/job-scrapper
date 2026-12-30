#!/usr/bin/env python3
"""Panama job page: fetch new jobs from Konzerta and LinkedIn, keep the ones
that match Divya's or Viresh's searches, merge them with what the page
already holds, and publish it (encrypted, password JOBS_PASSWORD).

The published page is also the memory between runs: each run reads it back,
so jobs stay listed for --keep-days and "first seen" dates survive.

  JOBS_PASSWORD=... python panama_jobs/run.py --site-dir site --pages-subdir jobs \\
      --page-url https://<owner>.github.io/<repo>/jobs/
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "organic_leads"))
from profiles import PROFILES  # noqa: E402
from sources import PANAMA, fetch_konzerta, fetch_linkedin  # noqa: E402

COLUMNS = ["id", "source", "title", "company", "location", "posted", "first_seen",
           "url", "mode", "snippet", "profiles", "match"]
TEMPLATE = HERE / "page_template.html"


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return " " + re.sub(r"[^a-z0-9&+#]+", " ", s).strip() + " "


def _has(text: str, term: str) -> bool:
    return norm(term) in text  # both padded with spaces: whole words only


def match_profiles(job: dict) -> tuple[list[str], str]:
    """(profile keys, 'title' | 'description' | '')."""
    title, desc = norm(job["title"]), norm(job.get("description", ""))
    by_title = [k for k, p in PROFILES.items() if any(_has(title, t) for t in p["title"])]
    if by_title:
        return by_title, "title"
    by_desc = [k for k, p in PROFILES.items() if any(_has(desc, t) for t in p["phrases"])]
    return by_desc, ("description" if by_desc else "")


def in_panama(job: dict) -> bool:
    loc = norm(job["location"])
    return " panam" in loc and " florida " not in loc and " fl " not in loc


def dedupe_key(job: dict) -> str:
    return (norm(job["title"]) + "|" + norm(job["company"])).replace(" ", "")


def load_previous(url: str, password: str) -> list[dict] | None:
    from build_page import read_page
    try:
        r = requests.get(url, params={"t": datetime.now().timestamp()}, timeout=30)
        if r.status_code != 200:
            return None
        return read_page(r.text, password)
    except (requests.RequestException, ValueError):
        return None
    except Exception:  # wrong password or not our page: start fresh
        return None


def merge(previous: list[dict], fresh: list[dict], now: datetime, keep_days: int) -> list[dict]:
    by_id = {j["id"]: j for j in previous}
    seen_keys = {dedupe_key(j): j["id"] for j in previous}
    for j in fresh:
        if j["id"] in by_id:
            old = by_id[j["id"]]
            j["first_seen"] = old.get("first_seen") or now.isoformat()
            by_id[j["id"]] = j
            continue
        k = dedupe_key(j)
        if k in seen_keys:  # same job on both sites: keep the one already listed
            continue
        j["first_seen"] = now.isoformat()
        by_id[j["id"]] = j
        seen_keys[k] = j["id"]
    cutoff = now - timedelta(days=keep_days)

    def fresh_enough(j):
        stamp = j.get("posted") or j.get("first_seen")
        try:
            return datetime.fromisoformat(stamp) >= cutoff
        except (TypeError, ValueError):
            return True
    jobs = [j for j in by_id.values() if fresh_enough(j)]
    return sorted(jobs, key=lambda j: (j.get("posted") or j.get("first_seen") or ""), reverse=True)


def prepare(job: dict) -> dict | None:
    profiles, where = match_profiles(job)
    if not profiles:
        return None
    job["profiles"], job["match"] = profiles, where
    desc = job.pop("description", "")
    job["snippet"] = (desc[:600] + "…") if len(desc) > 600 else desc
    return job


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--site-dir", default="site")
    ap.add_argument("--pages-subdir", default="jobs")
    ap.add_argument("--page-url", required=True, help="where the page is published (to read back)")
    ap.add_argument("--keep-days", type=int, default=30)
    ap.add_argument("--backfill", action="store_true", help="look back 14 days instead of 3")
    ap.add_argument("--no-linkedin", action="store_true")
    args = ap.parse_args()

    password = os.environ["JOBS_PASSWORD"]
    now = datetime.now(PANAMA)

    previous = load_previous(args.page_url, password)
    backfill = args.backfill or previous is None
    print(f"Previous page: {len(previous)} jobs" if previous is not None
          else "No previous page (first run): looking back 14 days")
    previous = previous or []

    print("1) Konzerta…")
    kz = fetch_konzerta(max_age_days=14 if backfill else 3, max_pages=25 if backfill else 5)
    print(f"   {len(kz)} recent ads")

    li, li_status = [], "skipped"
    if not args.no_linkedin:
        print("2) LinkedIn…")
        queries = sorted({q for p in PROFILES.values() for q in p["linkedin"]})
        li, li_status = fetch_linkedin(queries, days=7 if backfill else 1)
        li = [j for j in li if in_panama(j)]
        print(f"   {len(li)} Panama results ({li_status})")

    fresh = [p for p in (prepare(j) for j in kz + li) if p]
    print(f"3) {len(fresh)} match Divya or Viresh")
    jobs = merge(previous, fresh, now, args.keep_days)
    new = sum(1 for j in jobs if j.get("first_seen") == now.isoformat())

    from publish import Publisher
    pub = Publisher(args.site_dir, password, COLUMNS, subdir=args.pages_subdir,
                    title="Panama jobs", lang="en", region="PA", template=TEMPLATE)
    names = {k: p["name"] for k, p in PROFILES.items()}
    ok = pub.publish(jobs, {"state": "done", "linkedin": li_status}, force=True,
                     extra={"profiles": names})

    # Counts only: this repository's logs are public.
    lines = [f"Jobs on the page: {len(jobs)} ({new} new this run)",
             f"Konzerta ads checked: {len(kz)}; LinkedIn results: {len(li)} ({li_status})"]
    for k, n in names.items():
        lines.append(f"{n}: {sum(1 for j in jobs if k in j['profiles'])} jobs")
    if not ok:
        lines.append("Publishing failed: see the log above.")
    print("\n".join(lines))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write("### Panama jobs\n\n" + "\n".join(f"- {l}" for l in lines) + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
