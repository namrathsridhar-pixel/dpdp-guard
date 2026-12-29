"""GitLab.com and a company's own GitLab server.

Written from the documentation: "OAuth 2.0 identity provider API" (device flow, refresh, Git over HTTPS), "Access token
scopes", "REST API" (pages), "REST API authentication", "Projects API" and "Branches API"."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from urllib.parse import quote

from . import repositories as r

RIGHTS = "read_api read_repository"


class GitLab:
    key, name, public = "gitlab", "GitLab", "gitlab.com"
    accept = "application/json"
    git_user = "oauth2"
    path = re.compile(r"[\w.-]+(/[\w.-]+){1,20}")  # groups in groups
    client_id, slug = "DPDP_GITLAB_CLIENT_ID", ""
    own = "your own GitLab server"
    token_help = "Make a personal, group or project token with two rights: read_api and read_repository."
    token_example = "glpat-…"
    not_allowed = "This access may not read the list. It needs two rights: read_api and read_repository."
    settings = "/-/user_settings/applications"

    def api(self, server: str) -> str:
        return f"https://{server}/api/v4"

    # ------------------------------------------------ sign in
    def begin(self, server: str, client: str) -> r.SignIn:
        data = {"client_id": client, "scope": RIGHTS}
        _, got, _h = r.ask(self, "POST", f"https://{server}/oauth/authorize_device", data=data, passing=(400, 401, 404))
        return r.sign_in_of(self, got, f"https://{server}/oauth/device")

    def check(self, server: str, client: str, waiting: r.SignIn) -> r.Access | None:
        data = {"client_id": client, "device_code": waiting.device, "grant_type": r.GRANT}
        _, got, _h = r.ask(self, "POST", f"https://{server}/oauth/token", data=data, passing=(400, 401))
        return r.asked(self, got, waiting)

    def refresh(self, server: str, client: str, old: str) -> r.Access:
        data = {"client_id": client, "grant_type": "refresh_token", "refresh_token": old}
        _, got, _h = r.ask(self, "POST", f"https://{server}/oauth/token", data=data, passing=(400, 401))
        return r.refreshed(got)

    # ------------------------------------------------ what is there
    def account(self, server: str, secret: str) -> dict:
        _, got, _h = r.ask(self, "GET", self.api(server) + "/user", secret)
        name = got.get("username") if isinstance(got, dict) else None
        if not isinstance(name, str):
            raise r.Stopped("This server does not answer as GitLab does. Check the name of the server.")
        # a token can describe itself; a sign-in cannot, and we know what we asked for
        status, me, _h = r.ask(
            self, "GET", self.api(server) + "/personal_access_tokens/self", secret, passing=(400, 401, 403, 404)
        )
        me = me if status == 200 and isinstance(me, dict) else {}
        rights = me.get("scopes") if isinstance(me.get("scopes"), list) else None
        writes = None if rights is None else bool({"api", "write_repository"} & {str(x) for x in rights})
        try:
            ends = datetime.fromisoformat(str(me.get("expires_at"))).replace(tzinfo=UTC).timestamp()
        except ValueError:
            ends = None
        return {"name": name[:100], "writes": writes, "ends_at": ends}

    def repositories(self, server: str, secret: str, way: str):
        params = {"membership": "true", "order_by": "last_activity_at"}
        found, more = r.pages(self, self.api(server) + "/projects", secret, params)
        return [x for x in map(self._one, found) if x], more

    def _one(self, x: dict) -> dict | None:
        name, branch = x.get("path_with_namespace"), x.get("default_branch")
        if not isinstance(name, str) or not self.path.fullmatch(name):
            return None
        return {
            "name": name,
            "private": x.get("visibility") != "public",
            "branch": branch if isinstance(branch, str) else "",
            "changed": str(x.get("last_activity_at") or "")[:10],
        }

    def repository(self, server: str, secret: str, name: str) -> dict:
        _, got, _h = r.ask(self, "GET", f"{self.api(server)}/projects/{quote(name, safe='')}", secret)
        if not isinstance(got, dict) or not (one := self._one(got)) or one["name"].lower() != name.lower():
            raise r.Stopped(r.GONE)
        return one

    def branches(self, server: str, secret: str, name: str):
        url = f"{self.api(server)}/projects/{quote(name, safe='')}/repository/branches"
        found, more = r.pages(self, url, secret, most=10)
        return [x["name"] for x in found if isinstance(x.get("name"), str) and r.branch_ok(x["name"])], more

    def has_branch(self, server: str, secret: str, name: str, branch: str) -> bool:
        url = f"{self.api(server)}/projects/{quote(name, safe='')}/repository/branches/{quote(branch, safe='')}"
        status, got, _h = r.ask(self, "GET", url, secret, passing=(404,))
        return status == 200 and isinstance(got, dict) and got.get("name") == branch

    @staticmethod
    def line(base: str, commit: str, file: str, no: int | None) -> str:
        return f"{base}/-/blob/{commit}/{quote(file)}" + (f"#L{no}" if no else "")
