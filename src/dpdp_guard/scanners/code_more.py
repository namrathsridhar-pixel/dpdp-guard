"""Stage C of feat/more-checks, code: what one file says about message templates, cloud files and error reports from
the browser, and the "please check" or "could not confirm" each leads to. Never Failed, never Passed.

CODE-SEC-010: an SMS, e-mail, WhatsApp or push message carries a private detail (Aadhaar, PAN, an account, health ...).
CODE-SEC-011: a queue, topic or stream in a cloud file is not encrypted.
CODE-XB-001: a cloud file keeps data in a region outside India (s.16).
CODE-TP-003: error reports or session replays from the browser can carry personal data.

Names, places and settings only: never a template's text, a placeholder's value or a key."""

from __future__ import annotations

import json
import re

import yaml

from .syntax import SEND, split_ident

TEMPLATE_EXT = {
    ".hbs",
    ".handlebars",
    ".mustache",
    ".ejs",
    ".mjml",
    ".j2",
    ".jinja",
    ".jinja2",
    ".njk",
    ".liquid",
    ".twig",
    ".tmpl",
    ".tpl",
}
CHANNEL_WORDS = {
    "sms": "SMS",
    "email": "e-mail",
    "emails": "e-mail",
    "mail": "e-mail",
    "mails": "e-mail",
    "mailer": "e-mail",
    "mailers": "e-mail",
    "whatsapp": "WhatsApp",
    "wa": "WhatsApp",
    "push": "push",
    "notification": "push",
    "notifications": "push",
    "fcm": "push",
}
_NOT_A_MESSAGE_PATH = {"locale", "locales", "i18n", "l10n", "lang", "langs", "translations", "test", "tests"}
# {{ name }}, {{{ name }}}, ${name}, {name}, %(name)s, <%= name %>, {{1}}
PLACEHOLDER = re.compile(
    r"\{\{\{?\s*([A-Za-z_][\w.]*+)[^}]*\}?\}\}|\$\{\s*([A-Za-z_][\w.]*+)[^}]*\}|(?<![{$\w])\{\s*([A-Za-z_][\w.]*+)(?:[!:][^}]*)?\}(?!\})|"
    r"%\(([A-Za-z_]\w*)\)[sd]|<%[=-]?\s*([A-Za-z_][\w.]*+)[^%]*%>|\{\{\s*(\d+)\s*\}\}"
)
MASKED = re.compile(r"mask|last_?4|last_?four|ending|partial|redact|hidden|slice\(\s*-4|\[-4:\]|xxxx", re.I)
PRIVATE = {
    *("AADHAAR", "PAN", "PASSPORT", "VOTER_ID", "DRIVING_LICENSE", "GOV_ID", "BANK", "CARD", "UPI", "HEALTH"),
    *("BIOMETRIC", "CREDENTIAL", "DOB", "CASTE", "RELIGION", "INCOME", "PREGNANCY", "MENTAL_HEALTH"),
}
# In a message, these whole names say what treatment a person gets (never parts: "product_condition" is not health)
_HEALTH_IN_MESSAGE = {
    *("condition", "medicine", "medicine_name", "medicines", "medication", "medications", "drug_name", "symptoms"),
    *("treatment", "therapy", "dosage", "test_name", "lab_test", "report_result"),
}
_ASKED_CODE = re.compile(r"otp|one_?time|code|pin\b", re.I)  # the code the person asked for is the message itself
_TEMPLATE_NAME = re.compile(r"^\s*(?:export\s+)?(?:const\s+|let\s+|var\s+|final\s+|static\s+)*([A-Za-z_]\w*)\s*[:=]")


def _channel(words) -> str | None:
    return next((CHANNEL_WORDS[w] for w in words if w in CHANNEL_WORDS), None)


def _private(text: str, classify) -> tuple[list, list, bool]:
    """(private types, their placeholder names, whether only numbered placeholders were found) in a piece of text."""
    kinds, names, numbered, named = [], [], False, False
    for m in PLACEHOLDER.finditer(text):
        if m.group(6):
            numbered = True
            continue
        name = next(g for g in m.groups()[:5] if g)
        named = True
        last = name.split(".")[-1]
        kind = classify(last) or ("HEALTH" if last.lower() in _HEALTH_IN_MESSAGE else None)
        if kind not in PRIVATE or MASKED.search(m.group(0)) or (kind == "CREDENTIAL" and _ASKED_CODE.search(last)):
            continue
        kinds.append(kind)
        names.append(last)
    return sorted(set(kinds)), sorted(set(names))[:5], numbered and not named


