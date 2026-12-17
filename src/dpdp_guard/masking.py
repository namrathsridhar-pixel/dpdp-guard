"""Masking — the only path for evidence values into reports (FR-5.3)."""
import re


def mask_value(v: str) -> str:
    s = re.sub(r"[\s-]", "", v)
    if len(s) <= 4:
        return "X" * len(s)
    return "X" * (len(s) - 4) + s[-4:]


def mask_text(text: str) -> str:
    from .validators import find_identifiers
    for _, v in list(find_identifiers(text)):
        text = text.replace(v, mask_value(v))
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", lambda m: m.group(0)[0] + "***@***", text)
    return text[:200]
