"""Pull contact details (emails, WhatsApp, Instagram) out of a business website.

Only the business's OWN website is fetched, and only a handful of pages per
site (home page plus contact / about pages), with robots.txt respected and a
random pause between requests. No search engine, Google Maps, Instagram or
Facebook page is ever scraped: those are what get scrapers banned.
"""

from __future__ import annotations

import random
import re
import time
from urllib import robotparser
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

USER_AGENT = (
    "Mozilla/5.0 (compatible; PanamaOrganicLeads/1.0; "
    "small-farm supplier looking for shop contacts)"
)

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,24}")
# "ventas [at] tienda [dot] com", "ventas(arroba)tienda.com"
OBFUSCATED_RE = re.compile(
    r"([A-Za-z0-9._%+\-]+)\s*[\[\(\{]\s*(?:at|arroba)\s*[\]\)\}]\s*"
    r"([A-Za-z0-9\-]+(?:\s*(?:[\[\(\{]\s*(?:dot|punto)\s*[\]\)\}]|\.)\s*[A-Za-z0-9\-]+)+)",
    re.IGNORECASE,
)
WHATSAPP_RE = re.compile(r"(?:wa\.me/|api\.whatsapp\.com/send\?phone=)\+?(\d{7,15})")
INSTAGRAM_RE = re.compile(r"instagram\.com/([A-Za-z0-9_.]{2,30})/?", re.IGNORECASE)

CONTACT_HINTS = (
    "contact", "contacto", "contactanos", "contáctanos", "nosotros", "about",
    "quienes", "quiénes", "ubicacion", "ubicación", "tiendas", "proveedores",
)

# Addresses that are never a real inbox for the business.
JUNK_EMAIL_PARTS = (
    "example.", "sentry", "wixpress", "domain.com", "email.com", "yourdomain",
    "tudominio", "correo.com", "godaddy", "@2x", "noreply", "no-reply",
    "donotreply", "u003e", "schema.org", "shopify.com", "squarespace",
    "wordpress", "cloudflare", "jquery", "bootstrap",
)
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".css", ".js")

# Sites we never crawl: social networks, link-in-bio pages, delivery apps.
SOCIAL_HOSTS = (
    "facebook.com", "instagram.com", "fb.com", "linktr.ee", "tiktok.com",
    "twitter.com", "x.com", "wa.me", "whatsapp.com", "pedidosya.com",
    "ubereats.com", "appetito24.com", "google.com", "goo.gl", "youtube.com",
)


def decode_cfemail(hexstr: str) -> str:
    """Cloudflare 'email protection' hides addresses as XOR-encoded hex."""
    try:
        key = int(hexstr[:2], 16)
        return "".join(chr(int(hexstr[i:i + 2], 16) ^ key) for i in range(2, len(hexstr), 2))
    except ValueError:
        return ""


def clean_email(raw: str) -> str | None:
    email = raw.strip().strip(".,;:").lower()
    if email.startswith("mailto:"):
        email = email[7:]
    email = email.split("?")[0]
    if not EMAIL_RE.fullmatch(email):
        return None
    if email.endswith(IMAGE_SUFFIXES) or any(p in email for p in JUNK_EMAIL_PARTS):
        return None
    return email


def extract_contacts(html: str) -> dict:
    """Return {'emails': set, 'whatsapp': set, 'instagram': set, 'links': list}."""
    soup = BeautifulSoup(html, "html.parser")
    emails: set[str] = set()

    for a in soup.select('a[href^="mailto:"]'):
        e = clean_email(a["href"])
        if e:
            emails.add(e)
    for tag in soup.select("[data-cfemail]"):
        e = clean_email(decode_cfemail(tag["data-cfemail"]))
        if e:
            emails.add(e)
    for a in soup.select('a[href*="/cdn-cgi/l/email-protection#"]'):
        e = clean_email(decode_cfemail(a["href"].split("#", 1)[1]))
        if e:
            emails.add(e)

    text = soup.get_text(" ", strip=True)
    for m in EMAIL_RE.findall(text):
        e = clean_email(m)
        if e:
            emails.add(e)
    for user, dom in OBFUSCATED_RE.findall(text):
        dom = re.sub(r"\s*[\[\(\{]\s*(?:dot|punto)\s*[\]\)\}]\s*", ".", dom, flags=re.IGNORECASE)
        e = clean_email(f"{user}@{dom.replace(' ', '')}")
        if e:
            emails.add(e)

    hrefs = [a.get("href", "") for a in soup.find_all("a")]
    joined = " ".join(hrefs)
    whatsapp = set(WHATSAPP_RE.findall(joined))
    instagram = {
        h.lower() for h in INSTAGRAM_RE.findall(joined)
        if h.lower() not in {"p", "explore", "accounts", "reel", "stories"}
    }
    return {"emails": emails, "whatsapp": whatsapp, "instagram": instagram, "links": hrefs}