# Forms that message tools use in a database: ##name##, [[name]], %name%
_IN_TOOLS = re.compile(r"##([A-Za-z_]\w*)##|\[\[\s*([A-Za-z_][\w.]*)\s*\]\]|%([A-Za-z_]\w*)%")


def in_a_database(values: list[str], classify) -> dict:
    """Message templates among the values of a column: {"count", "kinds", "names"} of those that put a private detail
    into the message, or {}. Told by the placeholders in the text, not by the name of the table. Only types and the names
    of fields come back, never a text."""
    count, kinds, names = 0, set(), set()
    for v in values:
        if not re.search(r"[{#\[%<$]", v):
            continue
        ks, ns, _ = _private(_IN_TOOLS.sub(lambda m: "{{" + next(g for g in m.groups() if g) + "}}", v), classify)
        count += bool(ks)
        kinds |= set(ks)
        names |= {n for n in ns if re.fullmatch(r"[A-Za-z][A-Za-z_]{1,40}\d{0,2}", n)}
    return {"count": count, "kinds": sorted(kinds), "names": sorted(names)[:5]} if count else {}


def templates(rel: str, lines: list[str], suffix: str, is_code: bool, classify) -> dict:
    """Message templates in one file: template files under a channel's folder, strings passed to a send call, and
    constants named after a channel (SMS_TEMPLATES)."""
    words = [
        w
        for part in rel.lower().split("/")[:-1] + [rel.rsplit("/", 1)[-1].rsplit(".", 1)[0]]
        for w in split_ident(part)
    ]
    out: dict = {"templates": [], "numbered": []}
    if _NOT_A_MESSAGE_PATH & set(words):
        return out
    channel = _channel(words)
    if channel and (suffix in TEMPLATE_EXT or suffix in (".txt", ".html", ".htm", ".json", ".md", ".yml", ".yaml")):
        text = "\n".join(lines)
        kinds, names, numbered = _private(text, classify)
        first = next((i for i, ln in enumerate(lines, 1) if PLACEHOLDER.search(ln)), 1)
        if kinds:
            out["templates"].append({"line": first, "channel": channel, "kinds": kinds, "names": names})
        elif numbered:
            out["numbered"].append(rel)
        out["read"] = 1
        return out
    if not is_code:
        return out
    block, depth = None, 0
    for i, ln in enumerate(lines, 1):
        m = _TEMPLATE_NAME.match(ln)
        if depth <= 0 and m:
            ch = _channel(split_ident(m.group(1)))
            block = ch if ch and re.search(r"template|message|msg|text|body|copy", m.group(1), re.I) else None
            depth = 0
        depth += ln.count("{") + ln.count("[") + ln.count("(") - ln.count("}") - ln.count("]") - ln.count(")")
        sent = SEND.search(ln)
        ch = block or (_channel(split_ident(sent.group(0).replace(".", "_"))) or "message" if sent else None)
        if not ch:
            continue
        out["read"] = out.get("read", 0) + 1
        kinds, names, _ = _private(ln, classify)
        if kinds:
            out["templates"].append({"line": i, "channel": ch, "kinds": kinds, "names": names})
        if depth <= 0:
            block = None
    return out


# ---------------------------------------------------------------- cloud files
INDIA = {
    *("ap-south-1", "ap-south-2", "asia-south1", "asia-south2", "centralindia", "southindia", "westindia"),
    *("jioindiawest", "jioindiacentral", "ap-mumbai-1", "ap-hyderabad-1", "in-mum-1", "in-del-1"),
}
_TF_BLOCK = re.compile(r'^[ \t]*(resource|provider|variable)[ \t]+"([^"]+)"(?:\s+"([^"]+)")?\s*\{', re.M)
_TF_ATTR = re.compile(r"^[ \t]*(\w+)[ \t]*=[ \t]*(\S.*?)[ \t]*$", re.M)


def _block(text: str, start: int) -> str:
    """The body of an HCL block whose opening brace is just before start."""
    depth, i = 1, start
    while i < len(text) and depth:
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        i += 1
    return text[start : i - 1]


