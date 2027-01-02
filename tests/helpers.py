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


def older_demo(part: str, actor: str = "asha", org: str = "default", replace: bool = False):
    """Load what the demo loaded until 2 January 2027: one entry for each type of data, and answers in thirteen steps.
    An app that was updated can still hold it. Today's demo is demo.load_demo_data."""
    from dpdp_guard import demo, demo_data, storage

    with storage.together() as conn:
        if part == "register":
            have = {}
            for r in storage.as_it_stands(conn, "data_register", org):
                have.setdefault(r["category"], r)
            for rec in demo.demo_register_rows():
                now = have.get(rec["category"])
                if now and (not replace or demo_data._fields(now) == demo_data._fields(rec)):
                    continue
                loads = storage.demo_loads(conn, org)
                before = demo_data._first(conn, loads, "register", now["id"], demo_data._entry(now)) if now else None
                rid = storage.register_put(conn, rec, actor, org, now and now["id"])
                storage.demo_load_add(conn, "register", rid, demo_data._fields(rec), before, actor, org)
        else:
            said = {r["section"] for r in storage.as_it_stands(conn, "policy_profile", org)}
            for section, value in demo.POLICY.items():
                if section not in said or replace:
                    demo_data.put_answer(conn, section, value, actor, org)
        storage.audit_put(conn, actor, f"{part}.demo_data", org, "loaded")


def older_scenario(kind: str, actor: str = "asha", org: str = "default", way: str = "scenario") -> dict:
    """Load a scenario ("positive" or "negative") as the app did until 2 January 2027: one entry for each type of data, and
    the long questionnaire. An app that was updated can still hold it. Today's ways are scenarios.load and demo_db.prepare
    (way="database")."""
    from dpdp_guard import demo_data, demo_db, scenarios, storage

    path = scenarios.ensure_database(kind)
    name = scenarios.SCENARIOS[kind]["source"] if way == "scenario" else demo_db.NAMES[kind]
    settings = {"db_kind": "sqlite", "database": path.name, "host": "", "port": "", "user": "", "consent_links": [scenarios.CONSENT_LINK]}  # fmt: skip
    settings |= {"demo_db": kind} if way == "database" else {}
    with storage.together() as conn:
        demo_data.fill(conn, scenarios.register_rows(kind), scenarios.POLICY[kind], actor, org)
        have = storage.as_it_stands(conn, "sources", org)
        old = next((s for s in have if s["target"] == f"sqlite:///{path.name}"), None)
        sid = demo_data.put_source(conn, name, f"sqlite:///{path.name}", settings, actor, None, org, old)
        storage.audit_put(conn, actor, f"demo.{way}", kind, "loaded")
    return {"source_id": sid}
