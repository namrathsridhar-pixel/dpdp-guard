"""Masking — the only path for evidence values into reports (FR-5.3)."""

import re

ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
DIGIT_RUN = re.compile(r"\+?\d(?:[\s.\-]?\d){7,}")


def mask_value(v: str) -> str:
    """Mask an identifier, keeping only its last four characters."""
    s = re.sub(r"[\s-]", "", v)
    if len(s) <= 4:
        return "X" * len(s)
    return "X" * (len(s) - 4) + s[-4:]


def mask_text(text: str) -> str:
    """Mask every identifier found in a piece of text."""
    from .validators import find_identifiers

    for cat, v in list(find_identifiers(text, include_mask_only=True)):
        text = text.replace(v, v[0] + "***@***" if cat == "EMAIL" else mask_value(v))
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", lambda m: m.group(0)[0] + "***@***", text)
    # Safety net: any remaining run of 8+ digits (spaces, dashes, dots or + allowed) keeps only its last 4 digits,
    # even if no validator recognised it. Evidence needs the location, not the value.
    text = DIGIT_RUN.sub(
        lambda m: m.group(0) if ISO_DATE.fullmatch(m.group(0)) else mask_value(re.sub(r"[^\d]", "", m.group(0))), text
    )
    return text[:200]
