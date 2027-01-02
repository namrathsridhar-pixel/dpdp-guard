"""The left menu holds Home, the five steps and the daily work. Products, What we check, How we test, Glossary and
People are hidden but kept: they answer 404 until DPDP_SHOW_PRODUCTS, DPDP_SHOW_LEARN or DPDP_SHOW_USERS switches them back on."""

import importlib
import re

import pytest
from fastapi.testclient import TestClient

HIDDEN = {
    "products": [("get", "/products"), ("post", "/products")],
    "learn": [("get", "/what-we-check"), ("get", "/how-we-test"), ("get", "/glossary")],
    "users": [
        ("get", "/admin/users"),
        ("post", "/admin/users/invite"),
        ("post", "/admin/users/u1/roles"),
        ("post", "/admin/invitations/i1/revoke"),
    ],
}


@pytest.fixture
def owner(tmp_path, monkeypatch):
    monkeypatch.delenv("DPDP_SINGLE_USER", raising=False)
    for k in ("PRODUCTS", "LEARN", "USERS"):
        monkeypatch.delenv(f"DPDP_SHOW_{k}", raising=False)
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    yield TestClient(app_mod.app), app_mod
    monkeypatch.undo()
    importlib.reload(storage)
    importlib.reload(app_mod)


def menu(html: str) -> list[str]:
    nav = re.search(r'<nav class="side-nav"[^>]*>(.*?)</nav>', html, re.S).group(1)
    return [re.sub(r"<[^>]+>", "", a).strip() for a in re.findall(r"<a [^>]*>(.*?)</a>", nav, re.S)]


def test_the_menu_of_one_person_on_their_own_computer(owner):
    c, _ = owner
    html = c.get("/home").text
    five = ["1Set up", "2Record", "3Scan", "4Fix", "5Prove"]
    assert menu(html) == ["Home", *five, "Requests and breaches", "Allowed servers", "Audit log", "Quick check"]
    for gone in ("/products", "/what-we-check", "/how-we-test", "/glossary", "/admin/users"):
        assert f'href="{gone}"' not in html, gone


@pytest.mark.parametrize("key", list(HIDDEN))
def test_hidden_pages_answer_404_until_switched_on(owner, key, monkeypatch):
    c, app_mod = owner
    for method, path in HIDDEN[key]:
        assert getattr(c, method)(path).status_code == 404, path
    monkeypatch.setitem(app_mod.SHOW, key, True)
    method, path = HIDDEN[key][0]
    assert getattr(c, method)(path).status_code == 200, path
    # only People belongs in the menu of the five steps; the others open by their address
    assert (f'href="{path}"' in c.get("/home").text) == (key == "users")


def test_source_page_keeps_the_product_link_when_products_are_hidden(owner):
    c, app_mod = owner
    import dpdp_guard.storage as storage

    sid = storage.save_source(None, "website", "Shop", "https://shop.example.in/", {}, "Owner")
    storage.source_meta(sid, "Owner", product_id="p1")
    html = c.get(f"/systems/{sid}").text
    assert 'name="product_id" value="p1"' in html and 'href="/products"' not in html
