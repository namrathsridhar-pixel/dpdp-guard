"""Connect a database in a real browser (specs/18): with the keyboard alone, on the screen of a phone. The database is a
stand-in: the answer of the connection test is made up. Real servers: tests/integration/test_line_live.py."""

import importlib
import re
import socket
import threading
import time

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

from dpdp_guard.scanners.website import _launch

pytestmark = pytest.mark.slow  # needs a browser
ODD = "<img src=x onerror=alert(1)>"
TABLES = [["public", "customers", True, True], ["public", "old_list", True, True], ["sales", ODD, False, True]]
TABLES += [["sales", "secret_pay", False, False]]
POINTS = [{"point": "server", "state": "good", "text": "Server answers"}]


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    monkeypatch.delenv("DPDP_DB_ALLOWED_HOSTS", raising=False)
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    app_mod.tested, app_mod.queued = [], []
    answer = {"ok": True, "points": POINTS, "tables": TABLES, "more": 0}
    monkeypatch.setattr(app_mod.connect, "test", lambda url, how, *a: app_mod.tested.append((url, how)) or answer)
    monkeypatch.setattr(app_mod, "_queue_ad_hoc", lambda *a: app_mod.queued.append(a))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app_mod.app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    app_mod.at = f"http://127.0.0.1:{port}"
    yield app_mod
    server.should_exit = True
    thread.join(10)


@pytest.fixture
def page():
    with sync_playwright() as p:
        browser = _launch(p)
        page = browser.new_page(viewport={"width": 390, "height": 844})
        faults = []
        page.on("pageerror", lambda e: faults.append(str(e)))
        page.on("dialog", lambda d: (faults.append("dialog"), d.dismiss()))
        yield page
        browser.close()
        assert not faults


def go_to(page, what, most=90):
    """Press Tab until the focus is on it: a thing that the keyboard cannot reach fails here."""
    for _ in range(most):
        if page.evaluate("s => document.activeElement?.matches(s) || false", what):
            return
        page.keyboard.press("Tab")
    raise AssertionError(f"the keyboard does not reach {what}")


def fill(page, names, host):
    for name, value in zip(names, (host, "shop", "reader", "Made-up_pw_77"), strict=True):
        go_to(page, f'[name="{name}"]')
        page.keyboard.press("Control+a")
        page.keyboard.type(value)


def leave_out(page, box):
    expect(box.locator(".cx-tables li")).to_have_count(4)
    go_to(page, ".cx-tables li:nth-child(2) input")
    page.keyboard.press("Space")
    expect(box.locator(".cx-tables li").nth(1)).to_contain_text("Left out by you")
    expect(box.locator(".cx-tables li").nth(3)).to_contain_text("this account cannot read it")


def fits(page):
    assert page.evaluate("document.documentElement.scrollWidth") <= 390


def test_a_scan_from_the_first_page_with_the_keyboard_alone(site, page):
    page.goto(site.at + "/systems/new")
    page.locator("input[name=mode][value=database]").focus()
    page.keyboard.press("Space")
    box = page.locator("#dbbox")
    go_to(page, "[name=db_service]")
    page.keyboard.press("ArrowRight")  # MySQL
    expect(page.locator("#db_port")).to_have_value("3306")
    fill(page, ("db_host", "db_name", "db_user", "db_password"), "db.example.in")
    go_to(page, "#db-test")
    page.keyboard.press("Enter")
    allow = box.locator("[data-allow-go]")
    expect(allow).to_have_text("Allow db.example.in")
    assert not site.tested  # not contacted before a person allowed it
    expect(allow).to_be_focused()
    page.keyboard.press("Enter")
    page.wait_for_selector("#dbbox .cx-tables li")
    assert len(site.tested) == 1
    leave_out(page, box)
    expect(page.locator("#go")).to_have_text("Connect and scan 3 tables")
    fits(page)
    go_to(page, "#go")
    page.keyboard.press("Enter")
    page.wait_for_url(re.compile(r"/systems/\w{6,}"))
    kept = site.storage.list_sources()[0]["settings"]
    assert kept["tables_out"] == ["public.old_list"] and "tables_known" not in kept  # new tables are read too


