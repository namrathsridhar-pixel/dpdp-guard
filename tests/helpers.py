"""Helpers shared by the integration tests: sign in as a member, create members."""

import base64
import json

import itsdangerous

SECRET = "s" * 32  # session secret used by the `env` fixture in conftest.py; test-only


def as_user(env, uid):
    """A browser signed in as this member (Starlette session cookie)."""
    TestClient, app, _ = env
    c = TestClient(app)
    data = base64.b64encode(json.dumps({"uid": uid}).encode())
    c.cookies.set("session", itsdangerous.TimestampSigner(SECRET).sign(data).decode())
    return c


def member(storage, sub, roles, email=None):
    """Sign a member in through the identity-provider path and return their user record."""
    return storage.sign_in(sub, email or f"{sub}@x.in", sub.title(), roles)[0]


def older(section, /, **form):
    """Answers as a step of the older questionnaire saved them. The page of that step is gone; the answers stay."""
    from dpdp_guard import policy, storage

    storage.policy_save(section, policy.normalise(section, form), "Priya")


def save_import(c, preview):
    """Press "Save these changes" on the page that shows what an import would change."""
    import html
    import re

    rows = html.unescape(re.search(r'name="rows" value="([^"]*)"', preview.text)[1])
    return c.post("/register/import/save", data={"rows": rows, "file": "r"}, follow_redirects=False)


def in_sections(profile: dict) -> dict:
    """Made-up answers with the facts of the organisation profile written into the sections where the checks read them.
    A test can then change one fact: while a profile is there, it wins."""
    from dpdp_guard import org_profile

    out = {k: v for k, v in org_profile.into(profile).items() if k != "profile"}
    out["children"] = {k: v for k, v in out["children"].items() if k != "untouched"}
    return out


def whole(client, scan_id: str) -> str:
    """The result of one scan: its three tabs (Issues, Data found, Checks) as one text."""
    r = client.get(f"/scan/{scan_id}")
    assert r.status_code == 200, r.status_code
    url = str(r.url)
    more = "&" if "?" in url else "?"
    return r.text + "".join(client.get(f"{url}{more}tab={tab}").text for tab in ("data", "checks"))


def every_issue(client, scan_id: str) -> str:
    """The pages of all issues of one scan as one text."""
    import re

    links = dict.fromkeys(re.findall(r'href="(/issues/\w+)"', client.get(f"/scan/{scan_id}").text))
    return "".join(client.get(x).text for x in links)
