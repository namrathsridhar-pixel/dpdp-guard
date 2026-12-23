"""Loads the versioned rule pack (obligations, rules, dictionaries)."""

import os
from functools import lru_cache
from pathlib import Path

import yaml


def _root() -> Path:
    """Rule pack location: DPDP_RULEPACK, else the source checkout, else the copy bundled in the installed package."""
    if os.environ.get("DPDP_RULEPACK"):
        return Path(os.environ["DPDP_RULEPACK"])
    checkout = Path(__file__).resolve().parents[2] / "rulepack"
    return checkout if (checkout / "rules.yaml").exists() else Path(__file__).resolve().parent / "_rulepack"


ROOT = _root()


@lru_cache
def load():
    """Load and validate the bundled rule pack (cached)."""
    y = lambda p: yaml.safe_load((ROOT / p).read_text(encoding="utf-8"))
    rules = y("rules.yaml")["rules"]
    ob = y("obligations.yaml")
    from .packcheck import PackError, validate

    ids = [r.get("id") for r in rules]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    errors = [f"Rule {d}: duplicate ID" for d in dupes] + validate(rules, ob["obligations"], ob.get("legal_review"))
    if str(y("rules.yaml").get("version", version)) != version:
        errors.append("rules.yaml version does not match the pack VERSION")
    if errors:  # reject the whole pack; the installed, previously valid version stays in use
        raise PackError("Rule pack rejected:\n- " + "\n- ".join(errors))
    return {
        "legal_review": ob.get("legal_review", {"status": "draft"}),
        "effective_note": ob.get("effective_note", ""),
        "version": (ROOT / "VERSION").read_text(encoding="utf-8").strip(),
        "obligations": ob["obligations"],
        "rules": {r["id"]: {"confidence": "Possible", **r} for r in rules},
        "pii": y("dictionaries/pii_fields.yaml"),
        "patterns": y("dictionaries/code_patterns.yaml"),
        "protection": y("dictionaries/protection.yaml"),
        "columns": y("dictionaries/columns.yaml"),
        "categories16": y("dictionaries/categories.yaml"),
        "id_words": y("dictionaries/id_words.yaml"),
        "gazetteer": y("dictionaries/gazetteer.yaml"),
        "sdks": y("dictionaries/sdks.yaml"),
        "website": y("dictionaries/website.yaml"),
        "website_v1": y("dictionaries/website_v1.yaml"),
        "applicability": y("applicability.yaml"),
        "checklists": y("evidence_checklists.yaml"),
        "cases": y("cases.yaml"),
        "sectors": dict(
            sorted(
                ((p.stem, y(f"sectors/{p.name}")) for p in (ROOT / "sectors").glob("*.yaml")),
                key=lambda s: s[1]["order"],
            )
        ),
    }
