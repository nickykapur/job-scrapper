"""Offline simulation of the Gmail sender: python organic_leads/test_send_emails.py"""

import json
import os
import sys
import tempfile
from datetime import datetime, timedelta
from email.message import EmailMessage
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import send_emails as se  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402
se.ZoneInfo = ZoneInfo

DATOS = json.loads((Path(__file__).resolve().parent / "templates" /
                    "datos_remitente.example.json").read_text())
ME = "granja@gmail.com"


class FakeSMTP:
    outbox: list = []
    fail_after: int | None = None

    connects = 0
    drop_once = False

    def __init__(self, *a, **k): FakeSMTP.connects += 1
    def quit(self): pass
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def starttls(self): pass
    def login(self, u, p): assert u == ME and p == "abcdabcdabcdabcd"

    def send_message(self, msg):
        if FakeSMTP.drop_once:
            FakeSMTP.drop_once = False
            raise se.smtplib.SMTPServerDisconnected("idle")
        if FakeSMTP.fail_after is not None and len(FakeSMTP.outbox) >= FakeSMTP.fail_after:
            raise se.smtplib.SMTPDataError(550, b"rate limited")
        FakeSMTP.outbox.append(msg)


class FakeIMAP:
    inbox: list = []

    def __init__(self, host): pass
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def login(self, u, p): pass
    def select(self, *a, **k): pass
    def search(self, *a): return "OK", [b" ".join(str(i).encode() for i in range(len(self.inbox)))]
    def fetch(self, i, _): return "OK", [(b"x", self.inbox[int(i)])]


def mail(frm, subject, body):
    m = EmailMessage()
    m["From"], m["Subject"] = frm, subject
    m.set_content(body)
    return bytes(m)


def leads(n):
    return [{"name": f"Tienda {i}", "emails": f"ventas@tienda{i}.pa", "score": str(100 - i)}
            for i in range(n)]


def run(day, mode="send", what="auto", page=None, extra=()):
    se.today = lambda: day
    se.fetch_leads = lambda url, pw: page
    sys.argv = ["x", "--mode", mode, "--what", what, "--leads-url", "u",
                "--state", str(STATE), "--min-gap", "0", "--max-gap", "0", *extra]
    FakeSMTP.outbox = []
    se.main(smtp_factory=FakeSMTP)
    return FakeSMTP.outbox


def test_full_simulation():
    global STATE
    STATE = Path(tempfile.mkdtemp()) / "state.enc"
    os.environ.update(LEADS_PASSWORD="pw", SMTP_USER=ME, SMTP_PASSWORD="abcd abcd abcd abcd",
                      SENDER_DETAILS=json.dumps(DATOS))
    se.imaplib.IMAP4_SSL = FakeIMAP
    se.domain_accepts_mail = lambda a: "tienda3." not in a  # tienda3.pa: dead domain
    page = leads(60)
    d0 = datetime(2026, 12, 1, 9, 41, tzinfo=se.PANAMA)

    # Test mode: only to me, nothing recorded.
    out = run(d0, mode="test", page=page)
    assert out and all(m["To"] == ME for m in out) and "[PRUEBA]" in out[0]["Subject"]
    assert not STATE.exists()

    # Day 1: warm-up = 10, dead domain skipped, best scores first.
    out = run(d0, page=page)
    assert len(out) == 10 and all(m["To"] != "ventas@tienda3.pa" for m in out)
    assert out[0]["To"] == "ventas@tienda0.pa" and "finca" in out[0]["Subject"]
    body = out[0].get_content()
    assert "Tienda 0" in body and "{" not in body and out[0]["List-Unsubscribe"]
    first_ids = {m["To"]: m["Message-ID"] for m in out}
    assert STATE.read_text().count("tienda") == 0  # state is encrypted

    # Same day again: limit already used.
    assert run(d0 + timedelta(hours=2), page=page) == []

    # Inbox: tienda0 replies, tienda1 says BAJA (quoting our footer), tienda2 bounces.
    FakeIMAP.inbox = [
        mail("ventas@tienda0.pa", "Re: Huevos", "Hola, nos interesa. ¿Precio?\n\n> Si prefieren... BAJA"),
        mail("ventas@tienda1.pa", "Re: Huevos", "BAJA por favor\n> texto"),
        mail("Mail Delivery Subsystem <mailer-daemon@googlemail.com>",
             "Delivery Status Notification (Failure)",
             "Address not found: ventas@tienda2.pa could not be delivered"),
        mail("otro@cliente.pa", "Hola", "unrelated"),
    ]

    # Day 8: warm-up 20; follow-ups only to tienda4..10 (not replied/baja/bounced).
    out = run(d0 + timedelta(days=7), page=page)
    follow = [m for m in out if m["Subject"].startswith("Re:")]
    assert len(out) == 20
    assert {m["To"] for m in follow} == set(first_ids) - {
        "ventas@tienda0.pa", "ventas@tienda1.pa", "ventas@tienda2.pa"}
    assert all(m["In-Reply-To"] == first_ids[m["To"]] for m in follow)  # threaded
    state = se.load_state(STATE, "pw")
    assert state["suppressed"] == {"ventas@tienda1.pa": "baja", "ventas@tienda2.pa": "bounce",
                                   "ventas@tienda3.pa": "no-mx"}
    assert "ventas@tienda0.pa" in state["replied"]

    # Day 15: follow-ups for day-8 contacts only; never a second follow-up.
    day8_new = {m["To"] for m in out if not m["Subject"].startswith("Re:")}
    FakeIMAP.inbox = []
    out = run(d0 + timedelta(days=14), page=page)
    follow15 = {m["To"] for m in out if m["Subject"].startswith("Re:")}
    assert len(out) == 25 and follow15 == day8_new
    all_first = [s["email"] for s in se.load_state(STATE, "pw")["sent"] if s["template"] == "primer_contacto"]
    assert len(all_first) == len(set(all_first))

    # Gmail pushes back mid-run: stop, keep what was sent.
    FakeSMTP.fail_after = 3
    before = len(se.load_state(STATE, "pw")["sent"])
    run(d0 + timedelta(days=16), page=page)
    FakeSMTP.fail_after = None
    assert len(se.load_state(STATE, "pw")["sent"]) == before + 3


