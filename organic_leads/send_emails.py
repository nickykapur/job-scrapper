#!/usr/bin/env python3
"""Send the Spanish outreach emails through Gmail, built to stay out of spam.

Runs from GitHub Actions ("Panama Leads - Send Emails", "Dublin South - Send
Emails"). Each run:

  1. reads the leads from the encrypted results page,
  2. checks your Gmail inbox (IMAP): replies stop follow-ups, "BAJA" replies
     and bounced addresses are blocked forever,
  3. skips addresses whose domain cannot receive mail (DNS MX check),
  4. sends due follow-ups first, then new first contacts, within the warm-up
     limit (10/day in week 1, 20/day in week 2, then 25/day), with a random
     1-3 minute gap between emails,
  5. saves who got what in an encrypted state file.

Mode "test" sends a few rendered samples to YOUR OWN address only and
records nothing, so you can check how they look and whether they hit spam.

Logs print counts only: this repository's Actions logs are public.

Environment: LEADS_PASSWORD, SMTP_USER (your Gmail), SMTP_PASSWORD (a Google
App Password), SENDER_DETAILS (JSON, see templates/datos_remitente.example.json).
Optional: SMTP_HOST/SMTP_PORT (default Gmail), IMAP_HOST, TEST_TO.
"""

from __future__ import annotations

import argparse
import email
import imaplib
import json
import os
import random
import re
import smtplib
import sys
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr, formatdate, getaddresses, make_msgid
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from build_page import read_page  # noqa: E402
from crypto_util import decrypt_json, encrypt_json  # noqa: E402

PANAMA = timezone(timedelta(hours=-5))
TZ = PANAMA                       # set from --timezone
TEMPLATES = HERE / "templates"    # set from --templates
TEST_LABEL = "PRUEBA"             # set from --test-label
TITLE = "Panama leads"            # set from --title
# Template ids as stored in the state file. File names: <id>.txt, or the
# English aliases first.txt / followup.txt.
FIRST, FOLLOW = "primer_contacto", "seguimiento"
ALIASES = {FIRST: "first", FOLLOW: "followup"}
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,24}")
BAJA_RE = re.compile(r"\b(baja|unsubscribe|no me escriban|no nos escriban|remover|eliminar|"
                     r"remove me|take me off|stop emailing|don'?t (?:email|contact) (?:me|us)|"
                     r"not interested)\b",
                     re.IGNORECASE)
BOUNCE_FROM = ("mailer-daemon", "postmaster")


# ----------------------------------------------------------------- state
def new_state() -> dict:
    return {"first_send": None, "sent": [], "suppressed": {}, "replied": [],
            "inbox_checked": None}


def load_state(path: Path, password: str) -> dict:
    if not path.exists():
        return new_state()
    state = new_state()
    state.update(decrypt_json(json.loads(path.read_text()), password))
    return state


def save_state(state: dict, path: Path, password: str) -> None:
    path.write_text(json.dumps(encrypt_json(state, password)))


def today() -> datetime:
    return datetime.now(TZ)


def daily_limit(state: dict, cap: int, now: datetime) -> int:
    """Warm-up: a new sender ramps up slowly or Gmail starts filtering it."""
    if not state["first_send"]:
        return min(10, cap)
    days = (now.date() - datetime.fromisoformat(state["first_send"]).date()).days
    return min(10 if days < 7 else 20 if days < 14 else 25, cap)


def sent_today(state: dict, now: datetime) -> int:
    d = now.date()
    return sum(1 for s in state["sent"]
               if datetime.fromisoformat(s["sent_at"]).astimezone(TZ).date() == d)


# ---------------------------------------------------------------- inbox
def _text_of(msg) -> str:
    parts = []
    for part in msg.walk():
        if part.get_content_type() in ("text/plain", "message/delivery-status") or \
                part.get_content_type() == "text/rfc822-headers":
            payload = part.get_payload(decode=True)
            if payload:
                parts.append(payload.decode(part.get_content_charset() or "utf-8", "replace"))
            elif isinstance(part.get_payload(), list):
                parts.extend(str(p) for p in part.get_payload())
    return "\n".join(parts)


