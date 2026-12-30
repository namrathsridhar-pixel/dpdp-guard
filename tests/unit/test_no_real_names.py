"""Public documents name no website and no repository that we only tested, and no folder of a person's computer.
The list holds hashes: written out, the names would stand here again. A name that the scanner needs (a tracker, a
library in made-up code) is no fault and is not in the list."""

import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEXTS = [
    *(p for p in sorted((ROOT / "docs").rglob("*")) if p.suffix in {".md", ".txt", ".html", ".csv", ".yaml", ".yml"}),
    *sorted((ROOT / "specs").glob("*.md")),
    *(ROOT / n for n in ("README.md", "HANDOFF.md", "CHANGELOG.md")),
]
NAMES = {
    "01e9559c4a8f5edaf2ca",
    "2984c5a7dec7945f4455",
    "2a4ac7804f53dd7471ae",
    "4a3892e5bc960fe49946",
    "504fda550dee86c6bc28",
    "9052c96079062a0a19ec",
    "e2ac0e25d4bcf8b20597",
    "e5f2f4ada0333086bcc6",
    "f3ccdf5616ec57106a66",
    "fa1a197bd9f96af5adb2",
}


def found(text: str) -> set[str]:
    out = set()
    for word in re.findall(r"[a-z0-9]+(?:[.-][a-z0-9]+)*", text.lower()):
        parts = re.split(r"[.-]", word)
        tries = {word, *parts, *(word[len(".".join(parts[:i])) + 1 :] for i in range(1, len(parts)))}
        out |= {t for t in tries if hashlib.sha256(t.encode()).hexdigest()[:20] in NAMES}
    return out


def test_no_name_of_a_tested_website_or_repository_in_public_texts():
    assert len(TEXTS) > 20
    bad = {
        f"{p.relative_to(ROOT)}:{n}"
        for p in TEXTS
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
        if found(line)
    }
    assert not bad  # the places only: a message with the name would publish it


def test_the_search_sees_a_name_inside_an_address_and_leaves_other_words(monkeypatch):
    name = "shop-" + "of-nobody.example"
    monkeypatch.setitem(globals(), "NAMES", {hashlib.sha256(name.encode()).hexdigest()[:20]})
    assert found(f"See https://www.{name}/privacy.") == {name} and found(f"({name.upper()})") == {name}
    assert not found("A shop of nobody, and an example.")
