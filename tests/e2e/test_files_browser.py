"""Files in a real browser: choose a folder on the list or upload files, watch the scan, and read the result on the
Overview, one place and the second look, also on the screen of a phone."""

import re
import socket
import threading
import time

import pytest
import uvicorn
from files_helpers import Made, put, text, xlsx
from playwright.sync_api import expect, sync_playwright

from dpdp_guard.report import UI_COPY
from dpdp_guard.scanners.website import _launch

pytestmark = pytest.mark.slow  # needs a browser: runs in the full suite, not in the fast one
WORDS = UI_COPY["files"]
WAIT = 60_000


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """A folder of made-up files on the owner's list."""
    made, root = Made(31), tmp_path / "exports"
    put(root, "customers.csv", text(made.people(60)))
    old = [["Employee", "Aadhaar No."], *([made.name(), made.aadhaar()] for _ in range(30))]

    def hide(wb):
        wb["Old staff"].sheet_state = "hidden"

    put(root, "staff.xlsx", xlsx({"Staff": [["Name"], *([made.name()] for _ in range(30))], "Old staff": old}, hide))
    put(
        root, "locked.xlsx", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 1600 + "EncryptedPackage".encode("utf-16-le")
    )
    put(root, "letter.pdf", b"%PDF-1.7 made up")
    monkeypatch.setenv("DPDP_FILE_FOLDERS", str(root))
    return root


@pytest.fixture
def site(folder, local_app):
    """The address of the app, served as a person uses it."""
    app, _ = local_app
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(10)


@pytest.fixture
def local_app(tmp_path, monkeypatch):
    import importlib

    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    return app_mod.app, storage


@pytest.fixture
def page():
    """A page that fails the test when a script of ours has an error."""
    with sync_playwright() as p:
        browser = _launch(p)
        page, broken = browser.new_page(viewport={"width": 1280, "height": 900}), []
        page.on("pageerror", lambda e: broken.append(str(e)))
        page.set_default_timeout(15_000)
        yield page
        browser.close()
        assert not broken, broken


def result_of(page):
    page.wait_for_url(re.compile(r"/scan/\w+"), timeout=WAIT)
    expect(page.locator("#pl-overview")).to_be_visible(timeout=WAIT)


def fits(page):
    """Nothing stands outside the screen."""
    return page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")


def test_a_folder_from_the_form_to_the_second_look(site, page, folder):
    page.goto(site)
    page.locator("label:has(input[name=mode][value=files])").click()
    page.locator("label:has(input[name=files_from][value=folder])").click()
    assert str(folder) not in page.content()  # the page names the folder and never its path
    page.locator("#folder").select_option(label="exports")
    page.locator("details:has(#ours) > summary").click()
    page.locator("#ours").check()
    page.locator(".ns-run button[type=submit]").click()
    result_of(page)
    assert "customers.csv" in page.locator("#fl-read").inner_text()
    closed = page.locator("#fl-closed").inner_text()
    assert (
        "locked.xlsx" in closed and "password" in closed and "PDF documents" in page.locator("#fl-kinds").inner_text()
    )
    assert fits(page)
    page.set_viewport_size({"width": 390, "height": 844})
    assert fits(page)
    for name in ("read", "closed", "kinds"):  # a list of files says nothing without its heading
        expect(page.locator(f"#fl-{name} th").first).to_contain_text(WORDS[name])
        expect(page.locator(f"#fl-{name} th").first).to_be_visible()
    page.set_viewport_size({"width": 1280, "height": 900})
    page.locator("#pl-first a", has_text="customers.csv").first.click()
    expect(page.locator("h1")).to_contain_text("full Aadhaar numbers, not masked or encrypted")
    name = page.locator(".pl-view header").inner_text()
    assert "customers.csv" in name and "60 rows" in name
    path = folder / "customers.csv"
    path.write_text(re.sub(r"\b\d{8}(\d{4})\b", r"XXXXXXXX\1", path.read_text("utf-8")), "utf-8")
    page.get_by_role("button", name=WORDS["check_button"]).click()
    expect(page.locator("#pl-again")).to_contain_text("was not found any more")
    expect(page.locator("#pl-again")).to_contain_text(WORDS["again_whole"])
    page.set_viewport_size({"width": 390, "height": 844})
    assert fits(page)


def test_uploaded_files_from_the_form_to_the_result(site, page, folder):
    page.goto(site)
    page.locator("label:has(input[name=mode][value=files])").click()
    send = page.locator(".ns-run button[type=submit]")
    send.click()
    expect(page.locator("#files_err")).to_contain_text("Choose at least one file")  # said here, before anything is sent
    page.locator("#files").set_input_files([str(folder / n) for n in ("staff.xlsx", "locked.xlsx", "letter.pdf")])
    expect(page.locator("#files_err")).to_be_empty()
    send.click()
    result_of(page)
    read = page.locator("#fl-read").inner_text()
    assert "staff.xlsx" in read and "2 sheets" in read and WORDS["hidden"] in read
    assert "locked.xlsx" in page.locator("#fl-closed").inner_text()
    page.locator("#pl-first a", has_text="Old staff").first.click()
    expect(page.locator("article")).to_contain_text(WORDS["upload_again"])
    assert page.get_by_role("button", name=WORDS["check_button"]).count() == 0
    page.goto(site + "/sources")
    assert "staff.xlsx" not in page.content()  # an upload is checked once and never saved as a source


def test_an_upload_that_is_too_large_is_stopped_in_the_browser(site, page, tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_MAX_UPLOAD_MB", "1")
    big = tmp_path / "big.csv"
    big.write_bytes(b"name,city\n" * 110_000)
    page.goto(site)
    page.locator("label:has(input[name=mode][value=files])").click()
    page.locator("#files").set_input_files(str(big))
    page.locator(".ns-run button[type=submit]").click()
    expect(page.locator("#files_err")).to_contain_text("up to 1 MB together")
    assert page.url.rstrip("/") == site