def _attrs(body: str) -> dict:
    return {k: v.strip().strip('"') for k, v in _TF_ATTR.findall(body)}


def _region_place(value: str) -> str:
    return re.sub(r"\s+", "", value).lower()


class _Loader(yaml.SafeLoader):
    """CloudFormation YAML: !Ref, !Sub and the other short forms read as plain values."""


_Loader.add_multi_constructor("!", lambda loader, suffix, node: None)


def cloud(rel: str, lines: list[str], suffix: str) -> dict:
    """Queues, topics and streams with their encryption, and data regions, in Terraform, CloudFormation and
    serverless files."""
    text = "\n".join(lines)
    out: dict = {"queues": [], "regions": [], "unresolved": [], "vars": {}}
    line_of = lambda pos: text.count("\n", 0, pos) + 1  # noqa: E731
    if suffix in (".tf", ".tfvars", ".hcl"):
        for m in _TF_BLOCK.finditer(text):
            kind, a, b = m.group(1), m.group(2), m.group(3)
            body = _block(text, m.end())
            at = _attrs(body)
            where = line_of(m.start())
            if kind == "variable" and "default" in at:
                out["vars"][a] = at["default"]
            elif kind == "provider":
                reg = at.get("region") or at.get("location")
                if reg:
                    _region(out, f"{a} provider", reg, where)
            elif kind == "resource":
                name = f"{a}.{b}"
                if a == "aws_sqs_queue":
                    on = "kms_master_key_id" in at or at.get("sqs_managed_sse_enabled") == "true"
                    off = at.get("sqs_managed_sse_enabled") == "false" and not on
                    out["queues"].append(
                        {"what": name, "line": where, "state": "on" if on else "off" if off else "default"}
                    )
                elif a == "aws_sns_topic":
                    out["queues"].append(
                        {"what": name, "line": where, "state": "on" if "kms_master_key_id" in at else "off"}
                    )
                elif a == "aws_kinesis_stream":
                    out["queues"].append(
                        {"what": name, "line": where, "state": "on" if at.get("encryption_type") == "KMS" else "off"}
                    )
                elif a == "aws_msk_cluster" and re.search(r"client_broker\s*=\s*\"(PLAINTEXT|TLS_PLAINTEXT)\"", body):
                    out["queues"].append({"what": name, "line": where, "state": "off"})
                reg = at.get("location") if a.startswith(("google_", "azurerm_")) else None
                reg = reg or (at.get("region") if a.startswith("google_") else None)
                if reg:
                    _region(out, name, reg, where)
        for k, v in re.findall(
            r'^\s*(\w*region\w*|location)\s*=\s*"([^"]+)"', text if suffix == ".tfvars" else "", re.M
        ):
            out["vars"][k] = v
        return out
    if suffix in (".yml", ".yaml", ".json") and ("AWS::" in text or "provider:" in text):
        try:
            doc = json.loads(text) if suffix == ".json" else yaml.load(text, Loader=_Loader)  # noqa: S506
        except Exception:
            return out
        if not isinstance(doc, dict):
            return out
        prov = doc.get("provider") if isinstance(doc.get("provider"), dict) else None
        if prov and doc.get("service") and isinstance(prov.get("region"), str):  # serverless.yml
            m = re.search(r"^\s+region:", text, re.M)
            _region(out, "provider", prov["region"], line_of(m.start()) if m else 1)
        res = doc.get("Resources") or (
            (doc.get("resources") or {}).get("Resources") if isinstance(doc.get("resources"), dict) else None
        )
        for name, r in (res or {}).items() if isinstance(res, dict) else ():
            if not isinstance(r, dict):
                continue
            props = r.get("Properties") or {}
            props = props if isinstance(props, dict) else {}
            m = re.search(rf"^\s+{re.escape(name)}:", text, re.M)
            where = line_of(m.start()) if m else 1
            kind = r.get("Type")
            if kind == "AWS::SQS::Queue":
                on = "KmsMasterKeyId" in props or props.get("SqsManagedSseEnabled") is True
                off = props.get("SqsManagedSseEnabled") is False and not on
                out["queues"].append(
                    {"what": name, "line": where, "state": "on" if on else "off" if off else "default"}
                )
            elif kind == "AWS::SNS::Topic":
                out["queues"].append(
                    {"what": name, "line": where, "state": "on" if "KmsMasterKeyId" in props else "off"}
                )
            elif kind == "AWS::Kinesis::Stream":
                out["queues"].append(
                    {"what": name, "line": where, "state": "on" if "StreamEncryption" in props else "off"}
                )
    return out


