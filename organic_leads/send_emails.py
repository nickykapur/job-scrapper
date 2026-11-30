#!/usr/bin/env python3
"""Send the Spanish outreach template to leads from find_leads.py.

DRY-RUN BY DEFAULT: it writes previews to ./previews and sends nothing.
Add --send to really send.

Deliverability / anti-spam rules built in:
  * a daily cap (--limit, default 20) and a random 60-180 s gap between mails,
  * one email per business (first-ranked address only),
  * sent.csv remembers who got which template, so nobody gets it twice,
  * suppression.txt: addresses that replied "BAJA" are never mailed again,
  * a List-Unsubscribe header plus the opt-out line in the template.

SMTP settings come from environment variables:
  SMTP_HOST, SMTP_PORT (587), SMTP_USER, SMTP_PASSWORD, FROM_NAME, REPLY_TO
For Gmail use smtp.gmail.com and an App Password (not your normal password).

Examples:
  python send_emails.py leads.csv --datos datos_remitente.json
  python send_emails.py leads.csv --datos datos_remitente.json --send --limit 15
  python send_emails.py leads.csv --datos datos_remitente.json \\
      --template templates/seguimiento.txt --only-contacted-with primer_contacto --send
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import re
import smtplib
import sys
import time
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path

HERE = Path(__file__).resolve().parent


class Defaults(dict):
    def __missing__(self, key):  # leave unknown placeholders visible, don't crash
        return "{" + key + "}"


def load_template(path: Path) -> tuple[str, str]:
    text = path.read_text(encoding="utf-8")
    first, _, body = text.partition("\n")
    if not first.lower().startswith("asunto:"):
        sys.exit(f"{path}: first line must be 'Asunto: ...'")
    return first.split(":", 1)[1].strip(), body.lstrip("\n")


def render(template: str, lead: dict, datos: dict) -> str:
    values = Defaults(datos)
    values["nombre_negocio"] = lead["name"].strip()
    return template.format_map(values)


def read_sent(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("leads_csv")
    ap.add_argument("--datos", required=True, help="JSON with your details (see templates/)")
    ap.add_argument("--template", default=str(HERE / "templates" / "primer_contacto.txt"))
    ap.add_argument("--send", action="store_true", help="really send (default: dry-run)")
    ap.add_argument("--limit", type=int, default=20, help="max emails this run")
    ap.add_argument("--min-score", type=int, default=0)
    ap.add_argument("--only-contacted-with", default="",
                    help="follow-ups: only leads already sent this template name")
    ap.add_argument("--sent-log", default="sent.csv")
    ap.add_argument("--suppression", default="suppression.txt")
    args = ap.parse_args()

    template_path = Path(args.template)
    tname = template_path.stem
    subject_t, body_t = load_template(template_path)
    datos = json.loads(Path(args.datos).read_text(encoding="utf-8"))

    sent_log = Path(args.sent_log)
    sent = read_sent(sent_log)
    already = {(r["email"], r["template"]) for r in sent}
    contacted_with = {r["email"] for r in sent if r["template"] == args.only_contacted_with}
    supp_path = Path(args.suppression)
    suppressed = {l.strip().lower() for l in supp_path.read_text().splitlines()} \
        if supp_path.exists() else set()

    with open(args.leads_csv, encoding="utf-8-sig") as f:
        leads = list(csv.DictReader(f))

    queue = []
    for lead in leads:
        emails = [e for e in lead.get("emails", "").split(";") if e]
        if not emails or int(lead.get("score") or 0) < args.min_score:
            continue
        to = emails[0].lower()
        if to in suppressed or (to, tname) in already:
            continue
        if args.only_contacted_with and to not in contacted_with:
            continue
        queue.append((to, lead))
        if len(queue) >= args.limit:
            break

    print(f"{len(queue)} emails to {'SEND' if args.send else 'preview (dry-run)'} "
          f"with template '{tname}'")
    if not queue:
        return 0

    if not args.send:
        out = Path("previews")
        out.mkdir(exist_ok=True)
        for i, (to, lead) in enumerate(queue, 1):
            slug = re.sub(r"[^a-z0-9]+", "-", lead["name"].lower()).strip("-")[:40]
            (out / f"{i:03d}-{slug}.txt").write_text(
                f"Para: {to}\nAsunto: {render(subject_t, lead, datos)}\n\n"
                f"{render(body_t, lead, datos)}", encoding="utf-8")
        print(f"Previews written to {out}/ — check them, then re-run with --send")
        return 0

    host = os.environ["SMTP_HOST"]
    port = int(os.environ.get("SMTP_PORT", "587"))
    user, password = os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"]
    from_name = os.environ.get("FROM_NAME", datos.get("nombre_granja", ""))
    reply_to = os.environ.get("REPLY_TO", user)

    new_log = not sent_log.exists()
    with smtplib.SMTP(host, port, timeout=60) as smtp, \
            sent_log.open("a", newline="", encoding="utf-8") as logf:
        smtp.starttls()
        smtp.login(user, password)
        log = csv.writer(logf)
        if new_log:
            log.writerow(["email", "name", "template", "sent_at"])
        for i, (to, lead) in enumerate(queue, 1):
            msg = EmailMessage()
            msg["From"] = formataddr((from_name, user))
            msg["To"] = to
            msg["Reply-To"] = reply_to
            msg["Subject"] = render(subject_t, lead, datos)
            msg["Message-ID"] = make_msgid(domain=user.split("@")[-1])
            msg["List-Unsubscribe"] = f"<mailto:{reply_to}?subject=BAJA>"
            msg.set_content(render(body_t, lead, datos))
            try:
                smtp.send_message(msg)
            except smtplib.SMTPException as e:
                print(f"  [{i}] failed: {type(e).__name__}; stopping to protect the account")
                break
            log.writerow([to, lead["name"], tname, datetime.now(timezone.utc).isoformat()])
            logf.flush()
            print(f"  [{i}/{len(queue)}] sent to {lead['name']}")
            if i < len(queue):
                time.sleep(random.uniform(60, 180))
    return 0


if __name__ == "__main__":
    sys.exit(main())
