"""Offline tests: python panama_jobs/test_panama_jobs.py"""

import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run  # noqa: E402
from sources import PANAMA, parse_konzerta, parse_linkedin  # noqa: E402


def job(title, company="Acme", desc="", jid="kz-1", posted=None, source="konzerta",
        location="Panamá, Panamá"):
    return {"id": jid, "source": source, "title": title, "company": company,
            "location": location, "posted": posted or "", "url": "https://x/1",
            "mode": "", "description": desc}


def area(title, area_id=None, desc=""):
    return run.classify({**job(title, desc=desc), "area_id": area_id})


def test_classify_from_farmed_titles():
    assert area("Full Stack Developer", 19) == "software"
    assert area("Programador Junior") == "software"             # outside the tech area
    assert area("Analista Desarrollador") == "software"
    assert area("Desarrollador de Negocios Logísticos Junior") is None
    assert area("Científico de Datos", 19) == "data"
    assert area("Analista de Datos") == "data"
    assert area("Especialista IA Generativa", 19) == "data"
    assert area("Analista de Ciberseguridad", 19) == "infra"
    assert area("Arquitecto(a) de Soluciones", 19) == "infra"   # "(a)" ignored
    assert area("Arquitecto dibujante") is None                 # building architect
    assert area("IT Support Tier1", 19) == "support"
    assert area("Soporte Técnico Automotriz") is None
    assert area("QA Tester", 19) == "qa"
    assert area("Coordinador de Calidad QA/QC") is None
    assert area("PROJECT MANAGER", 19) == "product"             # tech area only
    assert area("PROJECT MANAGER", 4) is None                   # construction
    assert area("Especialista en Redes Sociales y Comunicación Externa") is None
    assert area("Técnico de Sistemas de Detección y Alarma Contra Incendio", 19) is None
    assert area("Líder Técnico de Innovación", 19) == "product"
    assert area("Pasante de tecnología", 19) == "other"
    assert area("Gerente de Contabilidad", 1) is None


def test_open_page_roundtrip():
    import tempfile
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "organic_leads"))
    from build_page import build_rows, read_page
    out = Path(tempfile.mkdtemp()) / "i.html"
    rows = [{"title": "Dev </script><script>alert(1)</script>", "profiles": ["software"]}]
    build_rows(rows, ["title", "profiles"], str(out), None, template=run.TEMPLATE)
    page = out.read_text()
    assert "</script><script>alert" not in page and page.count("</script>") == 2
    assert read_page(page, None) == rows


def test_location_filter():
    assert run.in_panama(job("x", location="Panama City, Panamá, Panama"))
    assert not run.in_panama(job("x", location="Panama City, FL"))
    assert not run.in_panama(job("x", location="Panama City Beach, Florida, United States"))


def test_merge_keeps_first_seen_dedupes_and_expires():
    now = datetime(2026, 12, 30, 12, tzinfo=PANAMA)
    old = {**job("Analista Comercial", jid="kz-1", posted=(now - timedelta(days=3)).isoformat()),
           "first_seen": (now - timedelta(days=3)).isoformat()}
    old_kz = {**job("Data Analyst", jid="kz-9", posted=(now - timedelta(days=90)).isoformat()),
              "first_seen": (now - timedelta(days=40)).isoformat()}
    closed = {**job("QA Tester", jid="kz-7", posted=(now - timedelta(days=5)).isoformat()),
              "first_seen": (now - timedelta(days=5)).isoformat()}
    stale_li = {**job("Developer", jid="li-8", source="linkedin", posted=(now - timedelta(days=40)).isoformat()),
                "first_seen": (now - timedelta(days=40)).isoformat()}
    li_dup = {**job("Key Account Manager", jid="li-5", source="linkedin", posted=now.isoformat()),
              "first_seen": (now - timedelta(days=1)).isoformat()}
    fresh = [job("Analista Comercial", jid="kz-1", posted=old["posted"]),            # same ad again
             job("key account manager", jid="kz-2", posted=now.isoformat())]       # same job as li-5
    live = {"kz-1", "kz-2", "kz-9"}                                                  # kz-7 was taken down
    out = run.merge([old, old_kz, closed, stale_li, li_dup], fresh, now, keep_days=30, konzerta_live=live)
    ids = sorted(j["id"] for j in out)
    assert ids == ["kz-1", "kz-2", "kz-9"], ids   # old Konzerta ad kept while live; Konzerta copy wins
    by = {j["id"]: j for j in out}
    assert by["kz-1"]["first_seen"] == old["first_seen"]
    assert by["kz-2"]["first_seen"] == li_dup["first_seen"]
    # partial sweep: nothing is dropped as "closed"
    out2 = run.merge([old, closed], [], now, keep_days=30, konzerta_live=None)
    assert {j["id"] for j in out2} == {"kz-1", "kz-7"}


