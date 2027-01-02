"""Addresses that a person types: is it a website or a repository that may be scanned, and is it one of our systems?"""

from __future__ import annotations

from .. import connections, storage
from ..connectors import repositories
from ..scanners.website import safe_path

CODE_HOSTS = (
    "github.com",
    "www.github.com",
    "gitlab.com",
    "bitbucket.org",
    "raw.githubusercontent.com",
    "gist.github.com",
)


def _host(url: str) -> str:
    from urllib.parse import urlparse

    u = urlparse(url if "://" in url else "https://" + url)
    return (u.hostname or "").lower()


def _repo_key(url: str) -> str:
    """A repository address without scheme, www., case, trailing slash or .git: the same repository either way."""
    u = (url or "").strip().lower()
    for p in ("https://", "http://", "git+https://"):
        u = u.removeprefix(p)
    return u.removeprefix("www.").rstrip("/").removesuffix(".git").rstrip("/")


def match_source(mode: str, repo_url: str, site_url: str, org="default") -> dict | None:
    """The enabled saved source a New scan address belongs to: the same repository URL, or the same website host.
    Several websites on one host (the demo's before and after) match by the longest path prefix; a tie matches none."""
    from urllib.parse import urlparse

    if mode == "repo" and repo_url:
        key = _repo_key(repo_url)
        hits = [
            s
            for s in storage.list_sources(org)
            if s["kind"] == "repo"
            and s["enabled"]
            and _repo_key(s["target"]) == key
            and not s["settings"].get("branch")  # an address says nothing about a branch
        ]
        return hits[0] if len(hits) == 1 else None
    if mode == "website" and site_url:
        host = _host(site_url).removeprefix("www.")
        hits = [
            s
            for s in storage.list_sources(org)
            if s["kind"] == "website" and s["enabled"] and _host(s["target"]).removeprefix("www.") == host
        ]
        if len(hits) > 1:
            path = urlparse(site_url).path or "/"
            pre = [
                (len(urlparse(s["target"]).path or "/"), s)
                for s in hits
                if path.startswith(urlparse(s["target"]).path or "/")
            ]
            best = max((n for n, _ in pre), default=None)
            hits = [s for n, s in pre if n == best]
        return hits[0] if len(hits) == 1 else None
    return None


def website_url_error(url: str, ours: bool = False) -> str | None:
    """ours: for My organisation, where an Admin can allow an internal website (inside.py). Field error for the Website box (US-1.3, WS-01, AC-01): repository links, malformed or unsafe addresses."""
    if _host(url) in CODE_HOSTS:
        return "This looks like a code repository link. Choose 'Code repository' and paste it in the repository box, or enter the website address here."
    from ..scanners.website import INSIDE, inside_a_network, prepare_url

    try:
        from .. import inside

        if inside_a_network(prepare_url(url)) and not (ours and inside.for_website(prepare_url(url))):
            return INSIDE  # said in the form: a scan would start and then fail
    except ValueError as e:
        return str(e)
    return None


def website_settings(form) -> tuple[dict, dict]:
    """Approved website settings from a form: page limit (capped), consent journeys, optional notice URL."""
    from ..scanners.website import limits, prepare_url

    lim, errors, out = limits(), {}, {}
    if form.get("scan_mode"):
        out["scan_mode"] = form["scan_mode"]  # page and time limits come from the mode (modes.py)
    raw = (form.get("page_limit") or "").strip()  # an explicit page limit overrides the preset
    if raw:
        if not raw.isdigit() or not 1 <= int(raw) <= lim["page_cap"]:
            errors["page_limit"] = f"Choose between 1 and {lim['page_cap']} pages"
        else:
            out["page_limit"] = int(raw)
    out["accept_journey"] = form.get("accept_journey") in ("on", "1", "true")
    if "preferences_journey" in form:
        out["preferences_journey"] = form.get("preferences_journey") in ("on", "1", "true")
    else:
        out["preferences_journey"] = form.get("skip_preferences") not in ("on", "1", "true")
    nu = (form.get("notice_url") or "").strip()
    if nu:
        try:
            out["notice_url"] = prepare_url(nu)
        except ValueError as e:
            errors["notice_url"] = str(e)
    ex = [x.strip() for x in (form.get("exclude_paths") or "").split(",") if x.strip()]
    if any(not x.startswith("/") or safe_path(x) != x for x in ex):
        errors["exclude_paths"] = "Paths start with /, separated by commas"
    elif ex:
        out["exclude_paths"] = ex[:20]
    return out, errors


def repo_url_error(url: str) -> str | None:
    """Only links to a repository at github.com or gitlab.com are accepted here (US-1.3)."""
    service, server = repositories.by_address(url)
    if not service or not service.path.fullmatch(connections.repository_of(url, server)):
        return (
            "This is not a link to a GitHub repository or a GitLab project. Use the form https://github.com/owner/repo, "
            "or choose 'Website' to scan a website."
        )
    return None
