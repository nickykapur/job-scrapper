#!/usr/bin/env python3
"""Turn leads.csv into one password-protected web page.

The rows are encrypted with AES-256-GCM (key from the password via
PBKDF2-SHA256, 600k rounds) and decrypted in the visitor's browser, so the
page can sit on public GitHub Pages: without the password it shows nothing.

  LEADS_PASSWORD=... python organic_leads/build_page.py leads.csv site/index.html
"""

import base64
import csv
import json
import os
import secrets
import sys
from datetime import datetime, timezone
from hashlib import pbkdf2_hmac
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ITERATIONS = 600_000
TEMPLATE = Path(__file__).resolve().parent / "page_template.html"


def build(csv_path: str, out_path: str, password: str) -> None:
    with open(csv_path, encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        rows, columns = list(reader), reader.fieldnames or []

    salt, iv = secrets.token_bytes(16), secrets.token_bytes(12)
    key = pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS, dklen=32)
    data = AESGCM(key).encrypt(iv, json.dumps(rows, ensure_ascii=False).encode(), None)

    b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
    payload = json.dumps({
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "columns": columns, "iter": ITERATIONS,
        "salt": b64(salt), "iv": b64(iv), "data": b64(data),
    })
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(TEMPLATE.read_text(encoding="utf-8").replace("__PAYLOAD__", payload),
                   encoding="utf-8")
    print(f"Encrypted page with {len(rows)} leads written to {out}")


if __name__ == "__main__":
    pw = os.environ.get("LEADS_PASSWORD")
    if not pw or len(sys.argv) != 3:
        sys.exit("usage: LEADS_PASSWORD=... build_page.py leads.csv out.html")
    build(sys.argv[1], sys.argv[2], pw)
