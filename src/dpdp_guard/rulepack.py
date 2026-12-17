"""Loads the versioned rule pack (obligations, rules, dictionaries)."""
from functools import lru_cache
from pathlib import Path
import os
import yaml

ROOT = Path(os.environ.get("DPDP_RULEPACK", Path(__file__).resolve().parents[2] / "rulepack"))


@lru_cache
def load():
    y = lambda p: yaml.safe_load((ROOT / p).read_text(encoding="utf-8"))
    rules = y("rules.yaml")["rules"]
    ob = y("obligations.yaml")
    return {
        "legal_review": ob.get("legal_review", {"status": "draft"}),
        "effective_note": ob.get("effective_note", ""),
        "version": (ROOT / "VERSION").read_text().strip(),
        "obligations": ob["obligations"],
        "rules": {r["id"]: r for r in rules},
        "pii": y("dictionaries/pii_fields.yaml"),
        "patterns": y("dictionaries/code_patterns.yaml"),
        "sdks": y("dictionaries/sdks.yaml"),
        "website": y("dictionaries/website.yaml"),
    }
