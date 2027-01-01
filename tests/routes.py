"""Every address of the app and who may use it (SPEC 4, A0). A new address without a line here fails the test
(tests/integration/test_route_permissions.py). The words:

  anyone    also without signing in
  member    everybody who signed in
  scan      whoever may see this scan (auth.can_view_scan)
  source    whoever has a role on this system
  demo      only while the demo is on; with a permission behind it, that is needed too
  switched off   the page exists only in another setting, and answers 404
  else      the permission in auth.PERMISSIONS that is needed. "a / b": one of them is enough. "a + b": both"""

WHO = {
    "GET /openapi.json": "member",
    "GET /docs": "member",
    "GET /docs/oauth2-redirect": "member",
    "GET /redoc": "member",
    "POST /database/test": "scan.database + source.manage",
    "POST /sources/{sid}/test": "scan.database",
    "GET /": "member",
    "GET /home": "member",
    "GET /systems/new": "member",
    "GET /quick": "scan.public_check",
    "POST /quick": "scan.public_check",
    "POST /quick/file": "scan.public_check",
    "GET /quick/{scan_id}": "scan",
    "GET /quick/{scan_id}/issue/{no}": "scan",
    "POST /quick/{scan_id}/again": "scan.public_check",
    "GET /issues": "member",
    "GET /issues/plan.csv": "report.pdf",
    "GET /issues/{no}": "source",
    "POST /issues/{no}/{what}": "source",
    "GET /prove/{oid}": "register.view / evidence.submit / evidence.review",
    **dict.fromkeys(
        (
            "GET /setup",
            "GET /policy",
            "GET /register",
            "GET /sources",
            "GET /sources/{sid}",
            "GET /settings/databases",
            "GET /history",
            "GET /readiness",
            "GET /controls",
            "GET /cases",
            "GET /cases/{cid}",
            "GET /journey",
            "GET /whats-new",
            "GET /scan-new",
            "GET /fix",
            "GET /ask",
            "GET /view/{name}",
        ),
        "member",
    ),  # older addresses: they only lead on, and the new page asks for the permission
    "GET /history.csv": "report.pdf",
    "GET /legal/{name}.pdf": "member",
    "POST /scan": "scan.public_check",
    "POST /scan/files": "scan.database + source.manage",
    "GET /scan/{scan_id}": "scan",
    "GET /scan/{scan_id}/finding/{rule_id}": "scan",
    "GET /scan/{scan_id}/picture/{key}": "scan",
    "POST /scan/{scan_id}/share": "scan.share",
    "POST /scan/{scan_id}/decision": "finding.not_issue",
    "POST /scan/{scan_id}/resolution": "finding.not_issue",
    "POST /scan/{scan_id}/resolution/{res_id}/{action}": "finding.not_issue",
    "GET /scan/{scan_id}/obligation/{oid}": "scan",
    "GET /scan/{scan_id}/status": "scan",
    "POST /scan/{scan_id}/stop": "scan",
    "POST /scan/{scan_id}/exclude": "finding.exclude",
    "POST /scan/{scan_id}/suppress": "finding.not_issue",
    "GET /scan/{scan_id}/report.json": "report.technical",
    "GET /scan/{scan_id}/report.sarif": "report.technical",
    "GET /scan/{scan_id}/report.pdf": "report.pdf",
    "GET /scan/{scan_id}/fix-list.csv": "rows.view",
    "GET /scan/{scan_id}/findings.csv": "report.pdf",
    "GET /scan/{scan_id}/pack.zip": "pack.export",
    "GET /pack/public-key": "member",
    "POST /scan/{scan_id}/schedule": "scan.schedule",
    "POST /schedules/{sid}/delete": "scan.schedule",
    "GET /alerts.json": "member",
    "GET /requests": "case.manage / audit.view",
    "POST /cases": "case.manage",
    "GET /requests/{cid}": "case.manage / audit.view",
    "POST /cases/{cid}/milestone": "case.manage",
    "POST /cases/{cid}/receipt": "case.manage",
    "POST /cases/{cid}/ticket": "case.manage",
    "POST /outbox/{oid}/decide": "case.manage",
    "GET /systems": "member",
    "POST /sources": "source.manage",
    "GET /systems/{sid}": "source",
    "GET /systems/scan/{scan_id}": "scan",
    "POST /sources/{sid}/edit": "source.manage",
    "POST /sources/{sid}/enabled": "source.manage",
    "POST /sources/{sid}/grants": "source.grant",
    "POST /sources/{sid}/grants/{gid}/revoke": "source.grant",
    "POST /sources/{sid}/schedule": "scan.schedule",
    "POST /sources/{sid}/meta": "source.manage",
    "POST /sources/{sid}/consent-links": "source.manage",
    "GET /products": "switched off",
    "POST /products": "switched off",
    "POST /sources/run": "source",
    "POST /sources/{sid}/run": "source",
    "POST /scan/{scan_id}/{kind}": "scan",
    "GET /admin/users": "users.manage",
    "POST /admin/users/invite": "users.manage",
    "POST /admin/users/{uid}/roles": "users.manage",
    "POST /admin/users/{uid}/status": "users.manage",
    "POST /admin/invitations/{iid}/{action}": "users.manage",
    "GET /systems/servers": "member",
    "POST /settings/databases": "settings.databases",
    "POST /settings/databases/remove": "settings.databases",
    "GET /profile": "register.view",
    "POST /profile": "profile.edit",
    "POST /profile/duties": "register.view",
    "POST /evidence/{oid}": "evidence.submit",
    "POST /evidence/{eid}/review": "evidence.review",
    "GET /evidence/{eid}/file": "evidence.submit / evidence.review / pack.export",
    "GET /audit": "audit.view",
    "GET /what-we-check": "switched off",
    "GET /how-we-test": "switched off",
    "GET /glossary": "switched off",
    "GET /demo-site/{version}/{path:path}": "demo",
    "GET /en_US/fbevents.js": "demo",
    "GET /analytics.js": "demo",
    "GET /healthz": "anyone",
    "GET /records/register": "register.view",
    "GET /records/register/older": "register.view",
    "GET /records/register/older/look": "register.view",
    "POST /records/register/older/look": "register.edit",
    "GET /records/register/new": "register.edit",
    "POST /records/register/new": "register.edit",
    "GET /records/register/{aid}": "register.view",
    "POST /records/register/{aid}": "register.edit",
    "POST /records/register/{aid}/delete": "register.edit",
    "GET /register/export.csv": "register.view",
    "POST /register": "register.edit",
    "POST /register/import": "register.edit",
    "POST /register/import/save": "register.edit",
    "POST /register/types": "register.edit",
    "POST /register/types/{tid}/delete": "register.edit",
    "GET /register/template.csv": "register.view",
    "GET /records/policies": "register.view",
    "POST /demo/remove": "register.edit",
    "POST /demo/scenario": "demo: register.edit",
    "POST /demo/database": "demo: register.edit",
    "GET /demo/database": "demo: source.manage",
    "POST /register/demo": "register.edit",
    "POST /policy/demo": "register.edit",
    "POST /policy/{section}": "register.edit",
    "POST /register/{rid}/delete": "register.edit",
    "POST /scan/{scan_id}/columns/answer": "register.edit",
    "GET /sources/{source_id}/column-answers": "register.view",
    "GET /scan/{scan_id}/place/{key:path}": "scan",
    "POST /scan/{scan_id}/place/work": "work.assign",
    "POST /scan/{scan_id}/place/decision": "finding.not_issue",
    "POST /scan/{scan_id}/place/check": "scan",
    "GET /scan/{scan_id}/plan.csv": "report.pdf",
    "GET /scan/{scan_id}/columns.csv": "report.pdf",
    "POST /scan/{scan_id}/table/missing": "finding.not_issue",
    "POST /connections/token": "source.credentials",
    "POST /connections/sign-in": "source.credentials",
    "POST /connections/sign-in/check": "source.credentials",
    "GET /connections/{cid}/repositories": "source.manage",
    "GET /connections/{cid}/branches": "source.manage",
    "POST /connections/{cid}/disconnect": "source.credentials",
    "POST /connections/{cid}/scan": "source.manage",
    "POST /settings/code-servers": "settings.databases",
    "POST /settings/code-servers/remove": "settings.databases",
    "GET /prove": "member",
    "GET /login": "anyone",
    "GET /login/sso": "anyone",
    "GET /auth/callback": "anyone",
    "GET /logout": "anyone",
}


def every(app) -> list:
    """All addresses, also those of the included routers: [(method, path, route)]."""
    out, todo = [], list(app.routes)
    while todo:
        r = todo.pop(0)
        inner = getattr(r, "original_router", None) or getattr(r, "router", None)
        if inner is not None:
            todo += inner.routes
        elif getattr(r, "path", None) and getattr(r, "methods", None):
            out += [(m, r.path, r) for m in sorted(r.methods - {"HEAD"})]
        else:
            raise AssertionError(f"An address of an unknown kind: {r!r}")
    return out


def may(who: str, roles: set) -> bool | None:
    """Whether these roles have the permission of a line. None when the line asks for no permission."""
    from dpdp_guard import auth

    has = lambda p: bool(auth.PERMISSIONS[p.strip()] & roles)  # noqa: E731
    if "." not in who:
        return None
    return any(map(has, who.split("/"))) if "/" in who else all(map(has, who.split("+")))