def classify_message(raw: bytes, contacted: set[str]) -> list[tuple[str, str]]:
    """[(email, 'replied'|'baja'|'bounce')] for one inbox message."""
    msg = email.message_from_bytes(raw)
    sender = (getaddresses([msg.get("From", "")]) or [("", "")])[0][1].lower()
    body = _text_of(msg)
    if any(sender.startswith(b) for b in BOUNCE_FROM) or \
            "delivery status notification" in (msg.get("Subject") or "").lower():
        hits = {e.lower() for e in EMAIL_RE.findall(body)} & contacted
        return [(e, "bounce") for e in hits]
    if sender in contacted:
        # Only look at what they wrote, not the quoted original (which has "BAJA").
        own = re.split(r"\n\s*(?:>|El .{5,80} escribió:|On .{5,80} wrote:)", body, maxsplit=1)[0]
        subject = msg.get("Subject") or ""
        kind = "baja" if BAJA_RE.search(own) or BAJA_RE.search(subject.replace("Re:", "")) \
            else "replied"
        return [(sender, kind)]
    return []


def check_inbox(state: dict, host: str, user: str, password: str) -> dict:
    contacted = {s["email"] for s in state["sent"]}
    counts = {"replied": 0, "baja": 0, "bounce": 0}
    if not contacted:
        return counts
    since = state["inbox_checked"] or state["first_send"] or today().isoformat()
    since_d = (datetime.fromisoformat(since) - timedelta(days=2)).strftime("%d-%b-%Y")
    with imaplib.IMAP4_SSL(host) as imap:
        imap.login(user, password)
        imap.select("INBOX", readonly=True)
        _, data = imap.search(None, "SINCE", since_d)
        ids = data[0].split()[-500:]
        for i in ids:
            _, msg_data = imap.fetch(i, "(BODY.PEEK[])")
            raw = next((p[1] for p in msg_data if isinstance(p, tuple)), None)
            if not raw:
                continue
            for addr, kind in classify_message(raw, contacted):
                if kind == "replied":
                    if addr not in state["replied"]:
                        state["replied"].append(addr)
                        counts["replied"] += 1
                elif addr not in state["suppressed"]:
                    state["suppressed"][addr] = kind
                    counts[kind] += 1
                    if addr not in state["replied"] and kind == "baja":
                        state["replied"].append(addr)
    state["inbox_checked"] = today().isoformat()
    return counts


# ------------------------------------------------------------ DNS check
_mx_cache: dict[str, bool | None] = {}


def domain_accepts_mail(addr: str) -> bool | None:
    """True / False, or None when DNS itself failed (try again next run)."""
    import dns.exception
    import dns.resolver
    domain = addr.rsplit("@", 1)[1]
    if domain in _mx_cache:
        return _mx_cache[domain]
    ok: bool | None
    try:
        dns.resolver.resolve(domain, "MX", lifetime=10)
        ok = True
    except (dns.resolver.NXDOMAIN, dns.resolver.NoNameservers):
        ok = False
    except dns.resolver.NoAnswer:
        try:  # no MX: mail falls back to the A record
            dns.resolver.resolve(domain, "A", lifetime=10)
            ok = True
        except dns.exception.DNSException:
            ok = False
    except dns.exception.DNSException:
        ok = None
    _mx_cache[domain] = ok
    return ok


# -------------------------------------------------------------- choosing
def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def first_email(lead: dict) -> str:
    for e in (lead.get("emails") or "").split(";"):
        e = e.strip().lower()
        if EMAIL_RE.fullmatch(e):
            return e
    return ""


def due_followups(state: dict, now: datetime, days: int) -> list[dict]:
    done = {s["email"] for s in state["sent"] if s["template"] == FOLLOW}
    blocked = set(state["suppressed"]) | set(state["replied"]) | done
    out = []
    for s in state["sent"]:
        if s["template"] != FIRST or s["email"] in blocked:
            continue
        if now - datetime.fromisoformat(s["sent_at"]) >= timedelta(days=days):
            out.append(s)
    return out


def new_candidates(leads: list[dict], state: dict, min_score: int) -> list[tuple[str, dict]]:
    contacted = {s["email"] for s in state["sent"]}
    contacted_names = {norm(s["name"]) for s in state["sent"]}
    out, seen = [], set()
    for lead in sorted(leads, key=lambda l: -int(l.get("score") or 0)):
        to = first_email(lead)
        if not to or int(lead.get("score") or 0) < min_score:
            continue
        n = norm(lead.get("name", ""))
        if to in contacted or to in state["suppressed"] or n in contacted_names or to in seen:
            continue
        seen.add(to)
        out.append((to, lead))
    return out


