"""The demo from the first page to the evidence pack (task A9), with two people and a real browser, on a computer and on a
phone. The organisation, its learners and every number are made up."""

import base64
import importlib
import json
import re

import itsdangerous
import pytest
from helpers import SECRET, member

pytestmark = pytest.mark.slow  # needs a browser

PLACE = "learners.aadhaar_number"


@pytest.fixture
def site(tmp_path, monkeypatch):
    for k, v in {
        "DPDP_DB": str(tmp_path / "t.db"),
        "DPDP_DEMO_SITE": "1",
        "DPDP_SCHEDULER": "0",
        "DPDP_SCAN_PROCESS": "1",  # as in real use
        "DPDP_OIDC_ISSUER": "https://sso.example.in/realms/dpdp",
        "DPDP_OIDC_CLIENT_ID": "dpdp-guard",
        "DPDP_OIDC_CLIENT_SECRET": "test-secret",
        "DPDP_SESSION_SECRET": SECRET,
        "DPDP_SESSION_HTTPS_ONLY": "0",
    }.items():
        monkeypatch.setenv(k, v)
    from test_demo_seed import free_port

    port = free_port()
    monkeypatch.setenv("DPDP_DEMO_PORT", str(port))
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    from dpdp_guard import demo, scenarios

    monkeypatch.setattr(scenarios, "ROWS", dict.fromkeys(scenarios.ROWS, 300))
    member(storage, "first", [])
    ids = {
        "officer": member(storage, "priya", ["compliance_manager"])["id"],
        "team": member(storage, "ravi", ["engineering_manager"])["id"],
    }
    server = demo._serve_demo_site(port)
    yield f"http://127.0.0.1:{port}", ids, storage
    server.should_exit = True


class Person:
    """One signed-in person. Every page is looked at: no fault in the browser, no error page, nothing wider than the screen."""

    def __init__(self, browser, url, uid, width):
        self.url, self.width, self.faults = url, width, []
        c = browser.new_context(viewport={"width": width, "height": 860}, accept_downloads=True)
        cookie = itsdangerous.TimestampSigner(SECRET).sign(base64.b64encode(json.dumps({"uid": uid}).encode())).decode()
        c.add_cookies([{"name": "session", "value": cookie, "url": url}])
        self.page = c.new_page()
        self.page.on("pageerror", lambda e: self.faults.append(str(e)))
        self.page.on("response", lambda r: self.faults.append(f"{r.status} {r.url}") if r.status >= 400 else None)

    def look(self, path=""):
        if path:
            self.page.goto(self.url + path)
        self.page.wait_for_load_state("networkidle")
        wide = self.page.evaluate("document.documentElement.scrollWidth")
        assert wide <= self.width, f"{self.page.url} is {wide} wide on a screen of {self.width}"
        assert not self.faults, self.faults
        return re.sub(
            r"\s+",
            " ",
            self.page.inner_text("main") if self.page.query_selector("main") else self.page.inner_text("body"),
        )

    def press(self, name, exact=True):
        self.page.get_by_role("button", name=name, exact=exact).first.click()
        return self.look()

    def until(self, pattern, seconds=90):
        """Wait for a scan: the page moves on by itself, or is opened again."""
        for _ in range(seconds):
            if re.search(pattern, self.page.url):
                return self.look()
            self.page.wait_for_timeout(1000)
        raise AssertionError(f"still at {self.page.url}")


@pytest.mark.parametrize("width", [1360, 390], ids=["computer", "phone"])
def test_the_demo_from_the_first_page_to_the_evidence_pack(site, width):
    from playwright.sync_api import sync_playwright

    url, ids, storage = site
    with sync_playwright() as p:
        b = p.chromium.launch()
        priya, ravi = Person(b, url, ids["officer"], width), Person(b, url, ids["team"], width)

        # 1, 2: the first page, and a quick check of a website that stays apart from the organisation
        first = priya.look("/")
        assert "Quick check" in first and "My organisation" in first
        priya.look("/quick?kind=website")
        priya.page.fill("#url", f"{url}/demo-site/before/")
        priya.page.locator("form[action='/quick'] button.btn-primary").click()
        priya.page.wait_for_selector("text=What was checked", timeout=120_000)
        assert "/quick/" in priya.page.url and "before people choose" in priya.look()

        # the made-up organisation
        r = priya.page.request.post(f"{url}/demo/scenario", form={"scenario": "negative"})
        assert r.ok

        # 3: home says where it stands and what comes next
        home = priya.look("/home")
        assert "Vidya Online Academy" in home and "Next:" in home
        for step in ("Set up", "Record", "Scan", "Fix", "Prove"):
            assert step in home

        # 4: one answer of the profile changes the duties, before anything is saved
        priya.look("/profile")
        count = lambda: int(priya.page.inner_text("#duties .pf-n b"))  # noqa: E731
        before = count()
        kids = priya.page.locator("input[name=people][value=children]")
        kids.set_checked(not kids.is_checked())
        priya.page.wait_for_function("n => +document.querySelector('#duties .pf-n b').innerText !== n", arg=before)
        assert 0 < count() <= 62

        # 5: the register. The older entries of the demo became activities that wait for a look: one click shows them
        assert "They count as before" in priya.look("/records/register")
        priya.page.get_by_role("link", name="Look at them").click()
        register = priya.look()
        assert "Course updates" in register or "Enrol" in register, register

        # 6: what the scan is compared with, then the scan of the demo database
        src = next(s for s in storage.list_sources() if s["kind"] == "database" and s["enabled"])
        assert "compared with" in ravi.look(f"/systems/{src['id']}")
        ravi.press("Scan now")
        ravi.until(rf"/systems/{src['id']}")

        # 7: the issues, and the one with the Aadhaar numbers
        issues = priya.look("/issues")
        assert "open issues" in issues and PLACE in issues
        row = priya.page.locator("tr", has_text=PLACE).first
        row.get_by_role("link").first.click()
        issue = priya.look()
        link = priya.page.url.replace(url, "")
        assert "full Aadhaar numbers" in issue and "What should be there" in issue and "Why" in issue

        # 8: the privacy officer gives it to a member of the team
        priya.page.select_option("#f-who", label="Ravi")
        priya.press("Assign")
        assert PLACE in ravi.look("/issues?show=mine")

        # 9: who repairs it does so, and says it. That alone closes nothing
        ravi.look(link)
        assert "For the demo only" in ravi.page.inner_text("#demo-repair")
        ravi.press("Repair it in the demo database")
        ravi.press("Mark as repaired")
        assert "Only a new scan can say that it is fixed" in ravi.look()

        # 10: a new scan finds no full number any more
        ravi.press(re.compile("^Scan .* again$"), exact=False)
        ravi.until(rf"/systems/{src['id']}")
        said = ravi.look(link)
        assert "A scan did not find it any more" in said
        assert not ravi.page.get_by_role(
            "button", name="Accept the repair"
        ).count()  # whoever repaired it may not accept it

        # 11: the privacy officer accepts
        priya.look(link)
        priya.press("Accept the repair")
        assert PLACE not in priya.look("/issues")

        # 12: the proof
        assert "duties apply to you" in priya.look("/prove")
        with priya.page.expect_download() as got:
            priya.page.locator("#packs a").first.click()
        assert got.value.suggested_filename.endswith(".zip")
        b.close()
