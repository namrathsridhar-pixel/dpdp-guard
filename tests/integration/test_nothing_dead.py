"""No page that nobody can open and no link that leads nowhere (task A8)."""

import importlib
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parents[2] / "src/dpdp_guard"
GONE = {
    "/view/guided": "/home",
    "/view/classic": "/home",
    "/scan-new": "/systems",
    "/journey": "/systems",
    "/journey?type=PAN": "/systems",
    "/whats-new": "/issues",
    "/fix": "/issues?show=fix",
    "/ask": "/issues?show=review",
}


def test_every_template_is_used():
    texts = {p: p.read_text(encoding="utf-8") for p in [*SRC.rglob("*.py"), *SRC.glob("templates/*.html")]}
    for t in SRC.glob("templates/*.html"):
        assert any(t.name in text for p, text in texts.items() if p != t), f"nobody uses {t.name}"


def test_every_template_that_is_named_exists():
    for p in [*SRC.rglob("*.py"), *SRC.glob("templates/*.html")]:
        text = p.read_text(encoding="utf-8")
        for name in re.findall(
            r"""(?:page\(\w+, |get_template\(|include |from |extends )["'](_?[a-z_]+\.html)["']""", text
        ):
            assert (SRC / "templates" / name).is_file(), f"{p.name} names {name}"


def test_no_link_goes_to_an_address_that_does_not_exist():
    from dpdp_guard import app

    paths = {re.sub(r"\{[^}]+\}", "x", r.path) for _, _, r in _routes(app.app)}
    known = [re.compile(re.sub(r"\bx\b", "[^/]+", re.escape(p).replace("\\{", "{")) + "$") for p in paths]
    for t in SRC.glob("templates/*.html"):
        for link in re.findall(r'(?:href|action)="(/[a-z][^"{?#]*)"', t.read_text(encoding="utf-8")):
            if link not in ("/login/sso", "/login/local", "/login/code", "/logout"):  # these exist only with a sign-in
                assert any(k.match(link) for k in known), f"{t.name}: {link}"


def _routes(app):
    from routes import every

    return every(app)


@pytest.mark.parametrize("old, new", GONE.items())
def test_an_old_address_leads_to_the_new_page(old, new, monkeypatch, tmp_path):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    from dpdp_guard import app, storage

    importlib.reload(storage)
    importlib.reload(app)
    r = TestClient(app.app).get(old, follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (303, new)


def test_nothing_of_the_old_view_is_left():
    for p in [*SRC.rglob("*.py"), *SRC.glob("templates/*.html")]:
        assert not re.search(r"DPDP_VIEW|dpdp_view|guided\(\)", p.read_text(encoding="utf-8")), p.name