# -------------------------------------------------------------- composing
class Defaults(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def template_path(tname: str) -> Path:
    p = TEMPLATES / f"{tname}.txt"
    return p if p.exists() else TEMPLATES / f"{ALIASES.get(tname, tname)}.txt"


def load_template(path: Path) -> tuple[str, str]:
    subject, body, _ = load_template_full(path)
    return subject, body


def load_template_full(path: Path) -> tuple[str, str, str]:
    """(subject, body, sender name). Header lines: optional 'De: Name',
    then 'Asunto: ...'."""
    text = path.read_text(encoding="utf-8")
    sender = ""
    first, _, rest = text.partition("\n")
    if first.lower().startswith(("de:", "from:")):
        sender = first.split(":", 1)[1].strip()
        first, _, rest = rest.partition("\n")
    if not first.lower().startswith(("asunto:", "subject:")):
        sys.exit(f"{path.name}: needs an 'Asunto: ...' line at the top")
    return first.split(":", 1)[1].strip(), rest.lstrip("\n"), sender


def render(template: str, business: str, datos: dict) -> str:
    values = Defaults(datos)
    values["nombre_negocio"] = business.strip()
    return template.format_map(values)


def compose(to: str, business: str, tname: str, datos: dict, user: str,
            reply_to_id: str | None = None, subject_prefix: str = "",
            note: str = "") -> EmailMessage:
    subject_t, body_t, sender = load_template_full(template_path(tname))
    msg = EmailMessage()
    # A person's name, not a company's: it reads as a personal email.
    from_name = sender or datos.get("tu_nombre") or datos.get("nombre_granja") or ""
    msg["From"] = formataddr((from_name, user))
    msg["To"] = to
    msg["Subject"] = subject_prefix + render(subject_t, business, datos)
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=user.rsplit("@", 1)[-1])
    msg["List-Unsubscribe"] = f"<mailto:{user}?subject=BAJA>"
    if reply_to_id:  # follow-up threads under the first email in their inbox
        msg["In-Reply-To"] = reply_to_id
        msg["References"] = reply_to_id
    msg.set_content(note + render(body_t, business, datos))
    return msg


def missing_placeholders(datos: dict) -> set[str]:
    missing = set()
    for t in (FIRST, FOLLOW):
        s, b = load_template(template_path(t))
        missing |= set(re.findall(r"\{(\w+)\}", s + b)) - set(datos) - {"nombre_negocio"}
    return missing


# ------------------------------------------------------------------ main
def fetch_leads(url: str, password: str) -> list[dict]:
    r = requests.get(url, timeout=60)
    r.raise_for_status()
    return read_page(r.text, password)


def summary(lines: list[str]) -> None:
    for line in lines:
        print(line)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(f"### {TITLE} – emails\n\n" + "\n".join(f"- {l}" for l in lines) + "\n")