def test_skip_warmup_and_reconnect():
    global STATE
    STATE = Path(tempfile.mkdtemp()) / "state.enc"
    os.environ.update(LEADS_PASSWORD="pw", SMTP_USER=ME, SMTP_PASSWORD="abcdabcdabcdabcd",
                      SENDER_DETAILS=json.dumps(DATOS))
    se.imaplib.IMAP4_SSL = FakeIMAP
    FakeIMAP.inbox = []
    se.domain_accepts_mail = lambda a: True
    FakeSMTP.connects, FakeSMTP.drop_once = 0, True
    out = run(datetime(2026, 12, 1, 9, 41, tzinfo=se.PANAMA), page=leads(89),
              extra=("--skip-warmup", "--max-per-day", "100"))
    assert len(out) == 89 and len({m["To"] for m in out}) == 89
    assert FakeSMTP.connects == 2  # dropped once, reconnected, carried on


def test_dublin_templates_and_timezone():
    global STATE
    STATE = Path(tempfile.mkdtemp()) / "state.enc"
    os.environ.update(LEADS_PASSWORD="pw", SMTP_USER=ME, SMTP_PASSWORD="abcdabcdabcdabcd",
                      SENDER_DETAILS="{}")
    se.imaplib.IMAP4_SSL = FakeIMAP
    FakeIMAP.inbox = []
    se.domain_accepts_mail = lambda a: True
    tpl = str(Path(__file__).resolve().parent / "templates" / "dublin_south")
    page = [{"name": "Murphy Plumbing", "emails": "murphyplumbing@gmail.com", "score": "7"}]
    extra = ("--templates", tpl, "--timezone", "Europe/Dublin", "--test-label", "TEST")
    d = datetime(2026, 12, 16, 13, 41, tzinfo=se.ZoneInfo("Europe/Dublin"))
    out = run(d, mode="test", page=page, extra=extra)
    assert out[0]["Subject"] == "[TEST] A website for Murphy Plumbing?" and out[0]["To"] == ME
    out = run(d, page=page, extra=extra)
    assert len(out) == 1 and out[0]["From"] == f"Danny <{ME}>"
    assert "Murphy Plumbing" in out[0].get_content() and "{" not in out[0].get_content()
    # "not interested" replies opt them out for good
    FakeIMAP.inbox = [mail("murphyplumbing@gmail.com", "Re: A website", "Not interested thanks\n> ...")]
    assert run(d + timedelta(days=8), page=page, extra=extra) == []
    assert se.load_state(STATE, "pw")["suppressed"] == {"murphyplumbing@gmail.com": "baja"}


def test_limits():
    s = se.new_state()
    d = datetime(2026, 12, 1, tzinfo=se.PANAMA)
    assert se.daily_limit(s, 25, d) == 10
    s["first_send"] = d.isoformat()
    assert [se.daily_limit(s, 25, d + timedelta(days=n)) for n in (6, 7, 14)] == [10, 20, 25]
    assert se.daily_limit(s, 15, d + timedelta(days=30)) == 15


if __name__ == "__main__":
    test_limits(); print("ok test_limits")
    test_full_simulation(); print("ok test_full_simulation")
    test_skip_warmup_and_reconnect(); print("ok test_skip_warmup_and_reconnect")
    test_dublin_templates_and_timezone(); print("ok test_dublin_templates_and_timezone")
