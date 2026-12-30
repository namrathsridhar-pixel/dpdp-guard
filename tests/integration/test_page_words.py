"""One thing has one name on every page (spec: remove demo data, "Other", own data types, section 7).

The texts are read from the sources themselves, so a text on a page that is rarely open is checked as well.
"""

import ast
import json
import re
from pathlib import Path

import yaml
from helpers import as_user, member

ROOT = Path(__file__).parents[2]
SRC = ROOT / "src" / "dpdp_guard"


def _texts(node):
    """Every text inside a JSON or YAML file."""
    if isinstance(node, dict):
        for v in node.values():
            yield from _texts(v)
    elif isinstance(node, list):
        for v in node:
            yield from _texts(v)
    elif isinstance(node, str):
        yield node


def _strings(path: Path):
    """Every text of a Python file that is not a docstring."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = {
        id(n.body[0].value)
        for n in ast.walk(tree)
        if isinstance(n, ast.Module | ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
        and n.body
        and isinstance(n.body[0], ast.Expr)
    }
    return [
        n.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs
    ]


def shown() -> list[tuple[str, str]]:
    """(file, text) of everything that a person can read in the product."""
    out = [
        (p.name, re.sub(r"\{#.*?#\}", "", p.read_text(encoding="utf-8"), flags=re.S))
        for p in SRC.glob("templates/*.html")
    ]
    out += [(p.name, t) for p in SRC.rglob("*.py") for t in _strings(p)]
    out += [(p.name, t) for p in SRC.glob("*.json") for t in _texts(json.loads(p.read_text(encoding="utf-8")))]
    out += [(p.name, t) for p in SRC.glob("*.yaml") for t in _texts(yaml.safe_load(p.read_text(encoding="utf-8")))]
    return out


def test_it_is_a_vendor_in_titles_questions_and_results(env):
    from dpdp_guard import policy, register

    checks = [t for c in (*policy.CHECKS.values(), *register.CHECKS.values()) for t in _texts(c)]
    asked = [t for s in policy.STEPS for t in _texts({k: v for k, v in s.items() if k != "key"}) if " " in t]
    copy = [t for f, t in shown() if f == "ui_copy.json"]
    named = [t for t in (*checks, *asked, *copy) if re.search(r"\bprocessors?\b", t, re.I)]
    assert [t for t in named if "vendor (Data Processor)" not in t and "vendors (Data Processors)" not in t] == []
    assert len([t for t in checks if "Data Processor" in t]) <= 2  # once in brackets, where the Act is named


def test_the_vendor_erases_when_you_ask(env):
    from dpdp_guard import policy

    q = next(q for s in policy.STEPS for q in s["questions"] if q["id"] == "contract_safeguards")
    assert "erases data when you ask" in q["help"]
    assert not [f for f, t in shown() if re.search(r"\bon (your|our)\s+word\b", t)]


def test_load_demo_data_says_what_is_replaced(env):
    _, _, storage = env
    member(storage, "owner", [])  # the first sign-in is the admin
    c = as_user(env, member(storage, "cm", ["compliance_manager"])["id"])
    entry = {"purpose": "Orders", "basis": "Consent (s.6)", "retention": "3 years"}
    c.post("/register", data={"category": "EMAIL", **entry})
    assert "Replace my 1 entry with demo data" in c.post("/register/demo").text
    for row in storage.register_rows():
        storage.register_delete(row["id"], "cm")
    for key in ("EMAIL", "PHONE"):
        c.post("/register", data={"category": key, **entry})
    page = c.post("/register/demo").text
    assert "Replace my 2 entries with demo data" in page and "demo values" not in page


OLD_NAME = re.compile(r"policy[\s\u00a0]+profile", re.I)


def test_the_page_is_called_dpdp_questionnaire(env):
    """The address /policy stays; the old name is on no page, in no result and in no guide."""
    assert [(f, t[:80]) for f, t in shown() if OLD_NAME.search(t)] == []
    guides = [*ROOT.glob("docs/user/*.md"), ROOT / "README.md"]
    assert [p.name for p in guides if OLD_NAME.search(p.read_text(encoding="utf-8"))] == []
    _, _, storage = env
    member(storage, "owner", [])
    c = as_user(env, member(storage, "cm", ["compliance_manager"])["id"])
    page = c.get("/policy").text
    assert "<title>DPDP questionnaire · DPDP Guard</title>" in page and "<h1>DPDP questionnaire</h1>" in page
    assert re.search(r'<a href="/policy"[^>]*>.*?DPDP questionnaire</a>', page)  # the menu
    assert "answers from the DPDP questionnaire" in c.get("/readiness").text
