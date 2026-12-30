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


def test_matching():
    assert run.match_profiles(job("Analista de Planificación Financiera")) == (["divya"], "title")
    assert run.match_profiles(job("KEY ACCOUNT MANAGER (KAM)")) == (["viresh"], "title")
    both = run.match_profiles(job("Analista Comercial Sr."))
    assert set(both[0]) == {"divya", "viresh"} and both[1] == "title"
    assert run.match_profiles(job("Agente de Atención al Cliente")) == ([], "")  # agent role
    assert run.match_profiles(job("Supervisor de Atención al Cliente"))[0] == ["viresh"]
    assert run.match_profiles(job("Cajero", desc="Requisito: Ingeniería Industrial")) == (["viresh"], "description")
    assert run.match_profiles(job("Vendedor", desc="atención al cliente y ventas")) == ([], "")
    assert run.match_profiles(job("Kpis Assistant"))[0] == []  # whole words only


def test_location_filter():
    assert run.in_panama(job("x", location="Panama City, Panamá, Panama"))
    assert not run.in_panama(job("x", location="Panama City, FL"))
    assert not run.in_panama(job("x", location="Panama City Beach, Florida, United States"))


def test_merge_keeps_first_seen_dedupes_and_expires():
    now = datetime(2026, 12, 30, 12, tzinfo=PANAMA)
    old = {**job("Analista Comercial", jid="kz-1", posted=(now - timedelta(days=3)).isoformat()),
           "first_seen": (now - timedelta(days=3)).isoformat()}
    stale = {**job("Data Analyst", jid="kz-9", posted=(now - timedelta(days=40)).isoformat()),
             "first_seen": (now - timedelta(days=40)).isoformat()}
    fresh = [job("Analista Comercial", jid="kz-1", posted=old["posted"]),          # same ad
             job("analista comercial", jid="li-5", source="linkedin"),             # same job, other site
             job("Key Account Manager", jid="kz-2", posted=now.isoformat())]       # new
    out = run.merge([old, stale], fresh, now, keep_days=30)
    ids = [j["id"] for j in out]
    assert ids == ["kz-2", "kz-1"], ids
    assert out[1]["first_seen"] == old["first_seen"] and out[0]["first_seen"] == now.isoformat()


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


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