def _region(out: dict, what: str, value: str, line: int) -> None:
    value = value.strip().strip('"')
    if value.startswith("var.") or value.startswith("${"):
        out["unresolved"].append({"what": what, "var": value.strip("${}"), "line": line})
    else:
        out["regions"].append({"what": what, "region": value, "line": line})


# ---------------------------------------------------------------- error reports from the browser
_INIT = re.compile(r"\b(Sentry|datadogRum|DD_RUM|LogRocket)\.init\s*\(")
BROWSER_EXT = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".vue", ".svelte", ".html", ".htm"}


def _args(text: str, start: int) -> str:
    depth, i = 1, start
    while i < len(text) and depth:
        depth += {"(": 1, ")": -1}.get(text[i], 0)
        i += 1
    return text[start : i - 1]


def browser_reports(rel: str, lines: list[str], suffix: str) -> list[dict]:
    """Sentry, Datadog RUM and LogRocket set up in browser code, and whether they can send personal data."""
    if suffix not in BROWSER_EXT:
        return []
    text = "\n".join(lines)
    out = []
    for m in _INIT.finditer(text):
        tool = {"Sentry": "Sentry", "LogRocket": "LogRocket"}.get(m.group(1), "Datadog RUM")
        args = _args(text, m.end())
        line = text.count("\n", 0, m.start()) + 1
        opts = args.split(",", 1)[1] if tool == "LogRocket" and "," in args else ("" if tool == "LogRocket" else args)
        literal = opts.strip().startswith("{")
        why = None
        if tool == "Sentry":
            if not literal:
                out.append({"tool": tool, "line": line, "state": "could", "why": "its settings come from elsewhere"})
                continue
            if re.search(r"sendDefaultPii\s*:\s*true", opts):
                why = "sendDefaultPii is on, so IP addresses, cookies and user details go with each report"
            elif re.search(r"(maskAllText|maskAllInputs|blockAllMedia)\s*:\s*false", opts):
                why = "session replay records text, inputs or media unmasked"
        elif tool == "Datadog RUM":
            if not literal:
                out.append({"tool": tool, "line": line, "state": "could", "why": "its settings come from elsewhere"})
                continue
            if re.search(r"defaultPrivacyLevel\s*:\s*['\"]allow['\"]", opts):
                why = "session replay records everything on screen (defaultPrivacyLevel 'allow')"
        else:
            if opts.strip() and not literal:
                out.append({"tool": tool, "line": line, "state": "could", "why": "its settings come from elsewhere"})
                continue
            if not (re.search(r"inputSanitizer\s*:\s*true", opts) and re.search(r"textSanitizer\s*:\s*true", opts)):
                why = "session recording keeps what people type and see unless inputSanitizer and textSanitizer are on"
        out.append({"tool": tool, "line": line, "state": "hit" if why else "ok", "why": why or ""})
    return out


def facts(rel: str, lines: list[str], suffix: str, is_code: bool, classify) -> dict:
    """Everything stage C needs from one file."""
    out = {}
    t = templates(rel, lines, suffix, is_code, classify)
    if t.get("templates") or t.get("numbered") or t.get("read"):
        out["templates"] = t
    if suffix in (".tf", ".tfvars", ".hcl", ".yml", ".yaml", ".json"):
        c = cloud(rel, lines, suffix)
        if any(c.values()):
            out["cloud"] = c
    b = browser_reports(rel, lines, suffix)
    if b:
        out["browser"] = b
    return out


# ---------------------------------------------------------------- decisions over the whole repository
SAY_CANNOT = "Reading code cannot prove what is sent or stored: a person confirms."
SAY_NONE = "This is not proof that there is none: a person confirms."


