"""Sign-in, roles and the single permission policy (RBAC phase 1, specs/04-rbac.md).

Sign-in modes, picked from the environment:
  OIDC   - DPDP_OIDC_ISSUER, DPDP_OIDC_CLIENT_ID, DPDP_OIDC_CLIENT_SECRET, DPDP_SESSION_SECRET are set.
           The identity provider (Keycloak, Entra ID, Okta, Google) proves who the person is.
           DPDP Guard stores who may do what: users, role grants and invitations live in its own database
           and are re-read on every request, so suspensions and role changes apply immediately.
  Basic  - DPDP_PASSWORD is set: one shared login (small installs).
  Open   - neither is set: local use only.
In Basic and Open mode the single user holds Admin, Compliance Manager and Engineer so that
every feature can be tried; independent review cannot be enforced with one shared identity.

Five roles (RBAC requirements v1.1). Each grant has a scope: organisation, source or assignment.
Phase 1 evaluates organisation-scope grants; source and assignment scopes are stored and are
enforced from phase 2 (data sources) and phase 3 (assignments).
"""

from __future__ import annotations

import os
import time

ADMIN, CM, EM, CONTRIB, VIEWER = "admin", "compliance_manager", "engineering_manager", "contributor", "viewer"

ROLES = {ADMIN: "Admin", CM: "Compliance Manager", EM: "Engineer", CONTRIB: "Contributor", VIEWER: "Viewer"}
# RBAC-02: four standard personas. engineering_manager keeps its ID and claims and is shown as Engineer. Contributor is
# kept for existing grants and scoped assignments but is not offered when onboarding, and is never converted.
ONBOARDING = [ADMIN, CM, EM, VIEWER]

# Earlier role names (v1.8-v1.9) keep working in identity-provider claims during migration.
LEGACY = {
    "org_admin": ADMIN,
    "dpo": CM,
    "engineering_lead": EM,
    "security_lead": EM,
    "developer": CONTRIB,
    "website_owner": CONTRIB,
    "auditor": VIEWER,
    "executive": VIEWER,
}

EXEC = {ADMIN, CM, EM, CONTRIB}  # BR-21: may run first scans, rescans and retries
APPROVER_ROLES = {CM, EM}  # BR-07: an Admin cannot grant these to themselves

# The default policy from the permission matrix, for features that exist today.
PERMISSIONS = {
    # Scanning (3.2)
    "scan.run": EXEC,
    "scan.public_check": EXEC,  # check any website; the result is visible only to whoever ran it
    "scan.database": EXEC,
    "scan.schedule": {ADMIN, EM},
    "settings.databases": {ADMIN, EM},  # allowed database hosts
    "source.view": {ADMIN, CM, EM},  # Contributors see only sources granted to them
    "source.manage": {ADMIN, EM},  # register, edit, test, disable; free-form scans of new targets
    "source.credentials": {ADMIN},  # set or rotate saved credentials (write-only)
    "source.grant": {ADMIN},  # give someone a role on one source
    # Compliance and remediation (3.3)
    "profile.edit": {CM},  # determine applicability
    "register.view": {ADMIN, CM, EM},  # the data register (what personal data, why, how long)
    "register.edit": {CM, EM},
    "finding.not_issue": {CM, EM},  # request a false-positive exclusion
    "finding.exclude": {CM, EM},
    "work.assign": {ADMIN, CM, EM},  # who fixes a place and by when
    "evidence.submit": {CM, EM, CONTRIB},
    "evidence.attest": {CM, EM},
    "evidence.review": {CM},  # approve, reject or return evidence
    "risk.accept": {CM},  # exceptions
    "case.manage": {CM},  # privacy operations: rights, grievance, breach
    # Reports and audit (3.4)
    "scan.share": {ADMIN, CM},  # share a finished organisation report with viewers (off by default)
    "report.pdf": {ADMIN, CM, EM},
    "report.technical": {EM},  # JSON and SARIF
    "pack.export": {ADMIN, CM},
    "rows.view": {CM, EM},  # which rows to fix: primary keys only, encrypted, for 30 days
    "audit.view": {ADMIN, CM},
    # Organisation and administration (3.1)
    "users.manage": {ADMIN},
}


def mode() -> str:
    """Sign-in mode from the environment: 'oidc', 'basic' (shared password) or 'open'."""
    if all(
        os.environ.get(k)
        for k in ("DPDP_OIDC_ISSUER", "DPDP_OIDC_CLIENT_ID", "DPDP_OIDC_CLIENT_SECRET", "DPDP_SESSION_SECRET")
    ):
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


def normalise_role(r: str) -> str | None:
    """Map a role name from an identity provider to one of ROLES, or None if it is not ours."""
    r = str(r).lower().replace("-", "_").removeprefix("dpdp_")
    return r if r in ROLES else LEGACY.get(r)


def roles_from_claims(claims: dict) -> list[str]:
    """Roles granted by OIDC token claims (claim path from DPDP_OIDC_ROLES_CLAIM)."""
    raw = _claim(claims, os.environ.get("DPDP_OIDC_ROLES_CLAIM", "realm_access.roles")) or []
    if isinstance(raw, str):
        raw = raw.replace(",", " ").split()
    out = []
    for r in raw:
        n = normalise_role(r)
        if n and n not in out:
            out.append(n)
    return out


