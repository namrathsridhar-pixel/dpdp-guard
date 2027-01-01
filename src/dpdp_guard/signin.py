"""The sign-in of the company: Microsoft, Google, or another service that speaks OpenID Connect (Keycloak, Okta).

The service says who somebody is. DPDP Guard decides who may come in, and what they may do:
- Only the own organisation: one Microsoft organisation, never "common"; for Google the domains that the server names.
- A person is known by the ID that the service never gives twice, never by the e-mail address. Microsoft and Google say so:
  learn.microsoft.com/entra/identity-platform/id-token-claims-reference and
  developers.google.com/identity/openid-connect/openid-connect. An address only finds an open invitation, and only when
  the service has confirmed it.
- The first person of an empty installation needs the code that the server wrote into its log."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import secrets
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from fastapi import Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from . import auth, storage

log = logging.getLogger("dpdp_guard.signin")
TRANSPORT: Any = None  # a test puts its made-up service here; else the internet
MINUTES = 15  # for the setup code after the sign-in
TRIES = 10
NOT_FINISHED = "The sign-in did not finish. Please try again."
NOT_OURS = "This account does not belong to the organisation that uses this DPDP Guard. Sign in with your work account."


class Refused(Exception):
    """This sign-in is not accepted. The text is for the person."""


class WrongSetting(RuntimeError):
    """The server does not start with a sign-in that is open too wide."""


@dataclass(frozen=True)
class Service:
    kind: str  # microsoft, google or other
    issuer: str
    name: str
    tenant: str = ""  # Microsoft: the ID of the organisation
    domains: tuple[str, ...] = ()  # Google: the domains of the organisation
    roles: str = ""  # where the service writes roles, "" when it has none


def service() -> Service:
    """What the settings of the server say. Raises WrongSetting when strangers could come in."""
    issuer = os.environ["DPDP_OIDC_ISSUER"].strip().rstrip("/").removesuffix("/.well-known/openid-configuration")
    said, named = os.environ.get("DPDP_OIDC_ROLES_CLAIM"), os.environ.get("DPDP_OIDC_NAME")
    host = (urlsplit(issuer).hostname or "").lower()
    if host == "sts.windows.net" or host.startswith("login.microsoftonline."):
        m = re.fullmatch(r"https://(login\.microsoftonline\.[a-z]+)/([0-9a-fA-F-]{36})/v2\.0", issuer)
        if not m or not re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", m[2].lower()):
            raise WrongSetting(
                "DPDP_OIDC_ISSUER for Microsoft is https://login.microsoftonline.com/<ID of your organisation>/v2.0. The ID "
                "is the Directory (tenant) ID. With common, organizations or consumers everybody could sign in."
            )
        issuer = f"https://{m[1]}/{m[2].lower()}/v2.0"
        return Service("microsoft", issuer, named or "Microsoft", tenant=m[2].lower(), roles=said or "roles")
    if host == "accounts.google.com":
        domains = tuple(d for x in os.environ.get("DPDP_OIDC_DOMAIN", "").split(",") if (d := x.strip().lower()))
        if not domains:
            raise WrongSetting(
                "Set DPDP_OIDC_DOMAIN to the domain of your organisation, for example example.in. Without it everybody with "
                "a Google account could sign in."
            )
        return Service("google", "https://accounts.google.com", named or "Google", domains=domains, roles=said or "")
    return Service("other", issuer, named or "your organisation's SSO", roles=said or "realm_access.roles")


def _true(v: Any) -> bool:
    return v is True or str(v).lower() in ("true", "1")


def _address(v: Any) -> str:
    v = str(v or "").strip().lower()
    return v if re.fullmatch(r"[^@\s]{1,120}@[^@\s]{1,120}", v) else ""


def person(claims: dict, s: Service, client_id: str) -> dict:
    """Who signed in, from the signed answer of the service. Its signature, its time and the question it belongs to were
    checked before. {sub, older, name, email, confirmed, roles}: older is the ID under which an earlier version knew them."""
    aud = claims.get("aud")
    if client_id not in (aud if isinstance(aud, list) else [aud]) or not claims.get("sub"):
        raise Refused(NOT_FINISHED)
    sub, email = str(claims["sub"]), _address(claims.get("email"))
    who = {"sub": sub, "older": "", "confirmed": []}
    if s.kind == "microsoft":
        if claims.get("iss") != s.issuer or str(claims.get("tid") or "").lower() != s.tenant or not claims.get("oid"):
            raise Refused(NOT_OURS)
        who |= {"sub": f"microsoft:{s.tenant}:{str(claims['oid']).lower()}", "older": sub}
        # the sign-in name is given by the own organisation. Its e-mail field anybody may have written, unless it is confirmed
        own = _address(claims.get("preferred_username")) if str(claims.get("acct") or "0") != "1" else ""
        who["confirmed"] = [x for x in (own, email if _true(claims.get("xms_edov")) else "") if x]
        email = own or email
    elif s.kind == "google":
        if str(claims.get("hd") or "").lower() not in s.domains:  # the domain in the address proves nothing
            raise Refused(NOT_OURS)
        who["confirmed"] = [email] if email and _true(claims.get("email_verified")) else []
    else:
        who["confirmed"] = [email] if email and _true(claims.get("email_verified")) else []
    name = claims.get("name") or claims.get("preferred_username") or email or sub
    return who | {"name": str(name)[:120], "email": email or None, "roles": auth.roles_from_claims(claims, s.roles)}


def inside(path: Any) -> str:
    """Where to go after the sign-in: only a page of this app."""
    p = str(path or "")
    return p if re.fullmatch(r"/(?![/\\])[^\\\s]{0,500}", p) else "/"


# ---------------------------------------------------------------- the first Admin
_CODE: dict = {}


def new_code() -> str:
    """A code for the first Admin. Only its hash stays in memory; the code itself is in the log of the server."""
    letters = "ABCDEFGHJKMNPQRSTVWXYZ23456789"  # none that look alike
    code = "-".join("".join(secrets.choice(letters) for _ in range(4)) for _ in range(4))
    _CODE.update(hash=_hash(code), left=TRIES)
    log.warning("Nobody uses this installation yet. The first Admin signs in and enters this setup code: %s", code)
    return code


def _hash(code: str) -> str:
    return hashlib.sha256(re.sub(r"[^A-Z0-9]", "", code.upper()).encode()).hexdigest()


def code_fits(code: str) -> bool:
    """True once. After ten wrong tries there is a new code in the log."""
    if not _CODE:
        new_code()
        return False
    if secrets.compare_digest(_hash(code), _CODE["hash"]):
        _CODE.clear()
        return True
    _CODE["left"] -= 1
    if _CODE["left"] <= 0:
        new_code()
    return False


def at_start() -> None:
    if auth.mode() == "oidc" and storage.nobody_yet():
        new_code()


# ---------------------------------------------------------------- the addresses
def public_address(request: Request) -> str:
    """Our own address as the outside sees it. Behind a proxy the server itself may see only http."""
    said = os.environ.get("DPDP_PUBLIC_URL", "").strip().rstrip("/")
    return said + "/auth/callback" if said else str(request.url_for("auth_callback"))


def install(app, env) -> None:
    """/login, /login/sso, /login/code, /auth/callback and /logout for the sign-in of the company."""
    from authlib.integrations.starlette_client import OAuth

    s = service()
    client_id = os.environ["DPDP_OIDC_CLIENT_ID"]
    oauth = OAuth()
    oauth.register(
        name="idp",
        server_metadata_url=s.issuer + "/.well-known/openid-configuration",
        client_id=client_id,
        client_secret=os.environ["DPDP_OIDC_CLIENT_SECRET"],
        client_kwargs={"scope": "openid email profile", "code_challenge_method": "S256"}
        | ({"transport": TRANSPORT} if TRANSPORT else {}),
    )

    def show(problem="", setup=False, status=200):
        page = env.get_template("login.html").render(mode="oidc", idp=s.name, problem=problem, setup=setup)
        return HTMLResponse(page, status_code=status)

    def enter(request: Request, user: dict, to: str) -> Response:
        request.session.clear()
        request.session["uid"] = user["id"]
        storage.audit(user["name"], "login", user.get("email") or "", ",".join(user["roles"]))
        return RedirectResponse(inside(to), status_code=303)

    def sign_in(who: dict, first_ok: bool) -> dict:
        return storage.sign_in(
            who["sub"],
            who["email"],
            who["name"],
            who["roles"],
            confirmed=who["confirmed"],
            older=who["older"],
            first_ok=first_ok,
        )[0]

    @app.get("/login", response_class=HTMLResponse)
    def login(request: Request):
        return show()

    @app.get("/login/sso")
    async def login_sso(request: Request):
        more = {"prompt": "select_account"} if s.kind != "other" else {}
        if s.kind == "google" and len(s.domains) == 1:
            more["hd"] = s.domains[0]  # only helps to choose the account; the check is in person()
        try:
            return await oauth.idp.authorize_redirect(request, public_address(request), **more)
        except Exception as e:
            log.warning("The sign-in service did not answer (%s)", type(e).__name__)
            return show(f"{s.name} does not answer. Please try again in a few minutes.", status=503)

    async def _claims(request: Request) -> dict:
        token = await oauth.idp.authorize_access_token(request)
        claims = dict(token.get("userinfo") or {})
        if s.kind != "other":
            return claims
        try:  # Keycloak writes the roles into the access token. Taken only when it is signed, and about the same person
            from authlib.jose import JsonWebKey
            from authlib.jose import jwt as _jwt

            at = _jwt.decode(token["access_token"], JsonWebKey.import_key_set(await oauth.idp.fetch_jwk_set()))
            at.validate()
            aud = at.get("aud")
            ours = at.get("azp") == client_id or client_id in (aud if isinstance(aud, list) else [aud])
            if ours and at.get("iss") == claims.get("iss") and at.get("sub") == claims.get("sub"):
                return {**dict(at), **claims}
        except Exception:
            pass  # the roles of the signed answer itself
        return claims

    @app.get("/auth/callback", name="auth_callback")
    async def auth_callback(request: Request):
        to = request.session.get("next")
        try:
            who = person(await _claims(request), s, client_id)
        except Refused as e:
            request.session.clear()
            return show(str(e), status=403)
        except Exception as e:  # an old answer, one that was used before, a wrong signature, or "Cancel"
            log.warning("A sign-in was not accepted (%s)", type(e).__name__)
            request.session.clear()
            return show(NOT_FINISHED, status=403)
        try:
            return enter(request, sign_in(who, first_ok=False), to)
        except storage.FirstAdmin:
            request.session.clear()
            request.session["setup"] = {"who": who, "until": time.time() + MINUTES * 60}
            return RedirectResponse("/login/code", status_code=303)
        except storage.AccessError as e:
            request.session.clear()
            return show(str(e), status=403)

    @app.get("/login/code", response_class=HTMLResponse)
    def setup(request: Request):
        return show(setup=True) if request.session.get("setup") else RedirectResponse("/login", status_code=303)

    @app.post("/login/code")
    def setup_code(request: Request, code: str = Form("")):
        wait = request.session.get("setup") or {}
        if wait.get("until", 0) < time.time() or not storage.nobody_yet():
            request.session.clear()
            return show("Please sign in again.", status=403)
        if not code_fits(code):
            return show(
                "This is not the code. It is in the log of the server, and a new start makes a new one.", True, 403
            )
        return enter(request, sign_in(wait["who"], first_ok=True), "/")

    @app.get("/logout")
    def logout(request: Request):
        request.session.clear()
        return RedirectResponse("/login", status_code=303)
