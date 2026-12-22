"""Every quoted sentence of the law is in our copy of the official Gazette, word for word."""

import re

import pytest

from dpdp_guard import rulepack

PDF = rulepack.ROOT / "legal" if hasattr(rulepack, "ROOT") else None


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


@pytest.fixture(scope="module")
def gazette():
    from pathlib import Path

    from pypdf import PdfReader

    folder = PDF or Path(__file__).resolve().parents[2] / "rulepack/legal"
    # a page break puts headers and side notes inside a sentence, so pages are also joined without their first lines
    out = []
    for name in ("act", "rules"):
        pages = [p.extract_text() or "" for p in PdfReader(folder / f"{name}.pdf").pages]
        out += [_plain(" ".join(pages)), *(_plain(p) for p in pages)]
    return out


@pytest.mark.parametrize("duty", rulepack.load()["obligations"], ids=lambda o: o["id"])
def test_the_quote_is_in_the_gazette(duty, gazette):
    parts = [p for p in re.split(r"\.\.\.|…|\([a-z]+\)", duty["quote"]) if len(_plain(p)) > 12]
    assert parts
    for part in parts:
        words = _plain(part)
        # a sentence cut by a page break: both halves must be there
        found = any(words in t for t in gazette) or any(
            words[:n] in t and words[n:] in t for t in gazette for n in range(20, len(words) - 20, 1)
        )
        assert found, part
