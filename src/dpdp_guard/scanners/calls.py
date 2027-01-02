"""Which addresses a program calls, and which it answers. With both, two repositories of one product find each other: the web
app calls /api/signup, and the API answers it (linked.py).

Only the shape of an address is kept: method and path, with {} for every part that is not a plain word. No query, no value. A
call that is built in a way this cannot read is left out: then a person says which system answers."""

from __future__ import annotations

import re

READ = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".vue", ".svelte", ".py"}
MOST = 300
_TEXT = r"""(?P<before>[\w.$]+\s*\+\s*)?[fF]?(?P<q>["'`])(?P<url>[^"'`\n]{1,300})(?P=q)(?P<after>\s*\+)?"""
_VERBS = "get|post|put|patch|delete"
_FETCH = re.compile(rf"(?<![\w.$])(?:window\.)?fetch\(\s*{_TEXT}(?P<rest>[^;]{{0,200}})", re.S)
# axios.post(...), this.http.get<User>(...), apiClient.delete(...), requests.post(...)
_CLIENT = re.compile(
    rf"(?<![\w$])(?:axios|\$axios|(?:this\.)?\$?http|requests|httpx|ky|superagent|\$|jQuery|(?:this\.)?\w*(?:[aA]pi|[cC]lient))"
    rf"\.(?P<verb>{_VERBS})(?:<[^<>()]{{0,80}}>)?\(\s*{_TEXT}"
)
_OPTIONS = re.compile(
    rf"(?<![\w$])(?:axios|\$\.ajax|jQuery\.ajax)\(\s*\{{(?P<in>[^;]{{0,400}}?)\burl\s*:\s*{_TEXT}", re.S
)
_METHOD = re.compile(rf"""\b(?:method|type)\s*:\s*["'`]({_VERBS})["'`]""", re.I)
_LOCAL = re.compile(r"^(?:localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\])$", re.I)
_WORD = re.compile(r"^[A-Za-z][A-Za-z_.-]{0,40}$")
_VERSION = re.compile(r"^v\d{1,2}$", re.I)
# words that stand before the real address, and words that nearly every API answers
BEFORE = {"api", "rest", "public", "internal", "backend", "gateway"}
COMMON = BEFORE | {
    *("login", "logout", "signin", "signout", "auth", "token", "refresh", "session", "sessions", "health", "healthz", "status"),
    *("ping", "version", "config", "settings", "search", "upload", "uploads", "files", "file", "me", "user", "users", "list"),
    *("account", "accounts", "profile", "data", "items", "index", "home", "admin", "test", "info", "events", "metrics", "graphql"),
}  # fmt: skip


def shape(url: str) -> tuple[str, str]:
    """(host, path). The host is "" for an address of the same site, of this computer, and for one that is set elsewhere
    (`${API}/signup`). Path: "/api/orders/{}"."""
    url, host = url.strip(), ""
    url = re.sub(r"^\$?\{[^{}]*\}", "", url)  # the base address, written as a variable
    if m := re.match(r"(?:https?:)?//([^/?#]*)", url, re.I):
        name = m.group(1).rsplit("@", 1)[-1]
        host = "" if "{" in name or _LOCAL.match(name.split(":")[0]) else name.split(":")[0].lower()
        url = url[m.end() :]
    path = re.split(r"[?#]", url, maxsplit=1)[0]
    return host, normal(path)


def normal(path: str) -> str:
    """A path with {} for each part that is a variable, a number or anything but a plain word: ":id", "<int:id>", "[id]"."""
    path = re.sub(r"\$?\{[^{}]*\}|<[^<>]*>|\[[^\[\]]*\]|\((?:[^()]|\([^()]*\))*\)", "{}", path)
    parts = [p for p in path.split("/") if p and p != "$"]
    return "/" + "/".join(p if _WORD.match(p) or _VERSION.match(p) else "{}" for p in parts)


def found(text: str, suffix: str) -> list[dict]:
    """The calls in one file: [{"method", "path", "host", "line"}]. text: without its comments."""
    if suffix.lower() not in READ:
        return []
    out = []

    def add(m, method):
        url = m.group("url")
        if m.group("before") and not url.startswith("/"):
            return
        if not m.group("before") and not re.match(r"/|https?://|\$?\{", url):
            return  # "users", "Content-Type": no address
        host, path = shape(url + ("{}" if m.group("after") and url.endswith("/") else ""))
        if path != "/":
            out.append(
                {"method": method.upper(), "path": path, "host": host, "line": text.count("\n", 0, m.start()) + 1}
            )

    for m in _FETCH.finditer(text):
        verb = _METHOD.search(m.group("rest").split("fetch(")[0])
        add(m, verb.group(1) if verb else "get" if re.match(r"\s*\)", m.group("rest")) else "any")
    for m in _CLIENT.finditer(text):
        add(m, m.group("verb"))
    for m in _OPTIONS.finditer(text):
        verb = _METHOD.search(text[m.start() : m.end() + 200])
        add(m, verb.group(1) if verb else "any")
    return out


def answers(route: dict, call: dict) -> bool:
    """Whether this route answers this call: the same words in the same places. One side may have more in front, but only
    words such as "api" and "v1", because a server often adds them in another file."""
    if "ANY" not in (route["method"], call["method"]) and route["method"] != call["method"]:
        return False
    a, b = (x["path"].strip("/").split("/") for x in (route, call))
    short, long = sorted((a, b), key=len)
    more = len(long) - len(short)
    if any(w.lower() not in BEFORE and not _VERSION.match(w) for w in long[:more]):
        return False
    pairs = list(zip(short, long[more:], strict=True))
    return all(x == y for x, y in pairs) and any(x != "{}" for x, _ in pairs)


def special(path: str) -> bool:
    """Whether an address has a word that not every API has. "/login" and "/users/{}" say nothing about which API it is."""
    return any(
        w not in ("", "{}") and w.lower() not in COMMON and not _VERSION.match(w) for w in path.strip("/").split("/")
    )


def kept(routes: list[dict], asked: list[dict], stores: bool) -> dict:
    """What a scan keeps: {"routes", "calls", "stores"}. A call to an address that this code answers itself is no call to
    another system. A call to a named server says nothing for sure about our own systems, and its address may hold anything:
    it is not kept. stores: this code has tables of its own."""
    mine, seen = [], set()
    for r in routes:
        x = {"method": verb if (verb := str(r.get("method") or "").upper()) in VERBS else "ANY", "path": normal(str(r.get("path") or ""))}  # fmt: skip
        if x["path"] != "/" and (key := (x["method"], x["path"])) not in seen:
            seen.add(key)
            mine.append({**x, "at": f"{r.get('file', '')}:{r.get('line') or 0}"})
    out = {}
    for c in asked:
        if not c["host"] and not any(answers(r, c) for r in mine):
            out.setdefault((c["method"], c["path"]), {k: c[k] for k in ("method", "path", "file", "line") if k in c})
    return {"routes": mine[:MOST], "calls": list(out.values())[:MOST], "stores": stores}


VERBS = {"GET", "POST", "PUT", "PATCH", "DELETE"}
