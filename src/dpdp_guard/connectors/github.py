"""GitHub.com and GitHub Enterprise Server.

Written from the documentation: "Generating a user access token for a GitHub App" (device flow), "Refreshing user access
tokens", "Rate limits for the REST API", and the REST pages for installations, repositories and branches."""

from __future__ import annotations

import re
from urllib.parse import quote

from . import repositories as r


class GitHub:
    key, name, public = "github", "GitHub", "github.com"
    accept = "application/json"
    git_user = "x-access-token"
    path = re.compile(r"[\w.-]+/[\w.-]+")
    client_id, slug = "DPDP_GITHUB_CLIENT_ID", "DPDP_GITHUB_APP_SLUG"
    own = "GitHub Enterprise Server"
    token_help = "Make a fine-grained token with two rights: Contents: read, and Metadata: read."
    token_example = "github_pat_…"
    not_allowed = "An administrator of your organisation at GitHub must allow this app first."
    settings = "/settings/installations"

    def api(self, server: str) -> str:
        return "https://api.github.com" if server == self.public else f"https://{server}/api/v3"

    # ------------------------------------------------ sign in
    def begin(self, server: str, client: str) -> r.SignIn:
        _, got, _h = r.ask(
            self, "POST", f"https://{server}/login/device/code", data={"client_id": client}, passing=(400, 404)
        )
        return r.sign_in_of(self, got, f"https://{server}/login/device")

    def check(self, server: str, client: str, waiting: r.SignIn) -> r.Access | None:
        data = {"client_id": client, "device_code": waiting.device, "grant_type": r.GRANT}
        _, got, _h = r.ask(self, "POST", f"https://{server}/login/oauth/access_token", data=data, passing=(400,))
        return r.asked(self, got, waiting)

    def refresh(self, server: str, client: str, old: str) -> r.Access:
        data = {"client_id": client, "grant_type": "refresh_token", "refresh_token": old}
        _, got, _h = r.ask(self, "POST", f"https://{server}/login/oauth/access_token", data=data, passing=(400,))
        return r.refreshed(got)

    # ------------------------------------------------ what is there
    def account(self, server: str, secret: str) -> dict:
        """{name, writes, ends}. writes: True when the token says that it can change code, None when it does not say."""
        _, got, headers = r.ask(self, "GET", self.api(server) + "/user", secret)
        name = got.get("login") if isinstance(got, dict) else None
        if not isinstance(name, str):
            raise r.Stopped("This server does not answer as GitHub does. Check the name of the server.")
        rights = {x.strip() for x in headers.get("x-oauth-scopes", "").split(",")}  # classic tokens only
        return {"name": name[:100], "writes": True if rights & {"repo", "public_repo"} else None, "ends_at": None}

    def repositories(self, server: str, secret: str, way: str):
        if way == "token":
            found, more = r.pages(self, self.api(server) + "/user/repos", secret, {"sort": "pushed"})
        else:  # what the person gave to our app, and nothing else
            found, more = [], False
            places, _ = r.pages(self, self.api(server) + "/user/installations", secret, key="installations", most=5)
            for p in places:
                if isinstance(p.get("id"), int):
                    url = f"{self.api(server)}/user/installations/{p['id']}/repositories"
                    part, cut = r.pages(self, url, secret, key="repositories")
                    found, more = found + part, more or cut
        out = {x["name"]: x for x in map(self._one, found) if x}
        return sorted(out.values(), key=lambda x: x["changed"], reverse=True), more

    def _one(self, x: dict) -> dict | None:
        name, branch = x.get("full_name"), x.get("default_branch")
        if not isinstance(name, str) or not self.path.fullmatch(name):
            return None
        return {
            "name": name,
            "private": x.get("private") is not False,
            "branch": branch if isinstance(branch, str) else "",
            "changed": str(x.get("pushed_at") or "")[:10],
        }

    def repository(self, server: str, secret: str, name: str) -> dict:
        _, got, _h = r.ask(self, "GET", f"{self.api(server)}/repos/{quote(name)}", secret)
        if not isinstance(got, dict) or not (one := self._one(got)) or one["name"].lower() != name.lower():
            raise r.Stopped(r.GONE)
        return one

    def branches(self, server: str, secret: str, name: str):
        found, more = r.pages(self, f"{self.api(server)}/repos/{quote(name)}/branches", secret, most=10)
        return [x["name"] for x in found if isinstance(x.get("name"), str) and r.branch_ok(x["name"])], more

    def has_branch(self, server: str, secret: str, name: str, branch: str) -> bool:
        url = f"{self.api(server)}/repos/{quote(name)}/branches/{quote(branch, safe='')}"
        status, got, _h = r.ask(self, "GET", url, secret, passing=(404,))
        return status == 200 and isinstance(got, dict) and got.get("name") == branch

    @staticmethod
    def line(base: str, commit: str, file: str, no: int | None) -> str:
        return f"{base}/blob/{commit}/{quote(file)}" + (f"#L{no}" if no else "")