def test_nothing_ticked_starts_nothing(site, page):
    page.goto(site.at + "/systems/new")
    page.locator("input[name=mode][value=database]").check(force=True)
    for name, value in (("db_host", "localhost"), ("db_name", "shop"), ("db_user", "reader")):
        page.fill(f"#{name}", value)
    page.click("#db-test")
    page.click("#dbbox [data-none]")
    expect(page.locator("#go")).to_have_text("Connect and scan 0 tables")
    page.click("#go")
    page.wait_for_timeout(300)
    assert not site.queued and page.url == site.at + "/systems/new"
    page.fill("#dbbox [data-find]", "old")
    page.click("#dbbox [data-all]")
    expect(page.locator("#go")).to_have_text("Connect and scan 1 table")
    page.fill("#db_name", "other")  # another database: the old choice does not fit any more
    expect(page.locator("#go")).to_have_text("Connect and scan")
    assert page.locator("#dbbox [name=tables_out]").input_value() == ""


def test_a_saved_source_keeps_the_choice_and_shows_it_again(site, page):
    page.goto(site.at + "/systems/new")
    page.locator("input[name=mode][value=database]").check(force=True)
    page.fill("#source_name", "Shop")
    fill(page, ("db_host", "db_name", "db_user", "db_password"), "localhost")
    page.click("#db-test")
    leave_out(page, page.locator("#dbbox"))
    go_to(page, "#dbbox [name=tables_new]")
    page.keyboard.press("Space")
    fits(page)
    page.click("#go")
    page.wait_for_url(re.compile(r"/systems/\w{6,}"))
    src = site.storage.get_source(page.url.split("?")[0].rsplit("/", 1)[1])
    assert src["settings"]["tables_out"] == ["public.old_list"] and len(src["settings"]["tables_known"]) == 4
    expect(page.locator("#what-is-read")).to_contain_text("Left out by you: public.old_list")
    # Settings: the saved access is used, and the choice comes back
    page.locator("summary", has_text="Settings").last.click()
    form = page.locator("form[action$='/edit']")
    form.locator("[data-test]").click()
    expect(form.locator(".cx-tables li").nth(1)).to_contain_text("Left out by you")
    expect(form.locator("[name=tables_new]")).not_to_be_checked()
    form.locator("button", has_text=re.compile("^Save$")).click()
    page.wait_for_load_state()
    again = site.storage.get_source(src["id"])
    assert again["settings"] == src["settings"]
    fits(page)


# ---------------------------------------------------------------- one pasted line
ODD_WORD = "p@s:s/w?o#r%d+&=é"
CHOSEN = "document.querySelector('[name=db_service]:checked').value"


def paste(page, where, text):
    """As a person does it: the text is in the clipboard, and the field has the focus."""
    page.locator(where).focus()
    page.evaluate("t => document.execCommand('insertText', false, t)", text)


def test_a_line_in_the_field_server_moves_and_stays_hidden(site, page):
    page.goto(site.at + "/systems/new#database")
    page.locator("[name=mode][value=database]").check(force=True)
    expect(page.locator("#db_urlbox")).to_be_hidden()
    paste(page, "[name=db_host]", f"mysql://reader:{ODD_WORD}@127.0.0.1/shop")
    expect(page.locator("#db_url")).to_be_visible()
    expect(page.locator("#db_url")).to_be_focused()
    assert page.input_value("[name=db_host]") == "" and page.get_attribute("#db_url", "type") == "password"
    said = page.inner_text("[data-note]")
    assert "We moved your line to “Paste one line”, because it can hold a password." in said
    assert "This line is for MySQL, so we chose MySQL for you, not PostgreSQL." in said
    assert (
        page.evaluate(CHOSEN) == "mysql" and ODD_WORD not in page.content() and "s:s/w" not in page.inner_text("body")
    )
    fits(page)
    page.click("#db-test")
    expect(page.locator("[data-said]")).to_contain_text("Server answers")
    (url, _how) = site.tested[0]
    from sqlalchemy.engine import make_url

    assert (make_url(url).password, make_url(url).port) == (ODD_WORD, 3306)


