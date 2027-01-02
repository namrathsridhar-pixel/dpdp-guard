"""The sign-in of the company (SPEC 3, section 4; SPEC 4, C5), against made-up services with real signatures. No real Microsoft
or Google is asked: that is for the owner to try."""

import importlib
import json
import re
import time
from urllib.parse import parse_qs, urlsplit

import pytest
from authlib.jose import JsonWebKey, jwt
from fastapi.testclient import TestClient

try:  # the one that Authlib uses
    import httpx2 as httpx
except ImportError:
    import httpx

TENANT = "11111111-2222-3333-4444-555555555555"
OTHER = "99999999-2222-3333-4444-555555555555"
MICROSOFT = f"https://login.microsoftonline.com/{TENANT}/v2.0"
GOOGLE = "https://accounts.google.com"
KEYCLOAK = "https://sso.example.in/realms/dpdp"
ME = "dpdp-guard"
KEY = JsonWebKey.generate_key("RSA", 2048, {"kid": "k1"}, is_private=True)
STRANGE = JsonWebKey.generate_key("RSA", 2048, {"kid": "k1"}, is_private=True)


class Company:
    """A made-up sign-in service. `says` is put over its next signed answer."""

    def __init__(self, issuer):
        self.issuer, self.says, self.key, self.access, self.used = issuer, {}, KEY, None, set()
        self.nonce, self.asked = "", {}

    def answer(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/.well-known/openid-configuration"):
            at = self.issuer
            return httpx.Response(200, json={"issuer": at, "authorization_endpoint": at + "/authorize", "token_endpoint": at + "/token", "jwks_uri": at + "/keys", "id_token_signing_alg_values_supported": ["RS256"]})  # fmt: skip
        if path.endswith("/keys"):
            return httpx.Response(200, json={"keys": [KEY.as_dict()]})
        form = parse_qs(request.content.decode())
        assert form["code_verifier"]  # the answer is bound to the browser that asked (PKCE)
        if form["code"][0] in self.used:
            return httpx.Response(400, json={"error": "invalid_grant"})
        self.used.add(form["code"][0])
        now = int(time.time())
        claims = {
            "iss": self.issuer,
            "aud": ME,
            "sub": "s1",
            "iat": now,
            "exp": now + 300,
            "nonce": self.nonce,
        } | self.says
        sign = lambda c: jwt.encode({"alg": "RS256", "kid": "k1"}, c, self.key).decode()  # noqa: E731
        access = sign({"iss": self.issuer, "sub": "s1", "azp": ME, "iat": now, "exp": now + 300} | self.access) if self.access else "x"  # fmt: skip
        return httpx.Response(
            200,
            json={
                "access_token": access,
                "token_type": "Bearer",
                "id_token": sign({k: v for k, v in claims.items() if v is not None}),
            },
        )


@pytest.fixture
def start(tmp_path, monkeypatch):
    """start(issuer): the app with this service, and nobody in it."""

    def go(issuer, **env):
        for k, v in {"OIDC_ISSUER": issuer, "OIDC_CLIENT_ID": ME, "OIDC_CLIENT_SECRET": "made-up", "SESSION_SECRET": "s" * 32, "SESSION_HTTPS_ONLY": "0", "DB": str(tmp_path / "t.db"), "SCHEDULER": "0", **env}.items():  # fmt: skip
            monkeypatch.setenv("DPDP_" + k, v)
        import dpdp_guard.app as app_mod
        import dpdp_guard.signin as signin
        import dpdp_guard.storage as storage

        importlib.reload(storage)
        importlib.reload(signin)
        company = Company(issuer)
        signin.TRANSPORT = httpx.MockTransport(company.answer)
        importlib.reload(app_mod)
        company.app, company.storage, company.signin = app_mod.app, storage, signin
        return company

    yield go
    import dpdp_guard.signin as signin

    signin.TRANSPORT = None


def ask(company, c=None, page="/home"):
    """Open a page, press the button, and come back from the company with a code."""
    c = c or TestClient(company.app)
    c.get(page, headers={"accept": "text/html"}, follow_redirects=False)
    r = c.get("/login/sso", follow_redirects=False)
    q = {k: v[0] for k, v in parse_qs(urlsplit(r.headers["location"]).query).items()}
    company.nonce, company.asked = q["nonce"], q
    return c, f"/auth/callback?code=c{time.time_ns()}&state={q['state']}"


def sign_in(company, **says):
    company.says = says
    c, back = ask(company)
    return c, c.get(back, follow_redirects=False)


MS = {"tid": TENANT, "oid": "ABC-1", "name": "Asha", "preferred_username": "Asha@example.in"}
GO = {"hd": "example.in", "email": "asha@example.in", "email_verified": True, "name": "Asha"}


def first(company, **says):
    """The first Admin, so that the next person is an ordinary one."""
    return company.storage.sign_in("first", "first@example.in", "First", [])[0]


# ---------------------------------------------------------------- what the server refuses to start with
@pytest.mark.parametrize("issuer, env, why", [
    ("https://login.microsoftonline.com/common/v2.0", {}, "everybody could sign in"),
    ("https://login.microsoftonline.com/organizations/v2.0", {}, "everybody could sign in"),
    ("https://login.microsoftonline.com/example.onmicrosoft.com/v2.0", {}, "ID of your organisation"),
    (f"https://sts.windows.net/{TENANT}/", {}, "ID of your organisation"),
    (GOOGLE, {}, "DPDP_OIDC_DOMAIN"),
    (GOOGLE, {"OIDC_DOMAIN": " , "}, "DPDP_OIDC_DOMAIN"),
])  # fmt: skip
def test_a_sign_in_that_is_open_too_wide_does_not_start(start, issuer, env, why):
    with pytest.raises(RuntimeError, match=why):
        start(issuer, **env)


# ---------------------------------------------------------------- Microsoft
def test_microsoft_lets_the_invited_person_in_and_knows_them_by_their_id(start):
    m = start(MICROSOFT)
    admin = first(m)
    m.storage.invite("asha@example.in", ["compliance_manager"], admin)
    c, r = sign_in(m, **MS)
    assert r.status_code == 303 and r.headers["location"] == "/home"
    (asha,) = [u for u in m.storage.list_users() if u["name"] == "Asha"]
    assert asha["roles"] == ["compliance_manager"] and asha["sub"] == f"microsoft:{TENANT}:abc-1"
    assert c.get("/home").status_code == 200
    # another name, another address and another "sub": still the same person
    _, r = sign_in(m, **{**MS, "name": "Asha New", "preferred_username": "new@example.in", "sub": "s2"})
    assert r.status_code == 303 and len(m.storage.list_users()) == 2
    # somebody else who now has the old address is somebody else
    _, r = sign_in(m, **{**MS, "oid": "XYZ-2"})
    assert r.status_code == 403 and "Ask an Admin to invite you" in r.text


@pytest.mark.parametrize("says", [
    {"tid": OTHER},
    {"tid": None},
    {"oid": None},
    {"iss": f"https://login.microsoftonline.com/{OTHER}/v2.0", "tid": OTHER},
    {"aud": "another-app"},
    {"aud": ["another-app"], "azp": ME},
    {"exp": 1},
    {"nonce": "another"},
])  # fmt: skip
def test_microsoft_answers_that_are_refused(start, says):
    m = start(MICROSOFT)
    m.storage.invite("asha@example.in", ["admin"], first(m))
    c, r = sign_in(m, **{**MS, **says})
    assert r.status_code == 403 and len(m.storage.list_users()) == 1
    assert c.get("/home").status_code == 401


def test_an_address_that_microsoft_did_not_confirm_finds_no_invitation(start):
    """In the e-mail field of an account anybody can write any address."""
    m = start(MICROSOFT)
    m.storage.invite("boss@example.in", ["admin"], first(m))
    _, r = sign_in(m, **{**MS, "email": "boss@example.in"})
    assert r.status_code == 403
    guest = {**MS, "acct": 1, "preferred_username": "boss@example.in", "email": "boss@example.in"}
    _, r = sign_in(m, **guest)
    assert r.status_code == 403 and "did not confirm your e-mail address" in r.text
    _, r = sign_in(m, **{**guest, "xms_edov": True})
    assert r.status_code == 303


def test_a_member_of_an_earlier_version_is_found_again(start):
    m = start(MICROSOFT)
    first(m)
    old = m.storage.sign_in("s1", "asha@example.in", "Asha", ["viewer"])[0]
    _, r = sign_in(m, **MS)
    assert r.status_code == 303 and m.storage.get_user(old["id"])["sub"].startswith("microsoft:")
    assert len(m.storage.list_users()) == 2


def test_a_role_that_microsoft_gives(start):
    m = start(MICROSOFT)
    first(m)
    _, r = sign_in(m, **{**MS, "roles": ["dpdp-team-member", "something"]})
    assert r.status_code == 303 and m.storage.list_users()[0]["roles"] == ["team_member"]


# ---------------------------------------------------------------- Google
@pytest.mark.parametrize("says", [
    {"hd": "other.in"},
    {"hd": None},  # a private account with an address of the company
    {"aud": "another-app"},
    {"iss": "https://evil.example"},
])  # fmt: skip
def test_google_answers_that_are_refused(start, says):
    g = start(GOOGLE, OIDC_DOMAIN="example.in, second.in")
    g.storage.invite("asha@example.in", ["admin"], first(g))
    _, r = sign_in(g, **{**GO, **says})
    assert r.status_code == 403 and len(g.storage.list_users()) == 1


def test_google_needs_a_confirmed_address_for_an_invitation(start):
    g = start(GOOGLE, OIDC_DOMAIN="example.in")
    g.storage.invite("asha@example.in", ["team_member"], first(g))
    _, r = sign_in(g, **{**GO, "email_verified": False})
    assert r.status_code == 403
    _, r = sign_in(g, **GO)
    assert r.status_code == 303 and g.asked["hd"] == "example.in"


def test_google_gives_no_roles(start):
    g = start(GOOGLE, OIDC_DOMAIN="example.in")
    first(g)
    _, r = sign_in(g, **{**GO, "roles": ["admin"], "realm_access": {"roles": ["admin"]}})
    assert r.status_code == 403


# ---------------------------------------------------------------- another service
def test_keycloak_gives_roles_only_in_a_signed_note_about_the_same_person(start):
    k = start(KEYCLOAK)
    first(k)
    k.access = {"realm_access": {"roles": ["admin"]}, "sub": "somebody-else"}
    assert sign_in(k, name="Ravi")[1].status_code == 403
    k.access = {"realm_access": {"roles": ["admin"]}, "azp": "another-app"}
    assert sign_in(k, name="Ravi")[1].status_code == 403
    k.access = {"realm_access": {"roles": ["dpdp-dpo"]}}
    assert sign_in(k, name="Ravi")[1].status_code == 303
    assert [u["roles"] for u in k.storage.list_users() if u["name"] == "Ravi"] == [["compliance_manager"]]


# ---------------------------------------------------------------- every service
def test_a_wrong_signature_an_old_answer_and_a_second_use_are_refused(start):
    m = start(MICROSOFT)
    m.storage.invite("asha@example.in", ["team_member"], first(m))
    m.key = STRANGE
    assert sign_in(m, **MS)[1].status_code == 403
    m.key = KEY
    c, back = ask(m)
    assert c.get(back.replace("state=", "state=x"), follow_redirects=False).status_code == 403  # asked by nobody
    c, back = ask(m)
    assert TestClient(m.app).get(back, follow_redirects=False).status_code == 403  # asked by another browser
    c, back = ask(m)
    assert c.get(back, follow_redirects=False).status_code == 303
    r = c.get(back, follow_redirects=False)
    assert r.status_code == 403 and "did not finish" in r.text
    assert c.get("/auth/callback?error=access_denied", follow_redirects=False).status_code == 403  # "Cancel"


@pytest.mark.parametrize("page, to", [
    ("/issues?show=mine", "/issues?show=mine"),
    ("/home", "/home"),
])  # fmt: skip
def test_people_land_on_the_page_they_wanted(start, page, to):
    m = start(MICROSOFT)
    m.storage.invite("asha@example.in", ["compliance_manager"], first(m))
    m.says = MS
    c, back = ask(m, page=page)
    assert c.get(back, follow_redirects=False).headers["location"] == to


@pytest.mark.parametrize(
    "bad", ["https://evil.example", "//evil.example", "/\\evil.example", "evil", "", None, "/a b", "/x\nSet-Cookie: a"]
)
def test_only_a_page_of_this_app(bad):
    from dpdp_guard import signin

    assert signin.inside(bad) == "/"


def test_the_address_for_the_company_behind_a_proxy(start):
    m = start(MICROSOFT, PUBLIC_URL="https://guard.example.in/")
    ask(m)
    assert m.asked["redirect_uri"] == "https://guard.example.in/auth/callback"


def test_a_company_that_does_not_answer(start):
    m = start(MICROSOFT)

    def gone(request):
        raise httpx.ConnectError("no")

    m.answer = gone
    importlib.reload(__import__("dpdp_guard.signin", fromlist=["x"])).TRANSPORT = httpx.MockTransport(gone)
    app_mod = importlib.reload(__import__("dpdp_guard.app", fromlist=["x"]))
    r = TestClient(app_mod.app).get("/login/sso", follow_redirects=False)
    assert r.status_code == 503 and "does not answer" in r.text


# ---------------------------------------------------------------- the first Admin
def code_in(caplog):
    return re.findall(r"setup code: (\S+)", caplog.text)[-1]


def test_the_first_person_needs_the_code_from_the_log(start, caplog):
    m = start(MICROSOFT)
    with TestClient(m.app):  # the start of the server
        pass
    code = code_in(caplog)
    c, r = sign_in(m, **MS)
    assert r.status_code == 303 and r.headers["location"] == "/login/code" and m.storage.nobody_yet()
    assert "You are the first one here" in c.get("/login/code").text and c.get("/home").status_code == 401
    assert c.post("/login/code", data={"code": "AAAA-BBBB-CCCC-DDDD"}).status_code == 403 and m.storage.nobody_yet()
    assert TestClient(m.app).post("/login/code", data={"code": code}).status_code == 403  # the code without a sign-in
    r = c.post("/login/code", data={"code": code.lower().replace("-", " ")}, follow_redirects=False)
    assert r.status_code == 303 and m.storage.list_users()[0]["roles"] == ["admin"]
    assert code not in json.dumps(m.storage.audit_log(), default=str)
    # the next one is not asked for a code, and does not become Admin
    _, r = sign_in(m, **{**MS, "oid": "XYZ-2"})
    assert r.status_code == 403 and len(m.storage.list_users()) == 1


def test_after_ten_wrong_tries_there_is_a_new_code(start, caplog):
    m = start(MICROSOFT)
    old = m.signin.new_code()
    for _ in range(10):
        assert not m.signin.code_fits("wrong")
    assert not m.signin.code_fits(old) and code_in(caplog) != old


def test_two_people_with_the_code_page_open_and_one_admin(start):
    m = start(MICROSOFT)
    a, _ = sign_in(m, **MS)
    b, _ = sign_in(m, **{**MS, "oid": "XYZ-2"})
    code = m.signin.new_code()
    assert a.post("/login/code", data={"code": code}, follow_redirects=False).status_code == 303
    assert b.post("/login/code", data={"code": code}, follow_redirects=False).status_code == 403
    assert len(m.storage.list_users()) == 1


def test_an_installation_that_is_in_use_shows_no_code(start, caplog):
    m = start(MICROSOFT)
    first(m)
    with TestClient(m.app):
        pass
    assert "setup code" not in caplog.text


# ---------------------------------------------------------------- the limit of scans
def test_each_person_has_a_limit_of_their_own(env):
    """Behind a proxy all people come from one address, and shared one limit."""
    import types

    import dpdp_guard.app as app_mod

    def ask_as(uid):
        state = types.SimpleNamespace(user={"id": uid} if uid else None)
        return app_mod._who_asks(types.SimpleNamespace(state=state, client=types.SimpleNamespace(host="172.17.0.1")))

    assert len({ask_as("a"), ask_as("b"), ask_as(None)}) == 3 and ask_as(None) == "172.17.0.1"
