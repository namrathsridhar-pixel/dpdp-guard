"""The places of a code result: a line in a file, listed once, however many checks noticed it. What the law expects but the
scan did not find has no line: it is one checklist, never ten separate places."""

from __future__ import annotations

import re

from . import places

LEAD = ["CODE-SEC-003", "CODE-SEC-001", "CODE-SEC-002", "CODE-SEC-004", "CODE-TP-002", "CODE-CHD-002", "CODE-CHD-001"]
LANG = {
    "py": "python",
    "js": "js",
    "jsx": "js",
    "mjs": "js",
    "cjs": "js",
    "ts": "js",
    "tsx": "js",
    "java": "java",
    "go": "go",
}


def _article(noun: str) -> str:
    return f"{'an' if noun[:1].lower() in 'aeio' and not noun.startswith('UPI') else 'a'} {noun}"


def _what(cats, types) -> str:
    """A name, a phone number and an Aadhaar number."""
    nouns = [
        places.words()["nouns"].get(c, [((types.get(c) or {}).get("label") or c.replace("_", " ")).lower()])[0]
        for c in cats
    ]
    return places._join(_article(n) for n in dict.fromkeys(nouns)) if nouns else ""


def _is_password(e: dict) -> bool:
    here = next((x["text"] for x in e.get("code") or [] if x["n"] == e.get("line")), "")
    return bool(re.search(r"(?i)pass|pwd", (e.get("snippet") or "") + here))


def _title(f: dict, types) -> str:
    rid, e = f["rule_id"], f.get("evidence") or {}
    what = _what(e.get("categories") or [], types)
    what = what[:1].upper() + what[1:]
    if rid == "CODE-SEC-001":
        return f"{what or 'An ID number'} is written in the code"
    if rid == "CODE-SEC-002":
        many = len(e.get("categories") or []) > 1
        return (
            f"{what} {'go' if many else 'goes'} into a log" if what else "A whole record about a person goes into a log"
        )
    if rid == "CODE-SEC-003":
        return "A password is written here" if _is_password(e) else "A secret key is written here"
    if rid == "CODE-SEC-004":
        return (
            "A weak hash is used on a password"
            if "password" in (e.get("snippet") or "")
            else "A weak hash is used on personal data"
        )
    if rid == "CODE-TP-002":
        if "Sentry" in (e.get("snippet") or ""):
            return "Error reports send details about users to Sentry"
        return f"{what or 'Data about a person'} {'go' if len(e.get('categories') or []) > 1 else 'goes'} to an outside service"
    from .findings import words

    return (words()["rules"].get(rid) or {}).get("gap") or f.get("title") or rid


def _merge(fs: list[dict]) -> dict:
    """The facts of all findings on one line, put together: the types, names and lines of code."""
    out: dict = {}
    for f in fs:
        for k, v in (f.get("evidence") or {}).items():
            if k in ("categories", "names"):
                out[k] = list(dict.fromkeys([*out.get(k, []), *v]))
            elif k not in out:
                out[k] = v
    return out


