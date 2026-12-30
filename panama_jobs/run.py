#!/usr/bin/env python3
"""Panama tech job page: fetch new jobs from Konzerta and LinkedIn, keep the
software-engineering-and-related ones (profiles.py), group them, merge them
with what the page already holds, and publish it. Open to anyone with the
link, or encrypted if a JOBS_PASSWORD is set.

The published page is also the memory between runs: each run reads it back,
so jobs stay listed for --keep-days and "first seen" dates survive.

  python panama_jobs/run.py --site-dir site --pages-subdir jobs \\
      --page-url https://<owner>.github.io/<repo>/jobs/
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "organic_leads"))
from profiles import (CATEGORIES, EXCLUDE, IN_TECH_AREA, KONZERTA_TECH_AREA,  # noqa: E402
                      LINKEDIN_FALLBACK, LINKEDIN_QUERY, OTHER)
from english import LABELS as ENGLISH_LABELS, classify_english  # noqa: E402
from sources import (PANAMA, fetch_konzerta_all, fetch_linkedin,  # noqa: E402
                     fetch_linkedin_descriptions)

COLUMNS = ["id", "source", "title", "company", "location", "posted", "first_seen",
           "url", "mode", "snippet", "profiles", "english"]   # "profiles" holds the category
TEMPLATE = HERE / "page_template.html"


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\((?:a|o|as|os)\)|/(?:a|o)\b", "", s)  # "Arquitecto(a)", "Gestor/a"
    return " " + re.sub(r"[^a-z0-9&+#]+", " ", s).strip() + " "


def _has(text: str, term: str) -> bool:
    return norm(term) in text  # both padded with spaces: whole words only


def classify(job: dict) -> str | None:
    """Category key, or None if it isn't a software/IT job."""
    title = norm(job["title"])
    if any(_has(title, x) for x in EXCLUDE):
        return None
    for key, cat in CATEGORIES.items():
        if any(_has(title, t) for t in cat["title"]):
            return key
    if job.get("area_id") == KONZERTA_TECH_AREA:
        for key, terms in IN_TECH_AREA.items():
            if any(_has(title, t) for t in terms):
                return key
        return "other"
    return None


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


def merge(previous: list[dict], fresh: list[dict], now: datetime, keep_days: int,
          konzerta_live: set[str] | None = None) -> list[dict]:
    """konzerta_live: ids of ALL ads in a complete Konzerta sweep. Konzerta jobs
    not in it were taken down and are dropped. None (partial sweep): keep them.
    LinkedIn jobs expire after keep_days; Konzerta jobs stay while live."""
    if konzerta_live is not None:
        previous = [j for j in previous if j["source"] != "konzerta" or j["id"] in konzerta_live]
    by_id = {j["id"]: j for j in previous}
    seen_keys = {dedupe_key(j): j["id"] for j in previous}
    for j in fresh:
        if j["id"] in by_id:
            old = by_id[j["id"]]
            j["first_seen"] = old.get("first_seen") or now.isoformat()
            if j.get("english") == "unknown" and old.get("english") not in (None, "unknown"):
                j["english"], j["snippet"] = old["english"], old.get("snippet", "")
            by_id[j["id"]] = j
            continue
        k = dedupe_key(j)
        if k in seen_keys:  # same job on both sites: prefer the Konzerta copy
            other = by_id.get(seen_keys[k])
            if not (j["source"] == "konzerta" and other and other["source"] == "linkedin"):
                continue
            j["first_seen"] = other.get("first_seen") or now.isoformat()
            del by_id[other["id"]]
            by_id[j["id"]] = j
            seen_keys[k] = j["id"]
            continue
        j["first_seen"] = now.isoformat()
        by_id[j["id"]] = j
        seen_keys[k] = j["id"]
    cutoff = now - timedelta(days=keep_days)

    def fresh_enough(j):
        if j["source"] == "konzerta":
            return True  # listed while Konzerta shows it
        stamp = j.get("posted") or j.get("first_seen")
        try:
            return datetime.fromisoformat(stamp) >= cutoff
        except (TypeError, ValueError):
            return True
    jobs = [j for j in by_id.values() if fresh_enough(j)]
    return sorted(jobs, key=lambda j: (j.get("posted") or j.get("first_seen") or ""), reverse=True)


