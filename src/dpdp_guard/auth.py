"""Sign-in and roles (Step 16).

Three modes, picked from the environment:
  OIDC   - DPDP_OIDC_ISSUER, DPDP_OIDC_CLIENT_ID, DPDP_OIDC_CLIENT_SECRET, DPDP_SESSION_SECRET are set.
           Works with Keycloak (recommended) or any OpenID Connect provider (Entra ID, Okta, Google).
           Roles come from the token claim DPDP_OIDC_ROLES_CLAIM (default realm_access.roles).
  Basic  - DPDP_PASSWORD is set: one shared login with the Org admin role (small installs).
  Open   - neither is set: local use only; the user is "local" with the Org admin role.

Roles follow the personas in docs/strategy/ai-model-and-sso.md. A provider role may be written
exactly (dpo) or with a prefix (dpdp-dpo, dpdp_dpo).
"""
from __future__ import annotations

import os

ROLES = {
    "org_admin": "Org admin",
    "dpo": "DPO",
    "engineering_lead": "Engineering lead",
    "developer": "Developer",
    "website_owner": "Website owner",
    "security_lead": "Security lead",
    "auditor": "Auditor",
    "executive": "Executive",
}

PERMISSIONS = {
    "scan.run": {"org_admin", "dpo", "engineering_lead", "developer", "website_owner", "security_lead"},
    "scan.database": {"org_admin", "dpo", "security_lead", "engineering_lead"},
    "finding.not_issue": {"org_admin", "dpo", "engineering_lead", "developer", "security_lead", "website_owner"},
    "finding.exclude": {"org_admin", "dpo", "engineering_lead", "security_lead"},
    "profile.edit": {"org_admin", "dpo"},
    "settings.databases": {"org_admin", "security_lead"},
    "evidence.submit": {"org_admin", "dpo", "engineering_lead", "developer", "website_owner", "security_lead"},
    "evidence.attest": {"org_admin", "dpo", "engineering_lead", "security_lead", "website_owner"},
    "evidence.review": {"org_admin", "dpo"},
    "risk.accept": {"org_admin", "dpo", "executive"},
    "case.manage": {"org_admin", "dpo", "security_lead"},
    "pack.export": {"org_admin", "dpo", "auditor", "executive"},
    "audit.view": {"org_admin", "dpo", "auditor"},
}


def mode() -> str:
    if all(os.environ.get(k) for k in ("DPDP_OIDC_ISSUER", "DPDP_OIDC_CLIENT_ID", "DPDP_OIDC_CLIENT_SECRET", "DPDP_SESSION_SECRET")):
        return "oidc"
    if os.environ.get("DPDP_PASSWORD"):
        return "basic"
    return "open"


def _claim(token: dict, path: str):
    cur = token
    for part in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


def roles_from_claims(claims: dict) -> list[str]:
    raw = _claim(claims, os.environ.get("DPDP_OIDC_ROLES_CLAIM", "realm_access.roles")) or []
    if isinstance(raw, str):
        raw = raw.replace(",", " ").split()
    out = []
    for r in raw:
        r = str(r).lower().replace("-", "_")
        r = r.removeprefix("dpdp_")
        if r in ROLES and r not in out:
            out.append(r)
    return out


def user_from_claims(claims: dict) -> dict:
    return {"name": claims.get("name") or claims.get("preferred_username") or claims.get("email") or claims.get("sub"),
            "email": claims.get("email"), "sub": claims.get("sub"), "roles": roles_from_claims(claims)}


def can(user: dict | None, perm: str) -> bool:
    return bool(user) and bool(set(user.get("roles", [])) & PERMISSIONS.get(perm, set()))


def local_user(name="local") -> dict:
    return {"name": name, "email": None, "sub": name, "roles": ["org_admin"]}