@pytest.mark.parametrize(
    ("line", "tile"),
    [
        ("postgres://r:x@127.0.0.1/a", "postgresql"),
        ("mariadb://r:x@127.0.0.1/a", "mariadb"),
        ("sqlserver://r:x@127.0.0.1/a", "mssql"),
        ("oracle://r:x@127.0.0.1/a", "oracle"),
        ("mongodb://r:x@127.0.0.1/a", "mongodb"),
        ("mongodb+srv://r:x@c0.ab12.mongodb.net/a", "mongodb-atlas"),
    ],
)
def test_the_right_tile_is_chosen_for_each_engine(site, page, line, tile):
    page.goto(site.at + "/systems/new")
    page.locator("[name=mode][value=database]").check(force=True)
    other = "mysql" if tile not in ("mysql", "mariadb") else "neon"
    page.locator(f"[name=db_service][value={other}]").check(force=True)
    page.locator("[name=db_input][value=url]").check(force=True)
    paste(page, "#db_url", line)
    assert page.evaluate(CHOSEN) == tile and "so we chose" in page.inner_text("[data-note]")
    expect(page.locator("[data-engine]")).to_be_hidden()
    page.locator(f"[name=db_service][value={other}]").click(force=True)  # the line still says something else
    assert page.evaluate(CHOSEN) == tile


def test_what_stands_in_the_other_way_is_not_sent(site, page):
    page.goto(site.at + "/systems/new")
    page.locator("[name=mode][value=database]").check(force=True)
    page.fill("[name=db_password]", "Made-up_pw_77")
    page.locator("[name=db_input][value=url]").check(force=True)
    sent = "[...new FormData(document.getElementById('scanform')).keys()]"
    assert "db_url" in page.evaluate(sent) and "db_password" not in page.evaluate(sent)
    page.locator("[name=db_input][value=fields]").check(force=True)
    assert "db_url" not in page.evaluate(sent) and "db_password" in page.evaluate(sent)
    expect(page.locator("[name=db_host]")).to_be_visible()


def test_the_settings_of_a_saved_system_take_only_the_name_of_a_server(site, page):
    sid = site.storage.save_source(None, "database", "Shop", "postgresql://127.0.0.1:5432/shop",
                                   {"db_kind": "postgresql", "host": "127.0.0.1", "port": "5432", "database": "shop", "user": "r"}, "Asha")  # fmt: skip
    page.goto(f"{site.at}/systems/{sid}")
    page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
    page.fill("[name=host]", "")
    paste(page, "[name=host]", f"postgresql://r:{ODD_WORD}@127.0.0.1/shop")
    assert page.input_value("[name=host]") == "" and "Enter only the name of the server here" in page.inner_text(
        "[data-note]"
    )


def test_the_demo_database_fills_the_fields_whatever_was_chosen_before(site, page, monkeypatch):
    if not site._demo_databases_on():
        monkeypatch.setattr(site, "_demo_databases_on", lambda: True)
    fields = {"db_kind": "postgresql", "host": "127.0.0.1", "port": "5433", "database": "demo", "user": "r"}
    ready = {"state": "ready", "name": "Demo", "where": "here", "tables": 3, "rows": 9, "records": False, "note": "", "remove": "Remove demo data", "source_id": "x1", "fields": fields}  # fmt: skip
    page.route("**/demo/database", lambda r: r.fulfill(json=ready))
    page.goto(site.at + "/systems/new")
    page.locator("[name=mode][value=database]").check(force=True)
    page.locator("[name=db_service][value=mysql]").check(force=True)
    page.locator("[name=db_input][value=url]").check(force=True)
    page.click("[data-demo=positive]")
    expect(page.locator("[name=db_host]")).to_have_value("127.0.0.1")
    assert page.locator("[name=db_host]").is_visible() and page.locator("[data-way]").is_hidden()
    assert page.input_value("[name=db_kind]") == "postgresql" and page.input_value("[name=db_name]") == "demo"
    page.click("#demo-own")
    assert page.locator("[data-way]").is_visible() and page.input_value("[name=db_host]") == ""
