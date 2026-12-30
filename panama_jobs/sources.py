"""Where Panama jobs come from. Both need no login and no browser.

Konzerta (Panama's main job board) is a React app; its listing page loads
jobs from a JSON API, which we call the same way the site does:
  POST https://www.konzerta.com/api/avisos/searchV2?pageSize=100&page=0&sort=RECIENTES
  headers  x-site-id: BMPA (Panama), x-pre-session-token: <random uuid>
  body     {"filtros": [], "query": "", "internacional": false}
Newest first, with full descriptions, about 2,000 live ads in total.

LinkedIn's public ("guest") job search returns HTML job cards:
  GET https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search
      ?keywords=...&location=Panama&f_TPR=r86400&start=0

Both are called gently: one request at a time, a few seconds apart, and a
handful of pages per run. LinkedIn sometimes answers 429 (too many
requests); then we stop asking it for this run and keep the jobs we have.
"""

from __future__ import annotations

import html
import random
import re
import time
import uuid
from datetime import datetime, timedelta, timezone

import requests

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
PANAMA = timezone(timedelta(hours=-5))


def _pause(lo=2.0, hi=5.0):
    time.sleep(random.uniform(lo, hi))


def strip_html(s: str) -> str:
    s = re.sub(r"<br\s*/?>|</p>|</li>", "\n", s or "", flags=re.I)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n", s)).strip()


# ---------------------------------------------------------------- Konzerta
KONZERTA = "https://www.konzerta.com"


def _konzerta_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "User-Agent": UA, "Accept": "application/json, text/plain, */*",
        "Accept-Language": "es-PA,es;q=0.9", "Content-Type": "application/json",
        "Origin": KONZERTA, "Referer": f"{KONZERTA}/empleos.html",
        "x-site-id": "BMPA", "x-pre-session-token": str(uuid.uuid4()),
    })
    return s


def parse_konzerta(item: dict) -> dict:
    posted = item.get("fechaHoraPublicacion") or item.get("fechaPublicacion") or ""
    try:
        fmt = "%d-%m-%Y %H:%M:%S" if " " in posted else "%d-%m-%Y"
        posted_iso = datetime.strptime(posted, fmt).replace(tzinfo=PANAMA).isoformat()
    except ValueError:
        posted_iso = ""
    company = item.get("empresa") or ""
    if item.get("confidencial") or company.lower() == "confidencial":
        company = "Confidencial"
    return {
        "id": f"kz-{item['id']}",
        "source": "konzerta",
        "title": (item.get("titulo") or "").strip(),
        "company": company,
        "location": item.get("localizacion") or "",
        "posted": posted_iso,
        "url": f"{KONZERTA}/empleos/{item['id']}.html",
        "mode": item.get("modalidadTrabajo") or "",
        "area_id": item.get("idArea"),
        "description": strip_html(item.get("detalle") or ""),
    }


def fetch_konzerta(max_age_days: int, max_pages: int = 25, page_size: int = 100) -> list[dict]:
    """Newest jobs first, until ads get older than max_age_days."""
    s = _konzerta_session()
    cutoff = datetime.now(PANAMA) - timedelta(days=max_age_days)
    jobs: list[dict] = []
    for page in range(max_pages):
        r = s.post(f"{KONZERTA}/api/avisos/searchV2",
                   params={"pageSize": page_size, "page": page, "sort": "RECIENTES"},
                   json={"filtros": [], "query": "", "internacional": False}, timeout=40)
        if r.status_code != 200:
            print(f"  Konzerta page {page}: HTTP {r.status_code}, stopping")
            break
        items = r.json().get("content") or []
        if not items:
            break
        batch = [parse_konzerta(i) for i in items]
        jobs += batch
        dates = [j["posted"] for j in batch if j["posted"]]
        if dates and min(datetime.fromisoformat(d) for d in dates) < cutoff:
            break
        _pause()
    return [j for j in jobs if not j["posted"] or datetime.fromisoformat(j["posted"]) >= cutoff]