def user_from_claims(claims: dict) -> dict:
    """Build the session user record from OIDC token claims."""
    return {
        "name": claims.get("name") or claims.get("preferred_username") or claims.get("email") or claims.get("sub"),
        "email": (claims.get("email") or "").lower() or None,
        "sub": claims.get("sub"),
        "roles": roles_from_claims(claims),
        "status": "active",
    }


def can(user: dict | None, perm: str) -> bool:
    """The one policy check used by pages, APIs, downloads and background jobs (BR-17, BR-18)."""
    if not user or user.get("status", "active") != "active":
        return False
    return bool(set(user.get("roles", [])) & PERMISSIONS.get(perm, set()))


def can_source(user: dict | None, perm: str, source_id: str) -> bool:
    """Organisation-wide roles, or a grant scoped to this one source (BR-05: never mix scopes)."""
    if can(user, perm):
        return True
    if not user or user.get("status", "active") != "active":
        return False
    roles = {
        g["role"] for g in user.get("grants", []) if g.get("scope_type") == "source" and g.get("scope_id") == source_id
    }
    return bool(roles & PERMISSIONS.get(perm, set()))


def owns_scan(user: dict | None, row: dict) -> bool:
    """True if this user started the scan (public website checks are visible only to their owner)."""
    if not user:
        return False
    if user.get("id") and row.get("initiated_by"):
        return str(row["initiated_by"]) == str(user["id"])
    return bool(row.get("initiator")) and row.get("initiator") == user.get("name")


def is_shared(row: dict | None) -> bool:
    """A finished organisation report shared with viewers. A public website check is never shared."""
    return (
        bool(row)
        and bool(row.get("shared_viewers"))
        and row.get("scan_type") != "public"
        and row.get("status") == "done"
    )


def can_view_scan(user: dict | None, row: dict) -> bool:
    """Who may see a scan, its report and every export of it. The one check for scan visibility.

    Quick checks: only the person who ran them, not even an Admin, and only for 30 days. Organisation scans: Admin, Compliance
    Manager and Engineer see all; everyone else sees scans they ran and scans of sources granted to them.
    Viewers also see finished reports a Compliance Manager or Admin shared with viewers, read-only.
    """
    if not user or user.get("status", "active") != "active" or not row:
        return False
    if row.get("scan_type") == "public":
        late = row.get("keep_until") and row["keep_until"] < time.time()
        return not late and (owns_scan(user, row) or bool(user.get("owner")))  # "owner": there is only one person
    roles = set(user.get("roles", []))
    if ADMIN in roles or owns_scan(user, row):
        return True
    if roles & {CM, EM}:
        return True
    if VIEWER in roles and is_shared(row):
        return True
    sid = row.get("source_id")
    return bool(sid) and any(
        g.get("scope_type") == "source" and g.get("scope_id") == sid for g in user.get("grants", [])
    )


def source_ids(user: dict | None, perm: str) -> set[str] | None:
    """None means every source (organisation-wide permission); otherwise the source ids granted for perm."""
    if can(user, perm):
        return None
    return {
        g["scope_id"]
        for g in (user or {}).get("grants", [])
        if g.get("scope_type") == "source" and g["role"] in PERMISSIONS.get(perm, set())
    }


def local_user(name="local") -> dict:
    """The single local user used when sign-in is off (local mode)."""
    return {
        "id": None,
        "name": name,
        "email": None,
        "sub": name,
        "roles": [ADMIN, CM, EM],
        "status": "active",
        "org_id": "default",
        "single_user": True,
    }


def single_user() -> bool:
    """True in local mode with one full-access person and no sign-in (DPDP_SINGLE_USER, the default)."""
    return mode() == "open" and os.environ.get("DPDP_SINGLE_USER", "1") != "0"


def owner_user() -> dict:
    """Single-user local mode (DPDP_SINGLE_USER, the default): one full-access person named "Administrator", no sign-in.

    Roles and grants are untouched: with DPDP_SINGLE_USER=0 the local role picker or SSO decide who may do what.
    """
    return {**local_user("Administrator"), "owner": True}


# What each role is for, shown on the sign-in screen (local mode) and in the profile menu.
PERSONAS = {
    ADMIN: "Sets up the organisation, users, data sources and credentials. Cannot approve evidence.",
    CM: "Owns DPDP compliance: applicability, evidence review, exceptions and privacy cases.",
    EM: "Owns technical fixes: registers targets, runs scans, reviews observations and verifies work.",
    CONTRIB: "Runs scans on assigned sources and submits fixes for review.",
    VIEWER: "Reads reports and dashboards. Cannot run or change anything.",
}


def persona_user(role: str) -> dict:
    """Local mode only: one person trying the product as a single role."""
    return {
        "id": None,
        "name": ROLES[role],
        "email": None,
        "sub": "local-" + role,
        "roles": [role],
        "status": "active",
        "org_id": "default",
        "single_user": True,
        "persona": True,
    }