def test_parse_konzerta():
    j = parse_konzerta({"id": 1118715442, "titulo": "Gerente de Contabilidad ", "empresa": "Confidencial",
                        "confidencial": True, "localizacion": "Panama City, Panamá",
                        "fechaHoraPublicacion": "30-12-2026 14:59:50", "modalidadTrabajo": "Presencial",
                        "detalle": "<p>Buscamos&nbsp;un <b>Gerente</b></p><p>Requisitos</p>"})
    assert j["id"] == "kz-1118715442" and j["title"] == "Gerente de Contabilidad"
    assert j["url"] == "https://www.konzerta.com/empleos/1118715442.html"
    assert j["posted"] == "2026-12-30T14:59:50-05:00"
    assert j["description"] == "Buscamos un Gerente \nRequisitos" or "Buscamos" in j["description"]


def test_parse_linkedin():
    html = '''<li><div class="base-card"><a class="base-card__full-link"
      href="https://pa.linkedin.com/jobs/view/business-analyst-at-pedidosya-4497187066?position=1&amp;x=y">
      <h3 class="base-search-card__title">
            Business Analyst &amp; Ops
          </h3>
      <h4 class="base-search-card__subtitle"><a href="https://pa.linkedin.com/company/pedidosya">PedidosYa</a></h4>
      <span class="job-search-card__location">Panama City, Panamá, Panama</span>
      <time class="job-search-card__listdate" datetime="2026-12-24">1 week ago</time></div></li>
      <li><div>no job here</div></li>'''
    jobs = parse_linkedin(html)
    assert len(jobs) == 1
    j = jobs[0]
    assert j["id"] == "li-4497187066" and j["title"] == "Business Analyst & Ops"
    assert j["company"] == "PedidosYa" and j["location"] == "Panama City, Panamá, Panama"
    assert j["url"] == "https://www.linkedin.com/jobs/view/business-analyst-at-pedidosya-4497187066"
    assert j["posted"].startswith("2026-12-24")


def test_english_detection_real_wording():
    from english import classify_english as e
    assert e("Analista", "Idiomas: inglés avanzado, indispensable.") == "required"
    assert e("Analista", "Inglés nivel B2 o superior. (Obligatorio)") == "required"
    assert e("Secretaria Ejecutiva Bilingüe", "Buscamos secretaria.") == "required"
    assert e("Analista de Compras", "Inglés nivel intermedio (para comunicación fluida con proveedores)") == "some"
    assert e("Contador", "Excel avanzado. Inglés básico.") == "some"
    assert e("Mercadeo", "Nivel intermedio de inglés (deseable).") == "plus"
    assert e("Tráfico", "Inglés básico a intermedio (preferible, no indispensable).") == "plus"
    assert e("Asistente", "No se requiere dominio del idioma inglés.") == "not_needed"
    assert e("Cajero", "Beneficios: cursos de inglés, seguro médico.") == "not_mentioned"
    assert e("Chofer", "Certificado de antecedentes traducido al inglés y apostillado.") == "not_mentioned"
    assert e("Chofer", "Licencia de conducir vigente.") == "not_mentioned"
    english_ad = ("We are looking for a developer to join our team. You will work with the product team "
                  "and our clients. Requirements: 3 years of experience in software development, skills "
                  "in Python and SQL. We offer remote work and you will be part of a growing team that "
                  "is building the future of payments in the region with the best people.")
    assert e("Backend Developer", english_ad) == "required"   # the ad itself is in English
    assert e("Data Analyst", None) == "unknown"                # LinkedIn post not read


def test_linkedin_post_parser():
    from sources import parse_linkedin_post
    page = ('<div class="description__text"><div class="show-more-less-html__markup relative">'
            '<p>Requirements:</p><ul><li>Advanced English</li></ul></div></div>')
    assert "Requirements:" in parse_linkedin_post(page) and "Advanced English" in parse_linkedin_post(page)
    assert parse_linkedin_post("<html>blocked</html>") is None


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