def fetch_konzerta_all(max_pages: int = 40, page_size: int = 100) -> tuple[list[dict], bool]:
    """Every live ad (about 2,000, ~21 pages). Returns (jobs, complete):
    complete is False if a page failed, so callers don't treat ads missing
    from a partial sweep as closed."""
    s = _konzerta_session()
    jobs: list[dict] = []
    total = None
    for page in range(max_pages):
        try:
            r = s.post(f"{KONZERTA}/api/avisos/searchV2",
                       params={"pageSize": page_size, "page": page, "sort": "RECIENTES"},
                       json={"filtros": [], "query": "", "internacional": False}, timeout=40)
        except requests.RequestException as e:
            print(f"  Konzerta page {page}: {type(e).__name__}, stopping")
            return jobs, False
        if r.status_code != 200:
            print(f"  Konzerta page {page}: HTTP {r.status_code}, stopping")
            return jobs, False
        data = r.json()
        total = data.get("total", total)
        items = data.get("content") or []
        jobs += [parse_konzerta(i) for i in items]
        if len(items) < page_size:
            break
        _pause(3, 5)
    else:
        return jobs, False  # hit max_pages before the end
    # Ads can shift between pages while we read; accept small differences.
    complete = total is None or len(jobs) >= 0.95 * total
    return jobs, complete


# ---------------------------------------------------------------- LinkedIn
LINKEDIN = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"


def parse_linkedin(page_html: str) -> list[dict]:
    jobs = []
    for card in re.findall(r"<li>(.*?)</li>", page_html, re.S):
        url = re.search(r'href="(https://[^"]*?/jobs/view/[^"?]+)', card)
        title = re.search(r'base-search-card__title">\s*(.*?)\s*</', card, re.S)
        if not (url and title):
            continue
        job_id = re.search(r"(\d{6,})/?$", url.group(1))
        company = re.search(r'base-search-card__subtitle">.*?>\s*(.*?)\s*</a>', card, re.S) \
            or re.search(r'base-search-card__subtitle">\s*(.*?)\s*</', card, re.S)
        loc = re.search(r'job-search-card__location">\s*(.*?)\s*</', card, re.S)
        date = re.search(r'datetime="([^"]+)"', card)
        posted = ""
        if date:
            try:
                posted = datetime.fromisoformat(date.group(1)).replace(tzinfo=PANAMA).isoformat()
            except ValueError:
                pass
        jobs.append({
            "id": f"li-{job_id.group(1) if job_id else url.group(1)}",
            "source": "linkedin",
            "title": html.unescape(strip_html(title.group(1))),
            "company": html.unescape(strip_html(company.group(1))) if company else "",
            "location": html.unescape(strip_html(loc.group(1))) if loc else "",
            "posted": posted,
            "url": re.sub(r"https://\w+\.linkedin\.com", "https://www.linkedin.com", url.group(1)),
            "mode": "",
            "description": "",
        })
    return jobs


def fetch_linkedin(queries: list[str], days: int = 1, pages: int = 1) -> tuple[list[dict], str]:
    """(jobs, status). status is 'ok', or why it stopped early."""
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9,es;q=0.8"})
    jobs: list[dict] = []
    retried = False
    for q in queries:
        for p in range(pages):
            try:
                r = s.get(LINKEDIN, timeout=30, params={
                    "keywords": q, "location": "Panama", "f_TPR": f"r{days * 86400}",
                    "start": p * 25})
            except requests.RequestException as e:
                return jobs, f"network error ({type(e).__name__})"
            if r.status_code == 429:
                if retried:
                    return jobs, "rate-limited by LinkedIn (429)"
                retried = True  # back off once, then carry on
                time.sleep(random.uniform(45, 75))
                continue
            if r.status_code != 200:
                break
            batch = parse_linkedin(r.text)
            jobs += batch
            _pause(3, 7)
            if len(batch) < 10:
                break
    return jobs, "ok"


LINKEDIN_POST = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{id}"


def parse_linkedin_post(page_html: str) -> str | None:
    m = re.search(r'show-more-less-html__markup[^>]*>(.*?)</div>', page_html, re.S)
    return strip_html(m.group(1)) if m else None


def fetch_linkedin_descriptions(jobs: list[dict], limit: int = 10) -> str:
    """Fill job["description"] for up to `limit` LinkedIn jobs, one request
    each. Stops at the first refusal; jobs left without one stay unchecked."""
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9,es;q=0.8"})
    done = 0
    for j in jobs[:limit]:
        jid = j["id"].removeprefix("li-")
        if not jid.isdigit():
            continue
        try:
            r = s.get(LINKEDIN_POST.format(id=jid), timeout=30)
        except requests.RequestException:
            return f"{done} read, then a network error"
        if r.status_code == 429:
            return f"{done} read, then rate-limited"
        if r.status_code == 200:
            desc = parse_linkedin_post(r.text)
            if desc:
                j["description"] = desc
                done += 1
        _pause(3, 6)
    return f"{done} read"