def is_social(url: str) -> bool:
    host = urlparse(url).netloc.lower()
    return any(host == s or host.endswith("." + s) for s in SOCIAL_HOSTS)


def contact_links(base_url: str, hrefs: list[str], limit: int) -> list[str]:
    base_host = urlparse(base_url).netloc.lower().removeprefix("www.")
    out: list[str] = []
    for href in hrefs:
        if not href or href.startswith(("mailto:", "tel:", "#", "javascript:")):
            continue
        full = urljoin(base_url, href).split("#")[0]
        if urlparse(full).netloc.lower().removeprefix("www.") != base_host:
            continue
        if any(h in full.lower() for h in CONTACT_HINTS) and full not in out:
            out.append(full)
        if len(out) >= limit:
            break
    return out


def rank_emails(emails: set[str], website: str) -> list[str]:
    """Business-domain addresses first, then sales/info style, then free mail."""
    site = urlparse(website).netloc.lower().removeprefix("www.")
    preferred = ("ventas", "compras", "info", "contacto", "hola", "pedidos", "admin")

    def key(e: str):
        local, _, dom = e.partition("@")
        return (
            0 if site and (dom == site or site.endswith(dom)) else 1,
            0 if local.startswith(preferred) else 1,
            e,
        )

    return sorted(emails, key=key)


class PoliteCrawler:
    """One request at a time, random delay, robots.txt, gives up on 403/429."""

    def __init__(self, min_delay: float = 2.0, max_delay: float = 5.0,
                 max_pages_per_site: int = 4, timeout: float = 15.0):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": USER_AGENT,
            "Accept-Language": "es-PA,es;q=0.9,en;q=0.6",
        })
        self.min_delay, self.max_delay = min_delay, max_delay
        self.max_pages = max_pages_per_site
        self.timeout = timeout
        self._robots: dict[str, robotparser.RobotFileParser | None] = {}

    def _pause(self) -> None:
        time.sleep(random.uniform(self.min_delay, self.max_delay))

    def _allowed(self, url: str) -> bool:
        p = urlparse(url)
        root = f"{p.scheme}://{p.netloc}"
        if root not in self._robots:
            rp = robotparser.RobotFileParser()
            try:
                r = self.session.get(root + "/robots.txt", timeout=self.timeout)
                rp.parse(r.text.splitlines() if r.status_code == 200 else [])
                self._robots[root] = rp
            except requests.RequestException:
                self._robots[root] = None  # unreachable robots.txt: allow
        rp = self._robots[root]
        return rp is None or rp.can_fetch(USER_AGENT, url)

    def _get(self, url: str) -> str | None:
        if not self._allowed(url):
            return None
        try:
            r = self.session.get(url, timeout=self.timeout, allow_redirects=True)
        except requests.RequestException:
            return None
        if r.status_code in (403, 429, 503):
            raise PermissionError(r.status_code)  # site doesn't want us: stop
        if r.status_code != 200 or "html" not in r.headers.get("Content-Type", ""):
            return None
        return r.text

    def crawl(self, website: str) -> dict:
        result = {"emails": set(), "whatsapp": set(), "instagram": set(), "status": "ok"}
        if not website.startswith(("http://", "https://")):
            website = "https://" + website
        if is_social(website):
            result["status"] = "social-only"
            m = INSTAGRAM_RE.search(website)
            if m:
                result["instagram"].add(m.group(1).lower())
            return result

        queue, seen = [website], set()
        try:
            while queue and len(seen) < self.max_pages:
                url = queue.pop(0)
                if url in seen:
                    continue
                seen.add(url)
                html = self._get(url)
                self._pause()
                if html is None:
                    if len(seen) == 1:
                        result["status"] = "unreachable"
                    continue
                found = extract_contacts(html)
                for k in ("emails", "whatsapp", "instagram"):
                    result[k] |= found[k]
                if len(seen) == 1:
                    queue += contact_links(url, found["links"], self.max_pages - 1)
                if result["emails"] and len(seen) >= 2:
                    break  # got what we came for; don't hammer the site
        except PermissionError as e:
            result["status"] = f"blocked-{e.args[0]}"
        return result
