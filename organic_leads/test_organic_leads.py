"""Offline tests: python -m pytest organic_leads/ (or python organic_leads/test_organic_leads.py)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from email_extract import (contact_links, decode_cfemail, extract_contacts,  # noqa: E402
                           is_social, rank_emails)
from find_leads import is_chain, merge_and_filter, parse_osm  # noqa: E402
from send_emails import load_template, render  # noqa: E402

HTML = """
<html><body>
  <a href="mailto:Ventas@GranjaVerde.com.pa?subject=hola">Escríbenos</a>
  <p>Pedidos: pedidos [arroba] granjaverde [punto] com [punto] pa</p>
  <p>logo@2x.png  test@example.com  hola@granjaverde.com.pa</p>
  <span class="__cf_email__" data-cfemail="CFEMAIL"></span>
  <a href="https://wa.me/50760001234">WhatsApp</a>
  <a href="https://www.instagram.com/granjaverdepty/">IG</a>
  <a href="/contacto">Contacto</a> <a href="/blog">Blog</a>
  <a href="https://otrositio.com/contact">Other</a>
</body></html>
"""


def cf_encode(email, key=0x42):
    return f"{key:02x}" + "".join(f"{ord(c) ^ key:02x}" for c in email)


def test_extract_contacts():
    html = HTML.replace("CFEMAIL", cf_encode("info@granjaverde.com.pa"))
    c = extract_contacts(html)
    assert c["emails"] == {"ventas@granjaverde.com.pa", "pedidos@granjaverde.com.pa",
                           "hola@granjaverde.com.pa", "info@granjaverde.com.pa"}
    assert c["whatsapp"] == {"50760001234"}
    assert c["instagram"] == {"granjaverdepty"}
    assert contact_links("https://granjaverde.com.pa/", c["links"], 3) == [
        "https://granjaverde.com.pa/contacto"]


def test_decode_and_rank():
    assert decode_cfemail(cf_encode("a@b.co")) == "a@b.co"
    ranked = rank_emails({"juan@gmail.com", "ventas@tienda.pa", "zz@tienda.pa"},
                         "https://www.tienda.pa")
    assert ranked[0] == "ventas@tienda.pa" and ranked[-1] == "juan@gmail.com"
    assert is_social("https://www.instagram.com/x") and not is_social("https://tienda.pa")


def test_chain_filter_and_merge():
    assert is_chain("Super 99") and is_chain("Riba Smith Costa del Este")
    assert not is_chain("Mercado Orgánico La Huerta")
    osm = parse_osm([
        {"type": "node", "id": 1, "lat": 9.0, "lon": -79.5,
         "tags": {"name": "La Huerta Orgánica", "shop": "organic", "website": "lahuerta.pa"}},
        {"type": "node", "id": 2, "lat": 9.0, "lon": -79.5,
         "tags": {"name": "Big Brand", "shop": "supermarket", "brand:wikidata": "Q1"}},
    ])
    assert [l["name"] for l in osm] == ["La Huerta Orgánica"]
    many = [dict(osm[0], name="Cadena Natural", source="google_places:x") for _ in range(4)]
    kept, stats = merge_and_filter(osm + many, min_score=2)
    assert [l["name"] for l in kept] == ["La Huerta Orgánica"]
    assert stats["dropped_many_branches"] == 4


def test_templates_render():
    here = Path(__file__).resolve().parent / "templates"
    for name in ("primer_contacto.txt", "seguimiento.txt"):
        subject, body = load_template(here / name)
        import json
        datos = json.loads((here / "datos_remitente.example.json").read_text())
        out = render(subject, "Deli Sano", datos) + render(body, "Deli Sano", datos)
        assert "{" not in out, name
        assert name != "primer_contacto.txt" or "Deli Sano" in out


def test_page_encryption_roundtrip(tmp_path=None):
    import base64, csv, json, re, tempfile
    from hashlib import pbkdf2_hmac
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from build_page import build
    d = Path(tmp_path or tempfile.mkdtemp())
    with open(d / "l.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerows([["name", "emails"], ["Tienda Ñ", "a@b.pa"]])
    build(str(d / "l.csv"), str(d / "i.html"), "pw")
    html = (d / "i.html").read_text(encoding="utf-8")
    assert "a@b.pa" not in html and "Tienda" not in html  # nothing in the clear
    p = json.loads(re.search(r'id="payload"[^>]*>(.*?)</script>', html, re.S).group(1))
    key = pbkdf2_hmac("sha256", b"pw", base64.b64decode(p["salt"]), p["iter"], dklen=32)
    rows = json.loads(AESGCM(key).decrypt(base64.b64decode(p["iv"]), base64.b64decode(p["data"]), None))
    assert rows == [{"name": "Tienda Ñ", "emails": "a@b.pa"}]


def test_dublin_keeps_only_no_website():
    import campaigns
    import find_leads as f
    f.set_campaign(campaigns.DUBLIN_SOUTH)
    try:
        osm = f.parse_osm([
            {"type": "node", "id": 1, "lat": 53.3, "lon": -6.2,
             "tags": {"name": "Murphy Plumbing", "craft": "plumber", "phone": "087 123 4567"}},
            {"type": "node", "id": 2, "lat": 53.3, "lon": -6.2,
             "tags": {"name": "Has A Site Ltd", "shop": "florist", "phone": "01 555 0000",
                      "website": "https://hasasite.ie"}},
            {"type": "node", "id": 3, "lat": 53.3, "lon": -6.2,
             "tags": {"name": "Rathmines Barbers", "shop": "hairdresser", "email": "cuts@gmail.com",
                      "contact:facebook": "https://facebook.com/rathminesbarbers"}},
            {"type": "node", "id": 4, "lat": 53.3, "lon": -6.2,
             "tags": {"name": "No Contact Cafe", "amenity": "cafe"}},
            {"type": "node", "id": 5, "lat": 53.3, "lon": -6.2,
             "tags": {"name": "Centra", "shop": "convenience", "phone": "01 1"}},
        ])
        kept, stats = f.merge_and_filter(osm, 0)
        names = [l["name"] for l in kept]
        assert names == ["Rathmines Barbers", "Murphy Plumbing"], names  # email ranks first
        assert kept[0]["crawl_status"] == "social-only"
        assert stats["dropped_has_website_or_no_contact"] == 2
        assert stats["dropped_chain_blocklist"] == 1
        assert "[!\"brand:wikidata\"]" in f.overpass_query()
    finally:
        f.set_campaign(campaigns.PANAMA)


def test_publish_keeps_other_campaign_pages():
    import os, subprocess, tempfile
    from publish import Publisher
    d = Path(tempfile.mkdtemp())
    remote = d / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    env = dict(os.environ, PUBLISH_REMOTE=str(remote), GITHUB_TOKEN="x", GITHUB_REPOSITORY="a/b")
    old = dict(os.environ)
    os.environ.update(env)
    try:
        cols = ["name", "emails"]
        Publisher(str(d / "pa"), "pw", cols).publish([{"name": "A"}], {"state": "done"}, force=True)
        Publisher(str(d / "ie"), "pw", cols, subdir="dublin", title="Dublin South leads",
                  lang="en", region="IE").publish([{"name": "B"}], {"state": "done"}, force=True)
        Publisher(str(d / "pa2"), "pw", cols).publish([{"name": "C"}], {"state": "done"}, force=True)
    finally:
        os.environ.clear(); os.environ.update(old)
    files = subprocess.run(["git", "--git-dir", str(remote), "ls-tree", "-r", "--name-only",
                            "gh-pages"], capture_output=True, text=True).stdout.split()
    assert {"index.html", "dublin/index.html", ".nojekyll", "robots.txt"} <= set(files), files
    ie = subprocess.run(["git", "--git-dir", str(remote), "show", "gh-pages:dublin/index.html"],
                        capture_output=True, text=True).stdout
    assert "<title>Dublin South leads</title>" in ie and '"lang": "en"' in ie


if __name__ == "__main__":
    for fn in [v for k, v in dict(globals()).items() if k.startswith("test_")]:
        fn()
        print("ok", fn.__name__)
