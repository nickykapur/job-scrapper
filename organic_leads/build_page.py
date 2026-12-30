#!/usr/bin/env python3
"""Turn leads.csv into one password-protected web page.

The rows are encrypted with AES-256-GCM (key from the password via
PBKDF2-SHA256, 600k rounds) and decrypted in the visitor's browser, so the
page can sit on public GitHub Pages: without the password it shows nothing.

  LEADS_PASSWORD=... python organic_leads/build_page.py leads.csv site/index.html
"""

import csv
import html
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from crypto_util import decrypt_json, encrypt_json  # noqa: E402

TEMPLATE = Path(__file__).resolve().parent / "page_template.html"


def build_rows(rows: list[dict], columns: list[str], out_path: str, password: str | None,
               status: dict | None = None, title: str = "Panama organic leads",
               lang: str = "es", region: str = "PA", template: Path | None = None,
               extra: dict | None = None) -> None:
    """Write the page. `status` (counts only, not encrypted) is shown above the
    password box, e.g. {"state": "running", "checked": 40, "total": 180}."""
    now = datetime.now(timezone.utc)
    payload = json.dumps({
        "generated": now.strftime("%Y-%m-%d"),
        "updated": now.isoformat(timespec="seconds"),
        "status": status or {"state": "done"},
        "lang": lang, "region": region, **(extra or {}),
        "columns": columns,
        # No password: an open page (public data only, e.g. job ads).
        **(encrypt_json(rows, password) if password else {"rows": rows}),
    }).replace("<", "\\u003c")  # a "</script>" inside the data can't end the tag
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    page = ((template or TEMPLATE).read_text(encoding="utf-8")
            .replace("__TITLE__", html.escape(title)).replace("__LANG__", html.escape(lang))
            .replace("__PAYLOAD__", payload))
    out.write_text(page, encoding="utf-8")


def build(csv_path: str, out_path: str, password: str) -> None:
    with open(csv_path, encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        rows, columns = list(reader), reader.fieldnames or []
    build_rows(rows, columns, out_path, password)
    print(f"Encrypted page with {len(rows)} leads written to {out_path}")


def read_page(html: str, password: str | None) -> list[dict]:
    """Inverse of build(): the lead rows inside a published page."""
    m = re.search(r'<script id="payload" type="application/json">(.*?)</script>', html, re.S)
    if not m:
        raise ValueError("no leads payload in page")
    payload = json.loads(m.group(1))
    if "rows" in payload:  # open page
        return payload["rows"]
    return decrypt_json(payload, password)


if __name__ == "__main__":
    pw = os.environ.get("LEADS_PASSWORD")
    if not pw or len(sys.argv) != 3:
        sys.exit("usage: LEADS_PASSWORD=... build_page.py leads.csv out.html")
    build(sys.argv[1], sys.argv[2], pw)
