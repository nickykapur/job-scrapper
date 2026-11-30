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


if __name__ == "__main__":
    for fn in [v for k, v in dict(globals()).items() if k.startswith("test_")]:
        fn()
        print("ok", fn.__name__)
