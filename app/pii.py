"""PII masking for anything that leaves our process (LLM prompts) and for logs."""
from __future__ import annotations

import logging
import re

PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)")
PIN = re.compile(r"(?<!\d)\d{5,6}(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
HOUSE = re.compile(r"(?i)\b(flat|house|plot|h\.?\s?no\.?|door|block|b|a|c)[\s.-]*(no\.?\s*)?\d+[a-z]?\b")
LONG_NUM = re.compile(r"\d{4,}")


def mask(text: str, names: tuple[str, ...] = ()) -> str:
    """Remove phone numbers, emails, pincodes, house numbers and known names."""
    t = EMAIL.sub("[EMAIL]", text)
    t = PHONE.sub("[PHONE]", t)
    t = PIN.sub("[PIN]", t)
    t = HOUSE.sub("[HOUSE]", t)
    t = LONG_NUM.sub("[NUM]", t)
    for n in names:
        if n and len(n) > 1:
            t = re.sub(re.escape(n), "[NAME]", t, flags=re.I)
    return t


class PIIFilter(logging.Filter):
    """Masks PII in every log record before it is written."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:
            return True
        record.msg, record.args = mask(msg), None
        return True


def mask_line(line: str) -> str:
    """'Flat 302, Shanti Apartments' -> 'Fl•• •••, Sh•••• Ap••••••' (enough to recognise, not to visit)."""
    out = []
    for w in line.split(" "):
        if any(ch.isdigit() for ch in w):
            out.append("•" * len(w.rstrip(",")) + ("," if w.endswith(",") else ""))
        elif len(w) > 2:
            out.append(w[:2] + "•" * (len(w) - 2))
        else:
            out.append(w)
    return " ".join(out)


# Rupee amounts, ISO dates and toll-free support lines: not personal, and the desk needs to read them.
_READABLE = re.compile(r"(₹\s?[\d,]+|\b1800-\d{3}-\d{3,4}\b|\b20\d\d-\d\d-\d\d\b)")


def mask_desk(text: str) -> str:
    """mask(), but amounts and dates stay readable for the desk."""
    return "".join(part if i % 2 else mask(part) for i, part in enumerate(_READABLE.split(text)))


def mask_record(obj):
    """Mask address fields and free text anywhere in a JSON record (timeline details, outcomes)."""
    if isinstance(obj, list):
        return [mask_record(x) for x in obj]
    if isinstance(obj, str):
        return mask_desk(obj)
    if not isinstance(obj, dict):
        return obj
    out = {}
    for k, v in obj.items():
        if k == "idempotency_key" or not v:
            out[k] = v
        elif k == "line1":
            out[k] = mask_line(str(v))
        elif k == "landmark":
            out[k] = str(v)[:2] + "•••"
        elif k == "pincode":
            out[k] = str(v)[:3] + "•••"
        else:
            out[k] = mask_record(v)
    return out