def main(smtp_factory=smtplib.SMTP) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["test", "send"], default="test")
    ap.add_argument("--what", choices=["auto", FIRST, FOLLOW], default="auto",
                    help="auto = due follow-ups first, then new contacts")
    ap.add_argument("--leads-url", required=True)
    ap.add_argument("--state", default="state.enc")
    ap.add_argument("--max-per-day", type=int, default=25)
    ap.add_argument("--skip-warmup", action="store_true",
                    help="ignore the 10/20/25 ramp-up and allow --max-per-day today")
    ap.add_argument("--min-score", type=int, default=0)
    ap.add_argument("--followup-days", type=int, default=7)
    ap.add_argument("--templates", default=str(HERE / "templates"),
                    help="folder with the first-contact and follow-up templates")
    ap.add_argument("--timezone", default="America/Panama",
                    help="IANA zone that decides what 'today' is for the daily limit")
    ap.add_argument("--test-label", default="PRUEBA", help="subject tag for test emails")
    ap.add_argument("--title", default="Panama leads", help="heading of the run summary")
    ap.add_argument("--min-gap", type=float, default=60)
    ap.add_argument("--max-gap", type=float, default=180)
    args = ap.parse_args()
    global TZ, TEMPLATES, TEST_LABEL, TITLE
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo(args.timezone)
    TEMPLATES = Path(args.templates)
    TEST_LABEL = args.test_label
    TITLE = args.title

    pw = os.environ["LEADS_PASSWORD"]
    user = os.environ["SMTP_USER"].strip()
    smtp_pw = os.environ["SMTP_PASSWORD"].replace(" ", "")
    datos = json.loads(os.environ["SENDER_DETAILS"])
    missing = missing_placeholders(datos)
    if missing:
        sys.exit("SENDER_DETAILS is missing: " + ", ".join(sorted(missing)))

    state_path = Path(args.state)
    state = load_state(state_path, pw)
    leads = fetch_leads(args.leads_url, pw)
    now = today()

    # ---- test: samples to yourself only, nothing recorded
    if args.mode == "test":
        to = os.environ.get("TEST_TO") or user
        picks = new_candidates(leads, state, args.min_score)[:2]
        if not picks:
            picks = [("", {"name": "Tienda de Ejemplo"})]
        with smtp_factory(os.environ.get("SMTP_HOST", "smtp.gmail.com"),
                          int(os.environ.get("SMTP_PORT", "587")), timeout=60) as smtp:
            smtp.starttls()
            smtp.login(user, smtp_pw)
            for real_to, lead in picks:
                for tname in (FIRST, FOLLOW):
                    note = (f"[{TEST_LABEL}: {real_to or '(example)'}]\n\n")
                    smtp.send_message(compose(to, lead["name"], tname, datos, user,
                                              subject_prefix=f"[{TEST_LABEL}] ", note=note))
        summary([f"Test mode: sent {2 * len(picks)} sample emails to your own address",
                 f"Leads on the page: {len(leads)}",
                 f"New businesses ready to contact: {len(new_candidates(leads, state, args.min_score))}",
                 "Check they arrived in your INBOX (not Spam/Promotions), then run with mode=send."])
        return 0

    # ---- real run
    try:
        inbox = check_inbox(state, os.environ.get("IMAP_HOST", "imap.gmail.com"), user, smtp_pw)
    except (imaplib.IMAP4.error, OSError) as e:
        # Never send without honouring BAJA replies and bounces.
        sys.exit(f"Could not read the Gmail inbox ({type(e).__name__}). In Gmail: "
                 "Settings > See all settings > Forwarding and POP/IMAP > Enable IMAP. "
                 "Nothing was sent.")
    save_state(state, state_path, pw)

    limit = args.max_per_day if args.skip_warmup else daily_limit(state, args.max_per_day, now)
    budget = max(0, limit - sent_today(state, now))

    queue: list[tuple[str, str, str, str | None]] = []  # to, name, template, reply_to_id
    if args.what in ("auto", FOLLOW):
        for s in due_followups(state, now, args.followup_days):
            queue.append((s["email"], s["name"], FOLLOW, s.get("message_id")))
    no_mx = 0
    if args.what in ("auto", FIRST):
        for to, lead in new_candidates(leads, state, args.min_score):
            if len(queue) >= budget:
                break
            ok = domain_accepts_mail(to)
            if ok is False:
                state["suppressed"][to] = "no-mx"
                no_mx += 1
                continue
            if ok is None:
                continue
            queue.append((to, lead["name"], FIRST, None))
    queue = queue[:budget]

    sent = {FIRST: 0, FOLLOW: 0}
    stopped = ""
    host = os.environ.get("SMTP_HOST", "smtp.gmail.com")
    port = int(os.environ.get("SMTP_PORT", "587"))

    def connect():
        conn = smtp_factory(host, port, timeout=60)
        conn.starttls()
        conn.login(user, smtp_pw)
        return conn

    smtp = connect() if queue else None
    try:
        for i, (to, name, tname, reply_id) in enumerate(queue):
            msg = compose(to, name, tname, datos, user, reply_to_id=reply_id)
            try:
                try:
                    smtp.send_message(msg)
                except smtplib.SMTPServerDisconnected:
                    # Long runs: Gmail drops idle connections between emails.
                    smtp = connect()
                    smtp.send_message(msg)
            except smtplib.SMTPRecipientsRefused:
                state["suppressed"][to] = "refused"
                continue
            except smtplib.SMTPException as e:
                stopped = type(e).__name__  # Gmail pushing back: stop for today
                break
            stamp = today().isoformat()
            state["first_send"] = state["first_send"] or stamp
            state["sent"].append({"email": to, "name": name, "template": tname,
                                  "sent_at": stamp, "message_id": msg["Message-ID"]})
            save_state(state, state_path, pw)  # after every email: nothing lost on a crash
            sent[tname] += 1
            if i < len(queue) - 1:
                time.sleep(random.uniform(args.min_gap, args.max_gap))
    finally:
        if smtp is not None:
            try:
                smtp.quit()
            except (smtplib.SMTPException, OSError):
                pass
    save_state(state, state_path, pw)

    remaining = len(new_candidates(leads, state, args.min_score))
    lines = [
        f"Inbox: {inbox['replied']} new replies, {inbox['baja']} asked BAJA, "
        f"{inbox['bounce']} bounced (all blocked from further emails)",
        f"Skipped {no_mx} addresses whose domain can't receive mail",
        f"Daily limit today (warm-up): {limit}",
        f"Sent now: {sent[FIRST]} first contacts, {sent[FOLLOW]} follow-ups",
        f"Total contacted so far: {len({s['email'] for s in state['sent']})}, "
        f"replies: {len(state['replied'])}",
        f"New businesses still to contact: {remaining}",
    ]
    if stopped:
        lines.append(f"Stopped early: Gmail returned {stopped}. Try again tomorrow.")
    summary(lines)
    return 0


if __name__ == "__main__":
    sys.exit(main())