def decide(per_file: list[tuple[str, dict]]) -> dict:
    """{rule: {hits, could_not_confirm, checked, said}} from the facts of every file (rel, facts)."""
    out = {
        r: {"hits": [], "could_not_confirm": [], "checked": 0}
        for r in ("CODE-SEC-010", "CODE-SEC-011", "CODE-XB-001", "CODE-TP-003")
    }
    tf_vars = {k: v for _, f in per_file for k, v in (f.get("cloud") or {}).get("vars", {}).items()}
    for rel, f in per_file:
        t = f.get("templates") or {}
        x = out["CODE-SEC-010"]
        x["checked"] += t.get("read", 0)
        x["could_not_confirm"] += t.get("numbered", [])
        for tp in t.get("templates", ()):
            x["hits"].append(
                {
                    "file": rel,
                    "line": tp["line"],
                    "what": tp["channel"],
                    "categories": tp["kinds"],
                    "snippet": f"{'An' if tp['channel'] in ('SMS', 'e-mail') else 'A'} {tp['channel']} message carries "
                    + ", ".join(k.replace("_", " ").lower() for k in tp["kinds"])
                    + f" ({', '.join(tp['names'])}). Please check that the message needs it; send a masked part "
                    "(the last four digits) or a link to sign in instead.",
                    "weak": True,
                    "reason": SAY_CANNOT,
                }
            )
        c = f.get("cloud") or {}
        x = out["CODE-SEC-011"]
        for q in c.get("queues", ()):
            x["checked"] += 1
            if q["state"] == "default":
                x["could_not_confirm"].append(q["what"])
            elif q["state"] == "off":
                x["hits"].append(
                    {
                        "file": rel,
                        "line": q["line"],
                        "what": q["what"],
                        "snippet": f"{q['what']} is not encrypted at rest. Please check whether messages on it carry "
                        "personal data, and turn encryption on (a KMS key or the service's own).",
                        "weak": True,
                        "reason": SAY_CANNOT,
                    }
                )
        x = out["CODE-XB-001"]
        for g in c.get("regions", ()):
            x["checked"] += 1
            if _region_place(g["region"]) == "global":  # a service without a place of its own
                x["could_not_confirm"].append(g["what"])
            elif _region_place(g["region"]) not in INDIA:
                x["hits"].append(_abroad(rel, g["line"], f"{g['what']}: {g['region']}"))
        for u in c.get("unresolved", ()):
            x["checked"] += 1
            name = u["var"].split(".", 1)[-1]
            if name in tf_vars:
                if _region_place(tf_vars[name]) not in INDIA:
                    x["hits"].append(_abroad(rel, u["line"], f"{u['what']}: {tf_vars[name]}"))
            else:
                x["could_not_confirm"].append(u["var"])
        x = out["CODE-TP-003"]
        for b in f.get("browser", ()):
            x["checked"] += 1
            if b["state"] == "could":
                x["could_not_confirm"].append(rel)
            elif b["state"] == "hit":
                x["hits"].append(
                    {
                        "file": rel,
                        "line": b["line"],
                        "what": b["tool"],
                        "snippet": f"{b['tool']} in the browser: {b['why']}. Please check what it sends and to which "
                        "country, and mask it before it leaves the browser.",
                        "weak": True,
                        "reason": SAY_CANNOT,
                    }
                )
    said = {
        "CODE-SEC-010": (
            "message template was read and none carries a private detail",
            "No SMS, e-mail, WhatsApp or push template was seen",
        ),
        "CODE-SEC-011": (
            "queue, topic or stream in cloud files is encrypted",
            "No queue, topic or stream was seen in a cloud file",
        ),
        "CODE-XB-001": ("region setting in cloud files is in India", "No data region was seen in a cloud file"),
        "CODE-TP-003": (
            "browser error-report or replay setup keeps personal data out",
            "No error reporting from the browser was seen",
        ),
    }
    for rid, x in out.items():
        could = sorted(set(x["could_not_confirm"]))
        x["could_not_confirm"] = could
        some, none = said[rid]
        ok = max(0, x["checked"] - len(could) - len(x["hits"]))
        head = f"{none}." if not x["checked"] and not could else f"{ok} {some}" + ("" if ok == 1 else " (count)") + "."
        head = head.replace(" (count)", "")
        tail = f" Could not confirm {len(could)}: {', '.join(could[:5])}." if could else ""
        x["said"] = head + tail + " " + (SAY_CANNOT if x["checked"] or could else SAY_NONE)
    return out


def _abroad(rel: str, line: int, what: str) -> dict:
    return {
        "file": rel,
        "line": line,
        "what": what,
        "snippet": f"{what} keeps data outside India. Please check that personal data may go there (s.16), that your "
        "notice says so, and that the country is not one the Government has restricted.",
        "weak": True,
        "reason": SAY_CANNOT,
    }