def build(report: dict) -> dict:
    from . import datatypes

    repo = (report.get("inventory") or {}).get("repo") or {}
    own = (report.get("meta") or {}).get("own_types") or {}
    types = datatypes.categories([{"key": k, "name": v} for k, v in own.items()])
    found: dict[tuple, list] = {}
    for f in report.get("findings") or []:
        e = f.get("evidence") or {}
        if (
            not f["rule_id"].startswith("CODE-")
            or f.get("severity") == "INFO"
            or (e.get("file") or "(").startswith("(")
        ):
            continue
        found.setdefault((e["file"], e.get("line") or 0), []).append(f)
    rank = lambda rid: LEAD.index(rid) if rid in LEAD else len(LEAD)
    out = []
    for (file, line), fs in found.items():
        fs.sort(key=lambda f: (f.get("confidence") != "Confirmed", rank(f["rule_id"])))
        lead = fs[0]
        same = [f for f in fs if f["rule_id"] == lead["rule_id"]]
        facts = _merge(fs)
        merged = {**lead, "evidence": {**lead["evidence"], "categories": _merge(same).get("categories", [])}}
        titles = [_title(merged, types), *(_title(f, types) for f in fs if f["rule_id"] != lead["rule_id"])]
        said = list(dict.fromkeys(titles))
        cats = facts.get("categories") or []
        out.append(
            {
                "key": f"{file}:{line}" if line else file,
                "group": file,
                "name": str(line) if line else "",
                "status": "fix" if lead.get("confidence") == "Confirmed" else "check",
                "title": said[0],
                "also": said[1:],
                "what": places._labels(cats, types),
                "types": cats,
                "rules": list(dict.fromkeys(f["rule_id"] for f in fs)),
                "lead": lead["rule_id"],
                "severity": min((f.get("severity", "INFO") for f in fs), key=places.SEVERITY.index),
                "findings": fs,
                "facts": facts,
                "found": _sure(lead),
                "line_fix": line_fix(lead["rule_id"], file, line, facts),
            }
        )
    out.sort(
        key=lambda p: (
            p["status"] != "fix",
            places.SEVERITY.index(p["severity"]),
            rank(p["lead"]),
            p["group"],
            int(p["name"] or 0),
        )
    )
    fix = sum(p["status"] == "fix" for p in out)
    return {
        "kind": "code",
        "places": out,
        "fix": fix,
        "check": len(out) - fix,
        "undeclared": places.undeclared(report),
        "people": None,
        "map": _data_map(report, repo, types),
        "owners": repo.get("owners") or {},
    }


def _sure(f: dict) -> dict:
    e, rid = f.get("evidence") or {}, f["rule_id"]
    if f.get("confidence") == "Confirmed":
        text = {
            "CODE-SEC-001": "The number has the right length and passes its check. We keep only its last digits.",
            "CODE-SEC-003": "The text has the form of a real secret, not of an example. We keep nothing of it.",
            "CODE-SEC-004": "The call and the value are on this line.",
        }.get(rid, "The code itself shows it.")
        return {"level": "Sure", "text": text}
    text = {
        "CODE-SEC-002": "The line writes these fields to a log. We cannot see whether your log tool hides them.",
        "CODE-TP-002": "The line sends these fields away. We cannot see whether they are hidden first, or what your contract says.",
        "CODE-SEC-003": "It looks like a real password. Only you know whether it is in use.",
    }.get(rid, "This is a sign, not proof. Someone who knows this code should look.")
    if e.get("reason") and rid not in ("CODE-SEC-003",):
        text = e["reason"]
    return {"level": "Not sure", "text": text}


# ---------------------------------------------------------------- a fix for exactly this line
def line_fix(rid: str, file: str, line: int, facts: dict) -> dict | None:
    """{"before", "after"}: the line as we show it, and how it could be. Only where the new line is certain to be safe."""
    lang = LANG.get(file.rpartition(".")[2].lower(), "")
    code = next((x["text"] for x in facts.get("code") or [] if x["n"] == line), "").strip()
    if not code or (not lang and rid != "CODE-SEC-003"):
        return None
    here = next(
        (p["text"].removesuffix("()") for p in reversed(facts.get("path") or []) if p["kind"] == "function"), ""
    )
    done = re.sub(r"(?<=[a-z])(?=[A-Z])|_", " ", here).lower().strip() or "done"
    after = None
    if (
        rid == "CODE-SEC-002"
        and (call := facts.get("call"))
        and code.startswith((call, "await " + call))
        and code.rstrip(";").endswith(")")
    ):
        after = {
            "python": f'{call}("{done}, id=%s", record_id)',
            "js": f'{call}("{done}", {{ id: record.id }});',
            "java": f'{call}("{done}, id={{}}", record.getId());',
            "go": f'{call}("{done}, id=%v", record.ID)',
        }[lang]
        if call.startswith("print") and lang == "python":
            after = f'log.info("{done}, id=%s", record_id)'
    elif rid == "CODE-SEC-003" and (
        m := re.match(
            r"((?:export\s+)?(?:const|let|var|final|String|static|private|public|\s)*)([A-Za-z_][\w.]*)(\s*(?::\s*\w+)?\s*)=(?!=)",
            code,
        )
    ):
        name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|[.\-]", "_", m[2]).upper()
        after = {
            "python": f'{m[2]} = os.environ["{name}"]',
            "js": f"{m[1]}{m[2]} = process.env.{name};",
            "java": f'{m[1]}{m[2]} = System.getenv("{name}");',
        }.get(lang)
        after = after or (f'{m[2]} := os.Getenv("{name}")' if lang == "go" else None)
    elif rid == "CODE-SEC-004" and "password" in str([*(facts.get("names") or []), facts.get("snippet")]).lower():
        after = {
            "python": "hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt())",
            "js": "const hashed = await bcrypt.hash(password, 12);",
            "java": "String hashed = new BCryptPasswordEncoder().encode(password);",
            "go": "hashed, err := bcrypt.GenerateFromPassword([]byte(password), 12)",
        }[lang]
    return {"before": code, "after": after} if after else None


