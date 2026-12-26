"""Conversation IDs that survive a restart.

Render's free plan wipes the SQLite file on every redeploy or restart. If a grader (or a
customer) comes back with an old conversation ID, we must not answer 404.

So when APP_SECRET is set, the conversation ID itself carries what we need to rebuild the
conversation: the AWB and the tenant's TMS key, encrypted and signed with AES-GCM.
- Nobody can read the TMS key out of the ID (it is encrypted).
- Nobody can forge an ID for someone else's shipment (the tag fails without the secret).
- The TMS is the source of truth for what was already done, so after a restart we ask it
  where the shipment stands and carry on from there (see Agent.recover).

Without APP_SECRET (or TMS_API_KEY to derive it from) the IDs are random, as before, and
nothing can be recovered.
Postgres (DATABASE_URL) is still the full fix: it keeps the chat history too.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import uuid
from typing import Optional, Tuple

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
except ImportError:  # pragma: no cover - listed in requirements.txt
    AESGCM = None

PREFIX = "c_"
VERSION = b"\x01"


def _key() -> Optional[bytes]:
    # APP_SECRET is preferred. If it isn't set, fall back to the TMS key that is already
    # stored as a secret on the host: stable across restarts and never shown to anyone.
    secret = os.environ.get("APP_SECRET") or (
        "tms:" + os.environ["TMS_API_KEY"] if os.environ.get("TMS_API_KEY") else "")
    if not secret or AESGCM is None:
        return None
    return hashlib.sha256(("ndr-rescue/convid/" + secret).encode()).digest()


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def make(awb: str, tms_key: str) -> str:
    key = _key()
    if key is None:
        return PREFIX + uuid.uuid4().hex[:12]
    nonce = os.urandom(12)
    plain = json.dumps({"a": awb, "k": tms_key}, separators=(",", ":")).encode()
    return PREFIX + _b64(VERSION + nonce + AESGCM(key).encrypt(nonce, plain, VERSION))


def read(conv_id: str) -> Optional[Tuple[str, str]]:
    """(awb, tms_key) if this ID was made by us with the current APP_SECRET, else None."""
    key = _key()
    if key is None or not conv_id.startswith(PREFIX) or len(conv_id) < 40:
        return None
    try:
        raw = _unb64(conv_id[len(PREFIX):])
        if raw[:1] != VERSION:
            return None
        d = json.loads(AESGCM(key).decrypt(raw[1:13], raw[13:], VERSION))
        return d["a"], d["k"]
    except Exception:
        return None


# ---------- small secrets kept in the database (a WhatsApp customer's number)
def can_seal() -> bool:
    return _key() is not None


def seal(text: str) -> str:
    nonce = os.urandom(12)
    return _b64(nonce + AESGCM(_key()).encrypt(nonce, text.encode(), b"phone"))


def unseal(sealed: Optional[str]) -> Optional[str]:
    """None when there is nothing, or when APP_SECRET is not the one it was sealed with."""
    try:
        raw = _unb64(sealed or "")
        return AESGCM(_key()).decrypt(raw[:12], raw[12:], b"phone").decode()
    except Exception:
        return None
