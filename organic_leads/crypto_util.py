"""Password encryption shared by the results page and the outreach state.

AES-256-GCM with a key derived by PBKDF2-SHA256 (600k rounds). The same
format is decrypted by the browser (WebCrypto) in page_template.html.
"""

import base64
import json
import secrets
from hashlib import pbkdf2_hmac

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ITERATIONS = 600_000


def _key(password: str, salt: bytes, iterations: int) -> bytes:
    return pbkdf2_hmac("sha256", password.encode(), salt, iterations, dklen=32)


def encrypt_json(obj, password: str) -> dict:
    salt, iv = secrets.token_bytes(16), secrets.token_bytes(12)
    data = AESGCM(_key(password, salt, ITERATIONS)).encrypt(
        iv, json.dumps(obj, ensure_ascii=False).encode(), None)
    b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
    return {"iter": ITERATIONS, "salt": b64(salt), "iv": b64(iv), "data": b64(data)}


def decrypt_json(payload: dict, password: str):
    d = base64.b64decode
    key = _key(password, d(payload["salt"]), payload["iter"])
    return json.loads(AESGCM(key).decrypt(d(payload["iv"]), d(payload["data"]), None))