# ---------------------------------------------------------------- which data is where, and who gets it
def _data_map(report, repo, types) -> dict:
    to: dict[str, dict] = {}
    outside: dict[str, set] = {}
    for f in repo.get("flows") or []:
        c = f.get("category")
        if c:
            to.setdefault(c, {}).setdefault(f["sink"], []).append(f)
        if f["sink"] == "third-party":
            outside.setdefault(_company(f.get("call") or "", repo), set()).add(c or "")
    kinds = []
    for p in repo.get("pii_fields") or []:
        key = next((k for k, v in types.items() if v.get("label") == p.get("label")), p.get("category"))
        goes = to.get(key) or to.get(p.get("category")) or {}
        kinds.append(
            {
                "what": (types.get(key) or {}).get("label") or p.get("label") or p.get("category"),
                "uses": p.get("occurrences") or 0,
                "names": (p.get("fields") or [])[:6],
                "files": (p.get("files") or [])[:6],
                "log": len(goes.get("log", [])),
                "storage": len(goes.get("storage", [])),
                "outside": sorted({_company(f.get("call") or "", repo) for f in goes.get("third-party", [])}),
            }
        )
    label = lambda c: (types.get(c) or {}).get("label") or c
    companies = [
        {
            "name": s["name"],
            "kind": s.get("kind") or "",
            "tracking": bool(s.get("tracking")),
            "where": s.get("manifest") or "",
            "data": sorted(label(c) for c in outside.pop(s["name"], set()) if c),
        }
        for s in repo.get("sdks") or []
    ]
    companies += [
        {
            "name": n,
            "kind": "called in the code",
            "tracking": False,
            "where": "",
            "data": sorted(label(c) for c in cs if c),
        }
        for n, cs in sorted(outside.items())
    ]
    return {
        "kinds": sorted(kinds, key=lambda k: (-len(k["outside"]), -k["log"], -k["uses"])),
        "companies": companies,
        "tables": [],
    }


GENERIC = {
    "analytics",
    "tracking",
    "track",
    "client",
    "google",
    "react",
    "node",
    "browser",
    "server",
    "post",
    "requests",
    "core",
}


def _company(call: str, repo) -> str:
    """The company behind a call, only when its own name is in the call. A wrong name is worse than none: "analytics.track"
    can be any of ten companies."""
    own = lambda text: {w for w in re.split(r"[^a-z0-9]+", text.lower()) if len(w) > 3} - GENERIC
    named = {s["name"] for s in repo.get("sdks") or [] if own(call) & own(f"{s.get('name')} {s.get('match')}")}
    return named.pop() if len(named) == 1 else f"Not known ({call})"


def checklist(summary: dict, report: dict) -> list[dict]:
    """What the law expects in the code: found, not found, or not checked. One line for each, never a separate gap."""
    items = {i["rule_id"]: i for i in summary["items"]}
    states = {r: c.get("outcome") for r, c in (report.get("checks") or {}).items()}
    out = []
    for rid, text in places.words()["expected"]:
        i = items.get(rid)
        if i and i["found"]:
            status, says = "check", "Found. Please confirm that it works"
        elif i:
            status, says = (
                "fix" if i["state"] == "fix" else "check",
                "Not found in this code" if "Not proven" not in i["gap"] else "A sign of it, not proof",
            )
        elif rid in summary["good_by"]:
            status, says = "ok", "Found"
        elif states.get(rid) in (None, "Not Applicable"):
            continue
        else:
            status, says = "", "Could not be checked"
        out.append({"rule_id": rid, "text": text, "status": status, "says": says, "open": bool(i)})
    return out
