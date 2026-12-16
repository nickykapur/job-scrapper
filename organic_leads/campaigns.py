"""Lead-finding campaigns. Each one says where to look, what to search for,
which chains to skip, which businesses to keep and how to rank them.

  panama        Small/medium organic and gourmet food shops in Panama City
                (buyers for farm eggs). Crawls their websites for emails.
  dublin-south  Independent local businesses in South Dublin with NO website
                (prospects for a website). Nothing to crawl: contacts come
                from Google Maps / OpenStreetMap directly.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import urlparse


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9' ]", " ", s.lower())).strip()


SOCIAL_HOSTS = ("facebook.com", "fb.com", "instagram.com", "linktr.ee", "tiktok.com",
                "twitter.com", "x.com", "wa.me", "whatsapp.com", "business.site",
                "google.com", "goo.gl", "g.page", "youtube.com")


def is_social(url: str) -> bool:
    if not url:
        return False
    host = urlparse(url if "//" in url else "https://" + url).netloc.lower()
    return any(host == s or host.endswith("." + s) for s in SOCIAL_HOSTS)


@dataclass
class Campaign:
    key: str
    title: str
    bbox: dict
    places_queries: tuple
    places_suffix: str
    language: str
    region: str
    chains: set
    osm_query: Callable[[str], str]
    keep: Callable[[dict], bool]
    score: Callable[[dict], int]
    crawl: bool
    default_min_score: int
    places_pages: int = 2
    max_branches: int = 3
    good_words: tuple = field(default_factory=tuple)


# ------------------------------------------------------------------- Panama
PANAMA_GOOD_WORDS = (
    "organic", "organico", "natural", "naturista", "saludable", "healthy",
    "vegan", "vegano", "vegetariano", "bio", "eco", "gourmet", "artesanal",
    "local", "granja", "farm", "huevo", "egg", "deli", "mercado", "market",
    "brunch", "panaderia", "bakery", "keto", "fit", "verde", "fresh", "fresco",
)


def _panama_score(lead: dict) -> int:
    hay = norm(" ".join([lead["name"], lead["category"], lead.get("website", "")]))
    s = sum(2 for w in PANAMA_GOOD_WORDS if w in hay)
    if lead["category"] in ("organic", "health_food", "farm", "greengrocer", "deli"):
        s += 4
    if lead["source"].startswith("google_places"):
        s += 2  # came from a targeted search ("tienda orgánica", …)
    return s


def _panama_osm(b: str) -> str:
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


PANAMA = Campaign(
    key="panama",
    title="Panama organic leads",
    # Panama City metro: Albrook/Clayton to Costa del Este / Juan Díaz.
    bbox={"south": 8.93, "west": -79.60, "north": 9.10, "east": -79.38},
    places_queries=(
        "tienda orgánica", "productos orgánicos", "tienda naturista",
        "tienda de productos naturales", "mercado saludable", "tienda saludable",
        "tienda vegana", "productos locales", "tienda gourmet", "deli gourmet",
        "minisuper gourmet", "abarrotes finos", "panadería artesanal",
        "café brunch", "restaurante orgánico", "restaurante farm to table",
        "restaurante vegetariano", "carnicería gourmet", "quesería",
        "mercado de agricultores", "tienda keto", "tienda sin gluten",
    ),
    places_suffix=" en Ciudad de Panamá",
    language="es", region="PA",
    chains={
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
    },
    osm_query=_panama_osm,
    keep=lambda lead: True,
    score=_panama_score,
    crawl=True,
    default_min_score=2,
    good_words=PANAMA_GOOD_WORDS,
)


# -------------------------------------------------------------- Dublin South
def _dublin_osm(b: str) -> str:
    # Independent shops, trades, food and beauty/health. Businesses that
    # already have a website are dropped afterwards in Python.
    return f"""
[out:json][timeout:120];
(
  nwr["shop"]["name"][!"brand:wikidata"]{b};
  nwr["craft"]["name"]{b};
  nwr["amenity"~"^(cafe|fast_food|restaurant|ice_cream)$"]["name"][!"brand:wikidata"]{b};
  nwr["healthcare"~"^(physiotherapist|alternative|podiatrist|counselling|psychotherapist)$"]["name"]{b};
  nwr["office"~"^(tradesman|construction_company|electrician|plumber|gardener)$"]["name"]{b};
);
out center tags;
"""


def _dublin_keep(lead: dict) -> bool:
    """No real website (none, or only Facebook/Instagram), and some way to
    reach them."""
    site = lead.get("website", "")
    if site and not is_social(site):
        return False
    return bool(lead.get("emails") or lead.get("phone"))


def _dublin_score(lead: dict) -> int:
    s = 0
    if lead.get("emails"):
        s += 5
    if lead.get("phone"):
        s += 2
    if is_social(lead.get("website", "")):
        s += 1  # active online, but no site of their own
    if lead["source"].startswith("google_places"):
        s += 1  # on Google Maps, so the listing is current
    return s


DUBLIN_SOUTH = Campaign(
    key="dublin-south",
    title="Dublin South leads",
    # South of the Liffey: Inchicore/Clondalkin edge to Dún Laoghaire/Dalkey,
    # down to Tallaght, Sandyford and Cabinteely.
    bbox={"south": 53.225, "west": -6.45, "north": 53.345, "east": -6.10},
    places_queries=(
        # Trades
        "plumber", "electrician", "builder", "painter and decorator", "landscaper",
        "gardener", "car mechanic", "carpenter", "roofer", "tiler", "locksmith",
        "handyman", "plasterer",
        # Shops & food
        "cafe", "takeaway", "butcher", "bakery", "convenience store", "florist",
        "dry cleaner", "tailor alterations", "hardware store",
        # Beauty & health
        "hair salon", "barber", "beauty salon", "nail salon", "physiotherapist",
        "massage therapist", "dog groomer",
    ),
    places_suffix=" in South Dublin",
    language="en", region="IE",
    chains={
        "tesco", "tesco express", "dunnes stores", "supervalu", "centra", "spar",
        "londis", "lidl", "aldi", "mace", "daybreak", "gala", "circle k",
        "applegreen", "maxol", "boots", "mcdonald's", "mcdonalds", "supermac's",
        "supermacs", "burger king", "kfc", "subway", "starbucks", "costa",
        "costa coffee", "insomnia", "butlers", "butlers chocolate cafe",
        "domino's", "dominos", "apache pizza", "four star pizza", "papa john's",
        "bank of ireland", "aib", "ptsb", "an post", "specsavers", "vision express",
        "paddy power", "boylesports", "ladbrokes", "peter mark", "toni & guy",
        "halfords", "woodie's", "woodies", "homestore and more", "eurogiant",
        "dealz", "penneys", "o'briens", "o'briens sandwich bar", "chopped",
        "camile thai", "milano", "eddie rocket's", "eddie rockets", "frank & honest",
        "carphone warehouse", "three", "vodafone", "eir", "lloydspharmacy",
        "mccabes pharmacy", "hickey's pharmacy", "life pharmacy", "screwfix",
        "chadwicks", "brooks", "local link", "topaz",
    },
    osm_query=_dublin_osm,
    keep=_dublin_keep,
    score=_dublin_score,
    crawl=False,
    default_min_score=0,
    places_pages=2,
)


CAMPAIGNS = {c.key: c for c in (PANAMA, DUBLIN_SOUTH)}