def prepare(job: dict) -> dict | None:
    cat = classify(job)
    if not cat:
        return None
    job["profiles"] = [cat]
    job.pop("area_id", None)
    # LinkedIn search results carry no description: None means "not checked".
    raw = job.get("description")
    has_desc = job["source"] == "konzerta" or bool(raw)
    job["english"] = classify_english(job["title"], raw if has_desc else None)
    desc = job.pop("description", "") or ""
    job["snippet"] = (desc[:600] + "…") if len(desc) > 600 else desc
    return job


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--site-dir", default="site")
    ap.add_argument("--pages-subdir", default="jobs")
    ap.add_argument("--page-url", required=True, help="where the page is published (to read back)")
    ap.add_argument("--keep-days", type=int, default=30)
    ap.add_argument("--backfill", action="store_true", help="LinkedIn: look back 7 days instead of 24 hours")
    ap.add_argument("--no-linkedin", action="store_true")
    args = ap.parse_args()

    password = os.environ.get("JOBS_PASSWORD") or None  # None: open page
    now = datetime.now(PANAMA)

    previous = load_previous(args.page_url, password)
    backfill = args.backfill or previous is None
    print(f"Previous page: {len(previous)} jobs" if previous is not None
          else "No previous page: looking back 30 days")
    previous = previous or []

    print("1) Konzerta: every live ad…")
    kz, kz_complete = fetch_konzerta_all()
    print(f"   {len(kz)} live ads" + ("" if kz_complete else
          " (sweep incomplete: keeping the Konzerta jobs already listed)"))

    li, li_status = [], "skipped"
    if not args.no_linkedin:
        print("2) LinkedIn…")
        days = 7 if backfill else 1
        li, li_status = fetch_linkedin([LINKEDIN_QUERY], days=days, pages=3)
        if not li and li_status == "ok":  # OR not honoured: plain search instead
            li, li_status = fetch_linkedin(LINKEDIN_FALLBACK, days=days, pages=2)
            li_status = "ok (fallback search)" if li_status == "ok" else li_status
        li = [j for j in li if in_panama(j)]
        print(f"   {len(li)} Panama results ({li_status})")

    # English: Konzerta ads come with descriptions. For LinkedIn, read the
    # posts of new tech jobs only (one request each), as LinkedIn allows.
    known = {j["id"] for j in previous if j.get("english") not in (None, "unknown")}
    li_new = [j for j in li if classify(j) and j["id"] not in known]
    # ...and retry LinkedIn jobs from earlier runs that are still unchecked.
    fresh_ids = {j["id"] for j in li_new}
    li_old = [j for j in previous if j["source"] == "linkedin" and j["id"] not in fresh_ids
              and j.get("english") in (None, "unknown")]
    to_check = li_new + li_old
    if to_check and not args.no_linkedin:
        if li:
            time.sleep(30)  # LinkedIn refuses quick back-to-back requests
        li_desc = fetch_linkedin_descriptions(to_check, limit=10)
        print(f"   LinkedIn job posts for the English check: {li_desc} "
              f"({len(li_new)} new, {len(li_old)} from earlier runs)")
        for j in li_old:
            if j.get("description"):
                j["english"] = classify_english(j["title"], j["description"])
                d = j.pop("description")
                j["snippet"] = (d[:600] + "…") if len(d) > 600 else d
    fresh = [p for p in (prepare(j) for j in kz + li) if p]
    print(f"3) {len(fresh)} are software / IT jobs")
    live = {j["id"] for j in kz} if kz_complete else None
    jobs = merge(previous, fresh, now, args.keep_days, konzerta_live=live)
    new = sum(1 for j in jobs if j.get("first_seen") == now.isoformat())

    from publish import Publisher
    pub = Publisher(args.site_dir, password, COLUMNS, subdir=args.pages_subdir,
                    title="Panama tech jobs", lang="en", region="PA", template=TEMPLATE)
    names = {k: c["name"] for k, c in {**CATEGORIES, **OTHER}.items()}
    ok = pub.publish(jobs, {"state": "done", "linkedin": li_status}, force=True,
                     extra={"profiles": names, "english_labels": ENGLISH_LABELS})

    # Counts only: this repository's logs are public.
    lines = [f"Jobs on the page: {len(jobs)} ({new} new this run)",
             f"Konzerta ads checked: {len(kz)}; LinkedIn results: {len(li)} ({li_status})"]
    lines.append(", ".join(f"{n}: {sum(1 for j in jobs if k in j['profiles'])}"
                           for k, n in names.items()))
    lines.append("English: " + ", ".join(
        f"{lab}: {sum(1 for j in jobs if j.get('english', 'unknown') == k)}"
        for k, lab in ENGLISH_LABELS.items()))
    if not ok:
        lines.append("Publishing failed: see the log above.")
    print("\n".join(lines))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write("### Panama tech jobs\n\n" + "\n".join(f"- {l}" for l in lines) + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
