"""Who may use which address (SPEC 4, A0). The list is in tests/routes.py. Every address is asked for real: without signing in,
and as a member of each role."""

import re

import pytest
import routes
from helpers import as_user, member

from dpdp_guard import auth

SIGN_IN = ("/login", "/logout", "/auth/", "/setup")


def _fill(path, scan="nope"):
    return re.sub(
        r"\{(\w+)(:\w+)?\}", lambda m: {"scan_id": scan, "gid": "1", "res_id": "1", "oid": "S1"}.get(m[1], "nope"), path
    )


def _ask(client, method, path, route):
    fields = [f.name for f in getattr(getattr(route, "dependant", None), "body_params", [])]
    data = dict.fromkeys(fields, "1") | ({"kind": "document"} if path.startswith("/evidence/") else {}) or None
    return client.request(method, path, data=data, follow_redirects=False).status_code


def _all(app):
    return [(m, p, r, routes.WHO.get(f"{m} {p}", "")) for m, p, r in routes.every(app)]


def test_every_address_has_a_line_in_the_list_and_no_line_is_left_over(env):
    _, app, _ = env
    there = {f"{m} {p}" for m, p, _ in routes.every(app)}
    assert there - set(routes.WHO) == set(), "say in tests/routes.py who may use these addresses"
    assert set(routes.WHO) - there == set(), "these addresses are gone, so take their lines out of tests/routes.py"
    words = {"anyone", "member", "scan", "source", "demo", "switched off"}
    for who in routes.WHO.values():
        assert who in words or set(re.split(r" [/+] ", who.removeprefix("demo: "))) <= set(auth.PERMISSIONS)


def test_nothing_opens_without_signing_in(env):
    TestClient, app, _ = env
    c = TestClient(app, raise_server_exceptions=False)
    opened = [
        f"{m} {p}"
        for m, p, r, who in _all(app)
        if who != "anyone" and not p.startswith(SIGN_IN) and _ask(c, m, _fill(p), r) not in (401, 404)
    ]
    assert opened == []


@pytest.mark.parametrize("role", list(auth.ROLES))
def test_a_role_without_the_permission_is_refused(env, role):
    _, app, storage = env
    member(storage, "first", ["admin"])
    c = as_user(env, member(storage, "u", [role])["id"])
    wrong = []
    for m, p, r, who in _all(app):
        may = None if who.startswith("demo") else routes.may(who, {role})
        if may and "/sources/{sid}" in p and role not in auth.PERMISSIONS["source.view"]:
            may = False  # a right over a system holds only for a system that was shared with this person
        if may is not None:
            status = _ask(c, m, _fill(p), r)
            if may == (status == 403):
                wrong.append(f"{m} {p}: {status}")
    assert wrong == []


@pytest.mark.parametrize("kind", ["organisation", "public"])
def test_a_scan_of_somebody_else_is_not_there(env, kind):
    """A viewer sees no scan that nobody shared, and a compliance manager no quick check of another person."""
    _, app, storage = env
    boss = member(storage, "first", ["admin"])
    storage.create_scan("s1", "", "https://example.in", "First", initiated_by=boss["id"], scan_type=kind)
    storage.update_scan("s1", status="done", report={"meta": {}, "findings": [], "obligations": []})
    c = as_user(env, member(storage, "u", ["viewer" if kind == "organisation" else "compliance_manager"])["id"])
    seen = []
    for m, p, r, who in _all(app):
        if who == "scan" or "/scan/{scan_id}" in p:
            status = _ask(c, m, _fill(p, "s1"), r)
            if status not in (403, 404, 410):
                seen.append(f"{m} {p}: {status}")
    assert seen == []
