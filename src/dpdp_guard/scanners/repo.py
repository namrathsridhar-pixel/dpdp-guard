"""Repository scanner (FR-2): clone, Gitleaks, PII dictionary, pattern checks -> signals."""

import base64
import contextlib
import hashlib
import json
import math
import os
import queue
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from contextvars import ContextVar
from functools import lru_cache, partial
from pathlib import Path
from urllib.parse import urlparse

from .. import rulepack
from ..masking import mask_text, mask_value
from ..points import digest
from ..validators import in_code_line
from . import calls, code_more, syntax

SRC_EXT = {
    ".py",
    ".java",
    ".kt",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".vue",
    ".svelte",
    ".ts",
    ".tsx",
    ".go",
    ".rb",
    ".php",
    ".cs",
    ".scala",
    ".swift",
    ".dart",
    ".sql",
    ".yml",
    ".yaml",
    ".properties",
    ".tf",
    ".ini",
    ".toml",
    ".cfg",
    ".config",
    ".tfvars",
    ".hcl",
    ".json",
    ".xml",
    ".gradle",
    ".conf",
    ".env",
}
SKIP_DIRS = {
    ".git",
    "node_modules",
    "dist",
    "build",
    "target",
    ".venv",
    "venv",
    "__pycache__",
    ".next",
    "coverage",
    ".idea",
    ".gradle",
    "bower_components",
    "site-packages",
}
# Data and text files: searched for identifiers as text (stage A1, row 9). Source code is also parsed up to MAX_PARSE.
DATA_EXT = {".csv", ".tsv", ".txt", ".html", ".htm", ".ipynb", ".sh", ".bash", ".ndjson", ".jsonl", ".log"}
DATA_EXT |= code_more.TEMPLATE_EXT  # message templates (Handlebars, Jinja, MJML ...): read as text (stage C)
# Files of the organisation's own that the scan cannot read: they can hold personal data, so they block a pass
UNREADABLE_EXT = {
    ".xlsx", ".xls", ".xlsm", ".ods", ".docx", ".doc", ".pdf", ".sqlite", ".sqlite3", ".db", ".parquet", ".avro",
    ".orc", ".zip", ".gz", ".tgz", ".tar", ".7z", ".rar", ".bak", ".dump", ".mdb", ".accdb",
}  # fmt: skip
MAX_DATA_FILE = 20_000_000  # data and text files are searched up to 20 MB each
MAX_PARSE = 2_000_000  # source code is parsed up to 2 MB each; a larger file is searched as text only
MAX_FILE = MAX_DATA_FILE
DOC_DIRS = {"examples", "example", "samples", "sample", "docs", "doc"}
# A vendor folder is third-party code only with a sign of a package manager; otherwise it is the organisation's own
VENDOR_SIGNS = ("autoload.php", "composer", "modules.txt", "bundle")
SKIP_SUFFIXES = (".min.js", "lock.json")  # minified bundles and lock files: generated, not written
MAX_PER_RULE = 50
MAX_FILES = 20000
MAX_REPO_MB = int(os.environ.get("DPDP_MAX_REPO_MB", "500"))
TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
STRING = re.compile(r"(\"\"\"|\'\'\'|\"|\'|`)(.*?)\1")
INTERP = re.compile(r"\$?\{([^{}]*)\}")

# Test and sample data (owner rule, 20 Dec 2026): matches here are never Confirmed or Failed. They are listed as Needs
# review in their own group and never count in the score: values in tests, mocks, fixtures, examples and docs are
# almost always invented (Library A: 38 "Confirmed" identifiers, all in tests/ and tests/mocks/).
SAMPLE_DIRS = {
    "test",
    "tests",
    "__tests__",
    "spec",
    "testdata",
    "test_data",
    "mocks",
    "mock",
    "__mocks__",
    "fixtures",
    "fixture",
    "examples",
    "example",
    "samples",
    "sample",
    "docs",
    "doc",
}
SAMPLE_DOC_EXT = {".md", ".mdx", ".rst", ".adoc"}
# Folders for tests with another name: src/androidTest/java, src/integrationTest/kotlin (the form of Gradle, so
# src/labTest/Booking.java of a laboratory is none), and modules such as api-test or e2e_tests
_TEST_SOURCES = re.compile(r"(?:^|/)src/(?:[a-z][A-Za-z0-9]*Test|testFixtures)/(?:java|kotlin|resources|res|assets)/")
_TEST_MODULE = re.compile(
    r"(?:api|unit|integration|e2e|end[-_]to[-_]end|functional|acceptance|smoke|regression|contract)[-_]tests?", re.I
)
SAMPLE_NAME = re.compile(r"^(test_.+|.+_test\.[^.]+|.+\.(test|spec)\.[^.]+|conftest\.py)$", re.I)


def is_doc(path: str) -> bool:
    """A path in documentation or examples (not tests): a value or key there needs review, never passes."""
    parts = [p for p in str(path or "").replace("\\", "/").split("/") if p]
    return bool(parts) and (
        any(p.lower() in DOC_DIRS for p in parts[:-1]) or os.path.splitext(parts[-1])[1].lower() in SAMPLE_DOC_EXT
    )


_DOC_WORD = re.compile(r"(?:^|[-_. ])(?:sample|example|docs|openapi|swagger)s?(?:$|[-_. ])", re.I)
_DOC_TAG = re.compile(r"@(?:swagger|openapi|example|apiExample|apiSuccess|apiParam|OA\\)", re.I)
_EXAMPLE_KEY = re.compile(r"""^(\s*)["']?examples?["']?\s*:""", re.I)


EXAMPLE = (
    "It stands in documentation or in an example. Such values are often made up: confirm it, and remove a real one."
)


def in_example(path: str, lines: list[str], at: int) -> bool:
    """Is line "at" an example for a reader: in a file or folder with "sample", "example" or "docs" in its name (api-docs,
    .env.example), under "example:" in the description of an API, or in a comment that documents a call? Such values are
    often made up, so a person decides. Any other comment is code that somebody switched off: a key in it has leaked."""
    if any(_DOC_WORD.search(part) for part in str(path).replace("\\", "/").split("/")):
        return True
    i = at - 1
    if not 0 <= i < len(lines):
        return False
    if re.search(r"""(?m)^\s*["']?(?:openapi|swagger)["']?\s*:""", "\n".join(lines[:40])):
        indent = len(lines[i]) - len(lines[i].lstrip())
        for back in range(i, max(-1, i - 200), -1):
            m = _EXAMPLE_KEY.match(lines[back])
            if m and (back == i or len(m.group(1)) < indent):
                return True
            if lines[back].strip():
                indent = min(indent, len(lines[back]) - len(lines[back].lstrip()))
    if not re.match(r"\s*(?:\*|/\*)", lines[i]):
        return False
    for back in range(i, max(-1, i - 300), -1):  # up to the start of this comment
        if _DOC_TAG.search(lines[back]):
            return True
        if "/*" in lines[back]:
            return False
    return False


# A number written for a reader: the hint of a form field, "e.g. 98...", the example of an API, a file of made-up data. It
# is listed as an example, never counted and never hidden: some developers type their own number there (31 Dec 2026).
_FIELD_HINT = re.compile(
    r"""(?i)(?:placeholder|hint|hint_?text|helper_?text|help_?text|examples?)["']?\s*(?:=>|[:=])\s*[{\[(]*\s*["'`][^"'`]{0,80}$"""
)
_KIND_WORD = r"(?:mobile|phone|contact|aadhaa?r|pan|card|number|no\.?|value|input|format)"
_BEFORE_VALUE = r"""[\s:=,.("'`\-\u2013]*(?:\+?91[\s-]?)?$"""
_SAID_EXAMPLE = re.compile(
    rf"(?i)(?:\be\.?\s?g\b|\bfor (?:example|instance)\b|\bexamples?\b|\bsuch as\b|\blooks? like\b|\b{_KIND_WORD} like\b|\u0909\u0926\u093e\u0939\u0930\u0923)"
    rf"(?:[\s:=,.]+{_KIND_WORD}){{0,2}}{_BEFORE_VALUE}"
)
_CALL_LINK = re.compile(r"(?i)\b(?:tel|callto):\s*([+\d][\d\s()-]{6,20})")
_MADE_UP_FILE = re.compile(
    r"(?i:(?:^|[-_.])(?:mocks?|dummy|fake[-_]?data)(?:[-_.]|$))|(?i:\.stor(?:y|ies)\.)|^(?:mock|dummy)(?=[A-Z])|(?:Mock|Dummy)(?=[A-Z.])"
)


def shown_as_example(path: str, line: str, value: str) -> str:
    """Why a number is there for a reader and not about a person, or "". Only the words right before the number, the
    kind of link it stands in and the name of the file count: "example" elsewhere in the line says nothing."""
    at = line.find(value)
    before = line[max(0, at - 160) : at] if at >= 0 else ""
    if _FIELD_HINT.search(before):
        return "It is the hint or the example of a form field or an API. If it is a real person's number, replace it."
    if _SAID_EXAMPLE.search(before):
        return "The text calls it an example. If it is a real person's number, replace it."
    digits = re.sub(r"\D", "", value)[-10:]
    if any(re.sub(r"\D", "", m.group(1)).endswith(digits) for m in _CALL_LINK.finditer(line) if digits):
        return "Visitors can call it from the page, so it is probably the organisation's own number."
    if _MADE_UP_FILE.search(str(path).replace("\\", "/").rpartition("/")[2]):
        return "The name of the file says that its data is made up. If it is a real person's number, replace it."
    return ""


def skip_dir(path: str, name: str) -> bool:
    """Folders not read: dependencies, build output and caches. vendor only when a package manager made it."""
    if name in SKIP_DIRS:
        return True
    return name == "vendor" and any(os.path.exists(os.path.join(path, s)) for s in VENDOR_SIGNS)


def is_sample(path: str) -> bool:
    """A path inside the repository (forward slashes) that holds tests, mocks, fixtures, examples or docs."""
    parts = [p for p in str(path or "").replace("\\", "/").split("/") if p]
    if not parts or parts[0].startswith("("):  # "(codebase)", "(API routes)": not a file
        return False
    name = parts[-1]
    return (
        any(p.lower() in SAMPLE_DIRS or _TEST_MODULE.fullmatch(p) for p in parts[:-1])
        or bool(_TEST_SOURCES.search("/".join(parts)))
        or bool(SAMPLE_NAME.match(name))
        or os.path.splitext(name)[1].lower() in SAMPLE_DOC_EXT
    )


# Library or SDK versus service (owner rule, 20 Dec 2026). A library has no route framework of its own; consent
# records, rights requests and deletion belong to the services that use it, so those checks do not apply to it.
LIBRARY_NA = ("CODE-CON-", "CODE-DPR-", "CODE-RET-001")
ROUTE_FRAMEWORK = re.compile(
    r"@frappe\.whitelist\b|@(api_view|action)\b|\bAPIRouter\(|\bBlueprint\(|\burlpatterns\s*=|"
    # an application object or a server start, under any variable name (stage A1, row 2)
    r"\b(FastAPI|Flask|Quart|Sanic|Starlette|Litestar)\s*\(|@\w+\.(get|post|put|patch|delete|route|api_route)\s*\(|"
    r"\bexpress\s*\(\s*\)|@Controller\s*\(|@(RestController|SpringBootApplication)\b|"
    r"\bRoute::(get|post|put|patch|delete|any|match|resource|apiResource)\b|"
    r"\b(gin\.Default|gin\.New|echo\.New|fiber\.New|chi\.NewRouter|mux\.NewRouter)\s*\(|\bhttp\.(HandleFunc|ListenAndServe)\b|"
    r"\b(uvicorn|gunicorn)\.run\s*\(|\bcreateServer\s*\("
)
# Files that only a running service has (stage A1, row 2): their presence means "service", whatever else is there
SERVICE_FILES = (
    "Dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    "compose.yml",
    "compose.yaml",
    "Procfile",
    "manage.py",
    "wsgi.py",
    "asgi.py",
    "serverless.yml",
    "app.yaml",
    "routes/web.php",
    "routes/api.php",
    "config/routes.rb",
)
# A package manifest that by itself says "this is a library", not just "this can be installed"
LIBRARY_MANIFEST = ("gemspec", "nuspec", "Cargo.toml", "composer.json")
CLIENT_NAME = re.compile(
    r"(^|[-_.])(sdk|client|clients|bindings|lib|api[-_]?client)([-_.]|$)|"
    r"[-_](python|py|node|nodejs|js|ts|go|golang|php|ruby|rb|java|kotlin|dotnet|net|rust|swift)$|"
    r"^(py|node|go|php|ruby|java)[-_]",
    re.I,
)


def _manifest(root: Path) -> tuple[str | None, str | None]:
    """(manifest file, package name) when the repository publishes a package; (None, None) otherwise."""

    def read(name):
        try:
            return (root / name).read_text(encoding="utf-8", errors="ignore")[:200_000]
        except OSError:
            return None

    if (t := read("setup.py")) is not None:
        m = re.search(r"""\bname\s*=\s*['"]([\w.-]+)['"]""", t)
        return "setup.py", m.group(1) if m else None
    if (t := read("pyproject.toml")) and re.search(r"^\[(project|tool\.poetry)\]", t, re.M):
        m = re.search(r"""^name\s*=\s*['"]([\w.-]+)['"]""", t, re.M)
        return "pyproject.toml", m.group(1) if m else None
    if (t := read("setup.cfg")) and re.search(r"^\[metadata\]", t, re.M):
        m = re.search(r"^name\s*=\s*([\w.-]+)", t, re.M)
        return "setup.cfg", m.group(1) if m else None
    if t := read("package.json"):
        try:
            pkg = json.loads(t)
        except ValueError:
            pkg = {}
        if (
            isinstance(pkg, dict)
            and not pkg.get("private")
            and any(k in pkg for k in ("main", "exports", "module", "types"))
        ):
            return "package.json", str(pkg.get("name") or "") or None
    for p in sorted(root.glob("*.gemspec"))[:1] + sorted(root.glob("*.nuspec"))[:1]:
        return p.name, p.stem
    if (t := read("Cargo.toml")) and re.search(r"^\[lib\]", t, re.M):
        m = re.search(r"""^name\s*=\s*['"]([\w.-]+)['"]""", t, re.M)
        return "Cargo.toml", m.group(1) if m else None
    if (t := read("composer.json")) and re.search(r'"type"\s*:\s*"library"', t):
        m = re.search(r'"name"\s*:\s*"([\w./-]+)"', t)
        return "composer.json", m.group(1) if m else None
    return None, None


def repo_kind(root: Path, framework_at: str | None, name_hint: str = "") -> dict:
    """The guess: {'kind': 'service' | 'library' | 'unknown', 'reason': one line, 'reasons': [...], 'sure': bool}.

    A library needs positive signs (a published package with a client or SDK name, or a manifest that says
    "library") and no sign of a service (routes, an application object, a server start, a Dockerfile). When it is not
    sure, the scan treats the repository as a service and runs every check (stage A1, decision 5)."""
    service = [f"Web routes or an application at {framework_at}"] if framework_at else []
    service += [f"{f} found" for f in SERVICE_FILES if (root / f).is_file()]
    if service:
        return {"kind": "service", "reason": service[0], "reasons": service, "sure": True}
    manifest, pkg = _manifest(root)
    names = [n for n in (pkg, name_hint) if n]
    client = next((n for n in names if CLIENT_NAME.search(n.split("/")[-1])), None)
    if not (manifest or client):
        why = "No route framework and no published package found"
        return {"kind": "unknown", "reason": why, "reasons": [why], "sure": False}
    why = ["no route framework in the code"]
    if manifest:
        why.append(f"a package manifest ({manifest}{', ' + pkg if pkg else ''})")
    if client:
        why.append(f"a client or SDK name ({client})")
    sure = bool(manifest and (client or manifest.endswith(LIBRARY_MANIFEST)))
    return {"kind": "library", "reason": "Library or SDK: " + ", ".join(why), "reasons": why, "sure": sure}


# Comment syntax by file type. A control is never proven by a comment, a docstring or a block comment.
_HASH_C = {
    ".py",
    ".rb",
    ".sh",
    ".bash",
    ".yml",
    ".yaml",
    ".conf",
    ".tf",
    ".properties",
    ".env",
    ".toml",
    ".cfg",
    ".ini",
}
_SLASH_C = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".java", ".go", ".cs", ".kt", ".kts", ".scala", ".swift"}
_SLASH_C |= {".dart", ".php", ".tf", ".gradle", ".groovy", ".vue", ".svelte", ".c", ".h", ".cpp", ".rs", ".prisma"}
_DASH_C = {".sql"}
_TAG_C = {".xml", ".html", ".htm", ".vue", ".svelte"}
_SPECIAL = re.compile(r"[\"'`#/*<-]")
_TRIPLE = ('"' * 3, "'" * 3)


def strip_lines(lines: list[str], suffix: str) -> tuple[list[str], list[str]]:
    """(lines without comments, lines without comments or string text), following block comments, docstrings and
    template strings across lines. Line numbers stay the same."""
    suffix = suffix.lower()
    hash_c, slash_c = suffix in _HASH_C or suffix == ".php", suffix in _SLASH_C
    dash_c, tag_c, py = suffix in _DASH_C, suffix in _TAG_C, suffix == ".py"
    state: str | None = None  # an open block comment ("/*", "<!--") or the quote of a string spanning lines
    kept, bare = [], []
    for line in lines:
        nc, br = [], []
        i, n = 0, len(line)
        while i < n:
            if state in ("/*", "<!--"):
                end = "*/" if state == "/*" else "-->"
                j = line.find(end, i)
                if j < 0:
                    break
                state, i = None, j + len(end)
                continue
            if state is not None:  # inside a string that started on an earlier line
                j = line.find(state, i)
                if j < 0:
                    nc.append(line[i:])
                    break
                nc.append(line[i : j + len(state)])
                state, i = None, j + len(state)
                continue
            m = _SPECIAL.search(line, i)
            if not m:
                nc.append(line[i:])
                br.append(line[i:])
                break
            k = m.start()
            nc.append(line[i:k])
            br.append(line[i:k])
            ch, rest = line[k], line[k:]
            if ch == "#" and hash_c and (k == 0 or line[k - 1] in " \t;"):
                break
            if ch == "/" and slash_c and rest.startswith("//"):
                break
            if ch == "-" and dash_c and rest.startswith("--"):
                break
            if ch == "/" and (slash_c or dash_c) and rest.startswith("/*"):
                state, i = "/*", k + 2
                continue
            if ch == "<" and tag_c and rest.startswith("<!--"):
                state, i = "<!--", k + 4
                continue
            if ch in "\"'`":
                q = rest[:3] if py and rest[:3] in _TRIPLE else ch
                if q == ch and ch != "`":  # an ordinary string ends on its own line
                    j = k + 1
                    while j < n and line[j] != ch:
                        j += 2 if line[j] == "\\" else 1
                    nc.append(line[k : j + 1])
                    br.append(" ")
                    i = j + 1
                    continue
                j = line.find(q, k + len(q))
                if j < 0:
                    nc.append(line[k:])
                    state = q
                    break
                nc.append(line[k : j + len(q)])
                br.append(" ")
                i = j + len(q)
                continue
            nc.append(ch)
            br.append(ch)
            i = k + 1
        kept.append("".join(nc))
        bare.append("".join(br))
    return kept, bare


# A setting that switches a control off, and settings whose value says how long logs are kept (Rule 6(1)(e): a year)
_OFF = {
    "masking_crypto": re.compile(r"\b\w*encrypt\w*\s*[:=]\s*(false|no|off|0|disabled|none)\b", re.I),
    "audit_log": re.compile(
        r"\baccess_log\s+(off|/dev/null)\b|\b\w*(audit|access_log)\w*\s*[:=]\s*(false|no|off|0|disabled|none)\b", re.I
    ),
}
_DAYS = re.compile(
    r"\b(retention_in_days|retentionindays|retention_days|log_retention_days|logretentiondays)\b\W?\s*[:=]\s*(\d+)",
    re.I,
)
_HISTORY = re.compile(r"max_?history\b\W{0,40}?(\d+)", re.I)
_ROTATE = re.compile(r"^\s*rotate\s+(\d+)\b", re.I)
_ROTATE_ANY = re.compile(r"^[ \t]*rotate[ \t]+\d", re.I | re.M)
_PERIOD = re.compile(r"^[ \t]*(daily|weekly|monthly|yearly)[ \t]*$", re.I | re.M)
_PERIOD_DAYS = {"daily": 1, "weekly": 7, "monthly": 30, "yearly": 365}


def _setting(key: str, line: str, text: str) -> dict | None:
    """What a line says about a control's value: {'off': True}, {'days': n}, or {'days': None} when the number has
    no readable unit. None when it says nothing."""
    if key in _OFF and _OFF[key].search(line):
        return {"off": True}
    if key != "log_retention":
        return None
    if m := _DAYS.search(line):
        n = int(m.group(2))
        return {"days": n if n else 100_000}  # 0 means "never expire" in CloudWatch and Terraform
    if m := _ROTATE.search(line):
        periods = {p.lower() for p in _PERIOD.findall(text)}
        unit = _PERIOD_DAYS[periods.pop()] if len(periods) == 1 else None
        return {"days": int(m.group(1)) * unit if unit else None}
    if m := _HISTORY.search(line):
        return {"days": int(m.group(1)), "assumed": "one file a day"}
    return {"days": None}


# Digits in Indian scripts read as 0-9 (same length, so places stay right): Devanagari to Malayalam
_INDIAN_DIGITS = {
    base + d: str(d) for base in (0x966, 0x9E6, 0xA66, 0xAE6, 0xB66, 0xBE6, 0xC66, 0xCE6, 0xD66) for d in range(10)
}
# An identity word glued to its number ("AADHAAR#1234...", "uid-1234...") is no reference number
_ID_GLUE = re.compile(r"(?i)\b(aadhaar|aadhar|adhaar|uid|uidai|aadhaar_?no)([#:\-_/])(?=\d)")


def _prep_identifiers(text: str) -> str:
    text = text.translate(_INDIAN_DIGITS)
    return _ID_GLUE.sub(lambda m: m.group(1) + " ", text)


# Numbers that only look like a person's identifier in code (A1, row 7). About one random 12-digit number in ten passes
# the Aadhaar checksum, so it needs a word nearby; a 10-digit number needs a phone word.
_AADHAAR_WORD = re.compile(r"aadhaa?r|adhaar|aadhar|\buid\b|uid_|_uid\b|uidai|आधार", re.I)
_PHONE_WORD = re.compile(r"phone|mobile|\bmob\b|mob_|cell|contact|whatsapp|\btel\b|msisdn|\bph\b", re.I)
_LANDLINE = re.compile(r"(?<![\d+])\+91[ -]?[1-9]\d{4}[ -]?\d{5}(?!\d)")  # valid, but not in the mobile ranges
_ORG_CONTACT = re.compile(
    r"support|helpline|help_line|help_desk|helpdesk|customer_?care|\bcare\b|toll_?free|hotline|reception|enquir|"
    r"sales|contact_?us|call_?cent|head_?office|\bhq\b|\boffice\b|office_?(?:phone|mobile|tel|number)|"
    r"(?:company|business|org|organi[sz]ation|shop|store)_?(?:phone|mobile|tel|whatsapp|contact|number)|"
    r"(?:whatsapp|phone|contact|mobile)_?(?:business|company|support)",
    re.I,
)
# WHATSAPP_NUMBER = ... in the settings: usually the number that customers use, but the code does not say so
_SETTING_NUMBER = re.compile(
    r"(?:^|[\s{,;(.\"'])(?:[A-Z]+_)*?(?:WHATSAPP|CONTACT|PHONE)(?:_(?:NUMBER|NO|NUM|PHONE|MOBILE))?[\"']?\s*[:=]"
)
OWN_NUMBER = (
    "It is a setting of the app, so it may be the organisation's own number that customers use. If it belongs to a "
    "person, keep it out of the code."
)
_ARN = re.compile(r"arn:aws[\w-]*:[\w-]*:[\w-]*:$", re.I)
# Published test card numbers (payment providers' documentation): never a real card
TEST_CARDS = {
    "4242424242424242", "4000056655665556", "5555555555554444", "2223003122003222", "5200828282828210",
    "5105105105105100", "378282246310005", "371449635398431", "6011111111111117", "6011000990139424",
    "3056930009020004", "36227206271667", "3566002020360505", "6200000000000005", "4000000000000002",
    "4000000000009995", "4000000000000077", "4000002500003155", "4111111111111111", "4012888888881881",
    "5431111111111111", "5123456789012346", "4005550000000001", "5267318187975449", "4012001037141112",
    "4005519200000004", "4009348888881881", "4012000033330026", "4012000077777777", "4217651111111119",
}  # fmt: skip
_TEST_WORD = re.compile(r"\btest|sandbox|dummy", re.I)


_WRITTEN_AS = re.compile(
    r"""([A-Za-z_$][\w$.-]{0,79})["'`\]]*\s*(?::\s*[A-Za-z_][\w<>|\[\] ]{0,40}?\s*)?(?:(=>|:=|[:=])|(\())\s*[({\[]*\s*[brfu]?["'`]?[+()\d\s-]*$"""
)


def written_as(line: str, value: str) -> str:
    """The name that a value is given to in a line of code: "SUPPORT_PHONE", or "dial()" for a call. "" when it has none.
    A name that is itself a number is not told: it could be a value."""
    at = line.find(value)
    m = _WRITTEN_AS.search(line[max(0, at - 200) : at]) if at >= 0 else None
    if not m or re.search(r"\d{5}", m[1]):
        return ""
    return m[1].strip(".-") + ("()" if m[3] else "")


def _identifier_doubt(cat: str, val: str, text: str, context: str) -> str | None:
    """'skip' when a match is not a person's identifier at all, a sentence when it needs review, None when it is
    proven. text: the line; context: the line plus words that name the column (a CSV header)."""
    pos = text.find(val)
    before = text[max(0, pos - 80) : pos] if pos >= 0 else ""
    digits = re.sub(r"\D", "", val)
    if cat == "PAN" and len(val) >= 4 and val[3].upper() != "P":
        return "skip"  # the 4th letter of a PAN says who holds it; only P is a person (C company, F firm, T trust ...)
    if cat == "CARD" and (digits in TEST_CARDS or _TEST_WORD.search(context)):
        return "skip"
    if _ARN.search(before):
        return "skip"  # a cloud account number inside an ARN
    if cat == "PHONE":
        if _ORG_CONTACT.search(context):
            return "skip"  # the organisation's own support or office line, shown to customers
        if _SETTING_NUMBER.search(before):
            return OWN_NUMBER
        if not _PHONE_WORD.search(context):
            return "A 10-digit number in the code with no word nearby that says it is a person's phone number."
    if cat == "AADHAAR" and not _AADHAAR_WORD.search(context):
        return (
            "A 12-digit number that passes the Aadhaar check, with no word nearby that says it is an Aadhaar number. "
            "About one random number in ten passes this check."
        )
    return None


# Passwords written in code or settings (A1, decision 6a): never Failed, never kept or printed
_PW_ASSIGN = re.compile(
    r"""(?i)(?:^|[\s{,;($@>])["']?([\w.\-]*(?:password|passwd|pwd|db_?pass)[\w.\-]*)["']?\s*(?:=>|[:=])\s*"""
    r"""(?:(["'])((?:\\.|(?!\2)[^\\\n]){1,200})\2|([^\s"']{4,}))"""
)
# What Gitleaks' generic rule can read in a value: a value with any other sign (#, ;, /, !, @ ...) is invisible to it, so
# this scan decides with the same thresholds (feat/code-gaps 1a): 10 characters or more and a Shannon entropy of 3.5
_GITLEAKS_CHARS = re.compile(r"^[\w.=\-]+$")
_OLD_REACH = re.compile(r"""^[^\s"'#;,]{4,}$""")  # what this rule read before: no change for these values
# Names of settings about a password that are not the password itself (a pattern, a field, a page, a rule ...)
_PW_NOT_SECRET = {
    *("pattern", "regex", "regexp", "field", "selector", "input", "label", "title", "hint", "help", "policy", "rules"),
    *("rule", "url", "uri", "docs", "doc", "endpoint", "route", "path", "file", "env", "mask", "placeholder", "column"),
    *("param", "message", "msg", "error", "validation", "validator", "strength", "length", "min", "max", "prompt"),
    *("text", "note", "sql", "query", "id", "aria", "ref", "schema", "anchor", "hash", "hasher", "algo", "cookie"),
    *("header", "color", "colour", "bg", "border", "example", "sample", "dummy", "reset", "forgot", "template", "key"),
}
_PW_NOT_VALUE = re.compile(
    r"://|^[/.#$%{<*~]|\(\?|\\[dws]|\{\d|\[[^\]]*\]|^#?[0-9a-f]{3,8};?$|passw|pwd|example|sample|dummy|test|"
    r"changeme|placeholder|your|todo|xxx",
    re.I,
)
_PW_URL = re.compile(r"\b[a-z][a-z0-9+.\-]*://[^\s:/@'\"]+:([^\s@/'\"]+)@", re.I)
_PW_PLACEHOLDER = re.compile(
    r"(?i)^(changeme|change[-_]?me|password\d?|passw0rd|secret|example|dummy|test(ing)?|redacted|none|null|nil|"
    r"your[-_]?password|yourpassword|mypassword|placeholder|xxx+|\*+|\.+|-+)$|example|your|placeholder|changeme"
)
_CONFIG_EXT = {".yml", ".yaml", ".properties", ".env", ".conf", ".ini", ".toml", ".cfg", ".xml", ".config"}
# Other ways a password is written (fresh cases of feat/code-gaps): WordPress define('DB_PASSWORD', '...'), .NET
# <add key="DbPassword" value="..."/>, and Password=... inside a connection string
_PW_OTHER = (
    re.compile(
        r"""(?i)\bdefine\(\s*['"](\w*(?:password|passwd|pwd|_pass)\w*)['"]\s*,\s*(['"])((?:\\.|(?!\2).){1,200})\2"""
    ),
    re.compile(r"""(?i)\bkey\s*=\s*"([\w.\-:]*(?:password|passwd|pwd)[\w.\-:]*)"\s+value\s*=\s*(")([^"]{1,200})\""""),
    re.compile(
        r"""(?i)(?:server|data source|host|user id|uid|database|initial catalog)\s*=[^;"']*;[^"']*?"""
        r"""\b(password|pwd)\s*=\s*()([^;"'\s]{4,200})"""
    ),
)


def _password_at(line: str, config: bool) -> bool:
    """True when a line writes a real-looking password: not empty, not a placeholder, not read from the environment."""
    return _password_kind(line, config) is not None


_PART = re.compile(
    r"[a-z][a-z0-9_.\-]*|[A-Z][a-z0-9_.\-]*|[A-Z0-9_]+|\d+[a-z]{0,8}"
)  # a word or a number, not a random mix


# The rules for a field of a form (Laravel, VeeValidate): lower-case words, some with a value, split by "|"
_RULE_TEXT = re.compile(r"[a-z_]+(?::[^|]*)?(?:\|[a-z_]+(?::[^|]*)?)+")


def _is_pointer(v: str) -> bool:
    """Is this the place where a secret is kept, such as arn:aws:...:secret/db#1 or projects/7/secrets/db? Told by its
    form, not by a list of products: words and numbers with signs between them. A password that is made of plain words
    in this way looks the same, so a person decides about it."""
    parts = [p for p in re.split(r"[/:;,#=@]+", v) if p]
    return len(parts) >= 2 and bool(re.search(r"[/:]", v)) and all(_PART.fullmatch(p) for p in parts)


_SPOKEN = re.compile(r"[A-Za-z]{2,}\d{0,2}|\d+")  # a word, or a number, as people write them
# "key" as a part of another name: value__has_key="...", get_key("..."), translationKey: the key of a table, not of a door
_LOOKUP = re.compile(
    r"(?i)(?:has|get|set|by|pop|find|sort|group|order|primary|foreign|partition|translation|i18n|label|field|cache|route|locale|json|map|dict|lookup|object|storage|row|column|item)[_-]?keys?\W*$"
)
# These names say that a secret follows, and people do choose secrets made of words: such a find stays proven
_SECRET_NAME = re.compile(
    r"(?i)(api|secret|access|auth|client|encryption|signing|private|license)[_-]?key|secret|token|passw"
)
# The last part of the address of a page, "url_key": "kids-raincoat-2t-blue": every visitor sees it
_PAGE_NAME = re.compile(r"(?i)(?<![a-z0-9_.-])(?:url[_-]?key|slug|permalink)\W*$")
_PAGE_PARTS = re.compile(
    r"(?=(?:.*(?<![a-z0-9])[a-z]{4,}(?![a-z0-9])){2})(?:[a-z]+|\d+(?:x\d+)?[a-z]{0,3})(?:-(?:[a-z]+|\d+(?:x\d+)?[a-z]{0,3}))+"
)
NAME_LIKE = "It is made of words, like a name. If it opens something, change it and take it out of the code."


# Keys that every visitor or every copy of an app gets: they name the app, they do not open it.
_APP_FILES = ("google-services.json", "googleservice-info.plist")  # the settings that Firebase gives to an app
_SITE_KEY = re.compile(r"(?i)captcha\w*[-_. ]?site[-_. ]?key\W*$|turnstile\w*[-_. ]?site[-_. ]?key\W*$")
PUBLIC_KEY = (
    "Every visitor or every copy of the app gets this key, so it is no secret. Check that the provider accepts it only "
    "from your own app or website."
)
_SHORTCUT = re.compile(r"(?i)(?:(?:cmd|command|ctrl|control|shift|alt|option|meta|mod|super|win)\+)+[a-z0-9]{1,12}")


def is_a_secret(file: Path, leak: dict) -> bool:
    """secret_doubt() for a find in a file: is it more than a name? A file that cannot be read again keeps its find."""
    return secret_doubt(_lines_of(file), leak, _is_program(file), str(file)) != "no"


EXPIRED = "This sign-in token has expired, so it opens nothing any more. Take it out, and check how it got here."


def _expired(line: str) -> bool:
    """Do all sign-in tokens (JWT) in this line say themselves that they have ended? Read in memory, never kept."""
    ends = []
    for body in re.findall(r"\beyJ[\w-]+\.(eyJ[\w-]+)\.", line):
        try:
            said = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
            ends.append(float(said["exp"]))
        except (ValueError, KeyError, TypeError):
            return False  # it says nothing about its end: it may still work
    return bool(ends) and max(ends) < time.time() - 86400


def _is_program(file) -> bool:
    """Program code, where a value without quotes is a variable. In settings (.yml, .env, .properties) it is the value."""
    name = Path(file).name.lower()
    suffix = Path(name).suffix
    return suffix in SRC_EXT and suffix not in _CONFIG_EXT | {".json"} and not name.startswith(".env")


def _lines_of(file: Path) -> list[str]:
    try:
        return file.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return []


def secret_doubt(text: list[str], leak: dict, code: bool = False, path: str = "") -> str:
    """ "" for a secret, "no" for a name, a sentence when a person has to look. Gitleaks' rule "generic-api-key" goes by a
    word such as "key" and a value with some variety: "url_key": "mens-grey-denim-jeans-28" passes. A private key needs its
    body. code: a file of program code, where a value without quotes is a variable. The value is looked at in memory and
    never kept. In doubt the find stays."""
    rule, at = leak.get("RuleID"), int(leak.get("StartLine") or 1)
    if rule == "jwt" and 0 < at <= len(text) and _expired(text[at - 1]):
        return EXPIRED
    if rule == "gcp-api-key" and Path(path).name.lower() in _APP_FILES:
        return PUBLIC_KEY
    if rule not in ("generic-api-key", "private-key"):
        return ""
    lines = text[at - 1 : at + 3]
    if not lines:
        return ""
    if rule == "private-key":
        return "" if re.search(r"[A-Za-z0-9+/]{40}", " ".join(lines)) else "no"
    first = str(leak.get("Match") or "").split("REDACTED")[0]  # what stands before the value: one line can hold several
    begin = max(0, lines[0].find(first)) if first else 0
    m = re.compile(r"""[=:>(,]\s*(["'`]?)([^\s"'`,;)]{8,})""").search(lines[0], begin)
    if not m:
        return ""
    if _SITE_KEY.search(lines[0][: m.start() + 1]):
        return PUBLIC_KEY
    if _SHORTCUT.fullmatch(m.group(2)):
        return "no"  # "key": "shift+enter": a key of the keyboard
    if _PAGE_NAME.search(lines[0][: m.start() + 1]) and len(m.group(2)) <= 200 and _PAGE_PARTS.fullmatch(m.group(2)):
        return "no"
    value, parts = m.group(2), [p for p in re.split(r"[-_./:]+", m.group(2)) if p]
    if code and not m.group(1) and re.fullmatch(r"[A-Za-z_$][\w$.]*", value):
        return "no"  # EncryptionKey = organizationKeyB64: a variable
    words = all(_SPOKEN.fullmatch(p) for p in parts) and len({len(p) for p in parts}) > 1
    if words and (len(parts) >= 4 and sum(p.isalpha() for p in parts) >= 3):
        return "no"  # equal groups (abcd-efgh-ijkl) are how generated passwords look
    if words and len(parts) >= 2 and re.search(r"[_-]", value) and not _SECRET_NAME.search(lines[0][: m.start() + 1]):
        return "no" if _LOOKUP.search(lines[0][: m.start() + 1]) else NAME_LIKE
    return ""


def _entropy(v: str) -> float:
    from collections import Counter
    from math import log2

    n = len(v)
    return -sum(c / n * log2(c / n) for c in Counter(v).values()) if n else 0.0


LONG_LINE = 2000  # signs


def _password_kind(line: str, config: bool) -> str | None:
    """ "Confirmed", "Possible" or None for one line. Confirmed only for a value Gitleaks cannot read (it holds #, ; / or
    another sign) that passes the thresholds Gitleaks uses for the same password without the sign; a value Gitleaks can
    read is left to Gitleaks, as before. A comment after a value is never part of it. The value is never kept."""
    if len(line) > LONG_LINE:  # minified code or data in one line: in pieces, or the time grows with its square
        steps = range(0, len(line), LONG_LINE - 400)
        kinds = {_password_kind(line[k : k + LONG_LINE], config) for k in steps}
        return "Confirmed" if "Confirmed" in kinds else "Possible" if "Possible" in kinds else None
    kind = None
    for m in _PW_URL.finditer(line):
        v = m.group(1)
        if not v.startswith(("$", "{", "%", "<")) and not _PW_PLACEHOLDER.search(v):
            kind = "Possible"
    found = [
        (m.group(1), m.group(2), m.group(3) if m.group(2) else (m.group(4) or "").rstrip(",;"))
        for m in _PW_ASSIGN.finditer(line)
    ]
    found += [(m.group(1), m.group(2) or "conn", m.group(3)) for rx in _PW_OTHER for m in rx.finditer(line)]
    for key, quoted, v in found:
        v = v or ""
        if len(v) < 4 or not (quoted or config) or v.startswith(("$", "{", "%", "<", "=", "(", "[")):
            continue
        if re.search(r"environ|getenv|process\.env|ENV\[|\(|\[|\{", v) or _PW_PLACEHOLDER.search(v):
            continue
        if _RULE_TEXT.fullmatch(v) or any(ch.isalpha() and ord(ch) > 0x24F for ch in v):
            continue  # 'required|min:8|confirmed' checks a form; "पासवर्ड" is the label of a field
        old = bool(_OLD_REACH.match(v))
        if not old and (re.search(r"\s", v) or not quoted and not config):
            continue  # words with spaces are a message, not a password
        strict = (
            not set(split_ident(key.replace(".", "_").replace("-", "_"))) & _PW_NOT_SECRET
            and not _PW_NOT_VALUE.search(v)
            and sum(ch.isalnum() for ch in v) >= 6
        )
        if not old and not strict:
            continue
        kind = kind or "Possible"
        blind = not _GITLEAKS_CHARS.match(v)  # Gitleaks cannot read it: decide here, with its thresholds
        if (
            blind
            and strict
            and 10 <= len(v) <= 100  # longer: an encrypted value or a certificate
            and not _is_pointer(v)
            and not re.fullmatch(r"[\w.-]*(?:/[\w.-]+)+", v)  # a path
            and _entropy(v) >= 3.5
            and re.search(r"[A-Za-z]", v)
            and re.search(r"\d", v)
        ):
            return "Confirmed"
    return kind


# Several personal-looking e-mails, UPI IDs or dates of birth in one file (A1, decision 8): one Needs Review, a count
_CONTACT_SKIP_FILE = re.compile(
    r"(^|/)(package\.json|setup\.py|setup\.cfg|pyproject\.toml|composer\.json|[^/]*\.gemspec|licen[cs]e[^/]*|copying[^/]*|"
    r"authors[^/]*|contributors[^/]*|maintainers[^/]*|codeowners|\.mailmap|notice[^/]*|changelog[^/]*|history[^/]*)$",
    re.I,
)
_AUTHOR_LINE = re.compile(
    r"(?i)\b(author|authors|maintainer|copyright|contributor|signed-off-by|co-authored-by)\b|__author__|@author"
)
_DATE = re.compile(
    r"\b(19[3-9]\d|20[0-2]\d)[-/.](0[1-9]|1[0-2])[-/.](0[1-9]|[12]\d|3[01])\b|"
    r"\b(0[1-9]|[12]\d|3[01])[-/.](0[1-9]|1[0-2])[-/.](19[3-9]\d|20[0-2]\d)\b"
)
_BIRTH = re.compile(r"(?i)(dob|birth|born)")


def _contacts(line: str) -> list[str]:
    """Personal-looking e-mail addresses and UPI IDs on a line, and a date when it sits beside one of them or a birth
    word. Values stay in memory for counting only."""
    from ..validators import detect_all

    if len(line) > LONG_LINE:  # a picture written as text has no spaces: the time grows with the square of its length
        steps = range(0, len(line), LONG_LINE - 200)
        return [c for k in steps for c in _contacts(line[k : k + LONG_LINE])]
    found = (
        [
            raw
            for _c, raw, _s, _e, entity, certain in detect_all(line)
            if certain and entity in ("EMAIL_ADDRESS", "IN_UPI")
        ]
        if "@" in line
        else []
    )
    if found or _BIRTH.search(line):
        found += [m.group(0) for m in _DATE.finditer(line)]
    return found


# ---------------------------------------------------------------- proofs of controls: facts read across files
_SQL_TABLE = re.compile(
    r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[`\"\[]?(?:\w+\.)?(\w+)[`\"\]]?\s*\((.*?)\)\s*;", re.I | re.S
)
_SQL_SKIP = re.compile(r"^\s*(constraint|primary|foreign|unique|key|index|check)\b", re.I)
_PRISMA = re.compile(r"^model\s+(\w+)\s*\{(.*?)^\}", re.M | re.S)
_ENTITY = re.compile(
    r"@(?:Entity|Table|Document)\b[^\n]*\n(?:\s*@[^\n]*\n)*\s*(?:export\s+)?(?:public\s+)?(?:abstract\s+)?class\s+(\w+)[^{]*\{(.*?)\n\}",
    re.S,
)
_JAVA_FIELD = re.compile(r"(?:private|protected|public)\s+[\w<>,\[\]\s]+?\s+(\w+)\s*(?:=[^;]*)?;")
_TS_FIELD = re.compile(
    r"^[ \t]*(?:@\w+\([^)]*\)\s*+)*+(?:(?:public|private|readonly)\s++)*+(\w+)[ \t]*[!?]?[ \t]*:[ \t]*[\w<>\[\]| ]+;",
    re.M,
)
_SCHEMA_OBJ = re.compile(
    r"(?:\b(\w+)\s*=\s*new\s+(?:mongoose\.)?Schema\(|sequelize\.define\(\s*['\"](\w+)['\"]\s*,)\s*\{(.*?)\n\s*\}", re.S
)
_OBJ_KEY = re.compile(r"^[ \t]*['\"]?(\w+)['\"]?[ \t]*:", re.M)
_MONGOOSE_MODEL = re.compile(r"model\(\s*['\"](\w+)['\"]\s*,\s*(\w+)")
_WRITES = (
    re.compile(r"\b(\w+)\.objects\.(?:create|get_or_create|update_or_create|bulk_create)\b"),
    re.compile(r"\bprisma\.(\w+)\.(?:create|createMany|upsert|update)\b"),
    re.compile(r"(?:INSERT\s+INTO|UPDATE)\s+[`\"\[]?(\w+)(?=[`\"\]]?\s*(?:\(|SET\b))", re.I),
    re.compile(r"\b(?:session|db\.session)\.add\(\s*(\w+)\s*\("),
    re.compile(r"\b(\w+?)(?:Repository|Repo)\.(?:save|saveAll|insert)\s*\("),
    re.compile(r"\bgetRepository\(\s*(\w+)\s*\)\.(?:save|insert)\b"),
    re.compile(r"\b([A-Z]\w*)\.(?:create|insert|insertMany|bulkCreate|upsert)\s*\("),
    re.compile(r"\b([A-Z]\w*)::(?:create|insert|forceCreate|updateOrCreate|firstOrCreate)\s*\("),  # Eloquent
    re.compile(r"\.(\w+)\.(?:Add|AddAsync|AddRange|AddRangeAsync)\s*\("),  # Entity Framework: _db.Consents.Add(
    re.compile(r"\$wpdb\s*->\s*insert\(\s*\$?(?:wpdb->prefix\s*\.\s*)?['\"]?(\w+)"),  # WordPress
)
_NEW_OBJECT = re.compile(r"\bnew\s+([A-Z]\w*)\s*[({]")
# PHP and C# models (feat/code-gaps 1c): Laravel migrations and Eloquent, Doctrine entities, Entity Framework classes
_LARAVEL_TABLE = re.compile(r"Schema::create\(\s*['\"](\w+)['\"]\s*,\s*function\s*\([^)]*\)\s*\{(.*?)\}\s*\)\s*;", re.S)
_LARAVEL_COLUMN = re.compile(r"\$table\s*->\s*(\w+)\(\s*(?:['\"](\w+)['\"])?")
_ELOQUENT = re.compile(r"class\s+(\w+)\s+extends\s+(?:\\?[\w\\]+\\)?(?:Model|Authenticatable)\b[^{]*\{(.*?)\n\}", re.S)
_FILLABLE = re.compile(r"\$(?:fillable|guarded|casts|hidden)\s*=\s*\[([^\]]*)\]", re.S)
_DOCTRINE = re.compile(r"#\[ORM\\Entity[^\]]*\][\s\S]*?class\s+(\w+)[^{]*\{(.*?)\n\}", re.S)
_PHP_PROP = re.compile(r"(?:private|protected|public)\s+(?:readonly\s+)?\??[\w\\]*\s*\$(\w+)")
_CS_CLASS = re.compile(r"(?:public|internal)\s+(?:sealed\s+|partial\s+)*class\s+(\w++)[^{;]*+\{(.*?)\n\}", re.S)
_CS_PROP = re.compile(r"public\s++(?:(?:virtual|required)\s++)*+[\w<>?\[\], \t]{1,200}?[ \t](\w+)\s*+\{\s*+get;")
_DBSET = re.compile(r"DbSet<(\w+)>\s+(\w+)")
_SCHEDULED = (
    re.compile(r"schedule\.every\([^)]*\)(?:\.\w+(?:\([^)]*\))?)*\.do\(\s*([\w.]+)"),
    re.compile(r"\badd_job\(\s*([\w.]+)"),
    re.compile(r"\badd_periodic_task\([^,]+,\s*([\w.]+)"),
    re.compile(r"['\"]task['\"]\s*:\s*['\"]([\w.]+)['\"]"),
    re.compile(r"\bcron\.schedule\(\s*['\"][^'\"]+['\"]\s*,\s*(?:async\s*)?(?:\(\s*\)\s*=>\s*)?([\w.]+)"),
    re.compile(r"\bnew\s+CronJob\(\s*['\"][^'\"]+['\"]\s*,\s*(?:async\s*)?(?:\(\s*\)\s*=>\s*)?([\w.]+)"),
)
_CRON_FILE = re.compile(
    r"kind:\s*CronJob|^\s*-\s*cron:|^[\d*/,-]+\s+[\d*/,-]+\s+[\d*/,-]+\s+[\d*/,-]+\s+[\d*/,-]+\s", re.M
)
_CRON_COMMAND = re.compile(r"(?:manage\.py|python3?\s+-m|python3?|node|npm\s+run|rake)\s+([\w.:/-]+)")
_AUDIT_REG = re.compile(r"\bauditlog\.register\(\s*(\w+)|@Audited\b[\s\S]{0,200}?class\s+(\w+)")
_DJANGO_URL = re.compile(r"\b(?:re_)?path\(\s*r?['\"]([^'\"]*)['\"]\s*,\s*([\w.]+)")
_ENC_FIELD = re.compile(
    r"@Convert\(\s*converter\s*=\s*\w*(?:Encrypt|Crypt|Cipher)\w*[\s\S]{0,200}?\s(\w+)\s*;|"
    r"encryptedFields\s*:\s*\[([^\]]*)\]|pgp_sym_encrypt\(\s*[:$@]?(\w+)",
    re.I,
)
_COMMAND_FILE = re.compile(r"management/commands/(\w+)\.py$")


def _norm(name: str) -> str:
    """A table or model name for matching across files: ConsentRecord, consent_records and consentRecordRepository
    all become 'consentrecord'."""
    n = re.sub(r"[^a-z0-9]", "", (name or "").lower())
    n = re.sub(r"(repository|repo|model|entity|schema|table)$", "", n)
    return n[:-1] if len(n) > 3 and n.endswith("s") else n


# Logging of every request in one place (an audit middleware, morgan): an export may be logged there (stage B)
ACCESS_MIDDLEWARE = re.compile(
    r"class\s+\w*(Audit|AccessLog|ActivityLog)\w*Middleware|app\.use\(\s*\w*(audit|accessLog|activityLog)\w*|"
    r"['\"][\w.]*(Audit|AccessLog)\w*Middleware['\"]|\bmorgan\(|@app\.(after|before)_request[\s\S]{0,300}?(audit|access_log)",
    re.I,
)


_RECORD_VIEW = re.compile(
    r"^class\s+(\w+)\s*\(([^)]*\b(?:ModelViewSet|ReadOnlyModelViewSet|RetrieveModelMixin|RetrieveAPIView|"
    r"RetrieveUpdateAPIView|RetrieveUpdateDestroyAPIView|RetrieveDestroyAPIView|DetailView|UpdateView|DeleteView)\b[^)]*)\)\s*:",
    re.M,
)
_VIEW_OWNED = re.compile(
    r"def\s+get_queryset[\s\S]*?request\.user|has_object_permission|IsOwner\w*|Owner\w*Permission|"
    r"UserPassesTestMixin|PermissionRequiredMixin|filter_queryset[\s\S]*?request\.user"
)


def _record_views(text: str) -> list[dict]:
    """Class-based views that open one record by its number from the URL, and whether the class ties it to the person."""
    out = []
    starts = list(_RECORD_VIEW.finditer(text))
    for i, m in enumerate(starts):
        body = text[m.end() : starts[i + 1].start() if i + 1 < len(starts) else len(text)]
        body = re.split(r"\n(?=\S)", body, maxsplit=1)[0]  # up to the next top-level statement
        out.append({"name": m.group(1), "owned": bool(_VIEW_OWNED.search(body))})
    return out[:30]


def _file_proof_facts(text: str, path: str) -> dict:
    """Tables (with their fields), writes to tables, scheduled job names, audit registrations, Django routes and
    encrypted fields in one file. text: the file without comments (strings kept: SQL lives in strings)."""
    schemas = []

    def table(name, fields_text, pos, key=_SQL_SKIP):
        fields = []
        for part in re.split(r",\s*\n|\n", fields_text):
            part = part.strip().strip(",")
            if part and not key.match(part):
                m = re.match(r"[`\"\[]?(\w+)", part)
                if m:
                    fields.append(m.group(1))
        if len(fields) >= 2:
            schemas.append({"name": name, "table": None, "fields": fields[:60], "line": text.count("\n", 0, pos) + 1})

    for m in _SQL_TABLE.finditer(text):
        table(m.group(1), m.group(2), m.start())
    for m in _PRISMA.finditer(text):
        table(m.group(1), "\n".join(x for x in m.group(2).splitlines() if not x.strip().startswith("@@")), m.start())
    for m in _ENTITY.finditer(text):
        fields = _JAVA_FIELD.findall(m.group(2)) or _TS_FIELD.findall(m.group(2))
        if len(fields) >= 2:
            schemas.append(
                {"name": m.group(1), "table": None, "fields": fields[:60], "line": text.count("\n", 0, m.start()) + 1}
            )
    models = {v: k for k, v in _MONGOOSE_MODEL.findall(text)}
    for m in _SCHEMA_OBJ.finditer(text):
        name = m.group(2) or models.get(m.group(1) or "", m.group(1) or "")
        fields = _OBJ_KEY.findall(m.group(3))
        if name and len(fields) >= 2:
            schemas.append(
                {"name": name, "table": None, "fields": fields[:60], "line": text.count("\n", 0, m.start()) + 1}
            )
    for m in _LARAVEL_TABLE.finditer(text):
        cols = [c or k for k, c in _LARAVEL_COLUMN.findall(m.group(2)) if c or k in ("id", "timestamps")]
        if len(cols) >= 2:
            schemas.append(
                {
                    "name": m.group(1),
                    "table": m.group(1),
                    "fields": cols[:60],
                    "line": text.count("\n", 0, m.start()) + 1,
                }
            )
    for m in _ELOQUENT.finditer(text):
        fields = [f for g in _FILLABLE.findall(m.group(2)) for f in re.findall(r"['\"](\w+)['\"]", g)]
        if len(fields) >= 2:
            schemas.append(
                {"name": m.group(1), "table": None, "fields": fields[:60], "line": text.count("\n", 0, m.start()) + 1}
            )
    for m in _DOCTRINE.finditer(text):
        fields = _PHP_PROP.findall(m.group(2))
        if len(fields) >= 2:
            schemas.append(
                {"name": m.group(1), "table": None, "fields": fields[:60], "line": text.count("\n", 0, m.start()) + 1}
            )
    if path.endswith(".cs"):
        sets = dict(_DBSET.findall(text))
        for m in _CS_CLASS.finditer(text):
            fields = _CS_PROP.findall(m.group(2))
            if len(fields) >= 2 and "DbContext" not in text[m.start() : m.start() + 200]:
                schemas.append(
                    {
                        "name": m.group(1),
                        "table": sets.get(m.group(1)),
                        "fields": fields[:60],
                        "line": text.count("\n", 0, m.start()) + 1,
                    }
                )
    writes = []  # an INSERT in a .sql file is setup or seed data, not the application writing records
    seed = path.endswith(".sql") or re.search(r"(^|/)(migrations?|seeds?|fixtures?|alembic)/", path)
    for rx in _WRITES if not seed else ():
        for m in rx.finditer(text):
            writes.append([m.group(1), text.count("\n", 0, m.start()) + 1])
    if (".save(" in text or ".SaveChanges" in text or "->persist(" in text) and not seed:
        writes += [[m.group(1), text.count("\n", 0, m.start()) + 1] for m in _NEW_OBJECT.finditer(text)]
    scheduled = [m.group(1).split(".")[-1].replace(".s", "") for rx in _SCHEDULED for m in rx.finditer(text)]
    if _CRON_FILE.search(text):
        scheduled += [re.split(r"[/:]", m.group(1))[-1].rsplit(".", 1)[0] for m in _CRON_COMMAND.finditer(text)]
    command = _COMMAND_FILE.search(path)
    return {
        "schemas": schemas[:50],
        "writes": writes[:200],
        "scheduled": sorted({x.lower() for x in scheduled if x})[:100],
        "audit_reg": [a or b for a, b in _AUDIT_REG.findall(text)][:20],
        "access_mw": bool(ACCESS_MIDDLEWARE.search(text)),
        "central_login": syntax.central_login(path, text),
        "viewsets": _record_views(text) if path.endswith(".py") else [],
        "urls": [[u, h.split(".")[-1]] for u, h in _DJANGO_URL.findall(text)][:200],
        "encrypted": [w for g in _ENC_FIELD.findall(text) for x in g if x for w in re.findall(r"\w+", x)][:50],
        "command": command.group(1) if command else None,
    }


_SQL_TEXT = re.compile(r"\b(select\s.+\sfrom|insert\s+into|update\s+\w+\s+set|create\s+table|alter\s+table)\b", re.I)
_KEY_TEXT = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,63}")


def _names_in_strings(line: str) -> set[str]:
    """Names written inside strings: a dictionary key or column name ("aadhaar_number") and the columns of SQL text.
    A sentence is never a name ("Please enter your email")."""
    out: set[str] = set()
    for m in STRING.finditer(line):
        text = m.group(2)
        if _KEY_TEXT.fullmatch(text):
            out.add(text)
        elif _SQL_TEXT.search(text):
            out.update(TOKEN.findall(text))
    return out


_SCRIPT_OPEN = re.compile(r"<script\b([^>]*)>", re.I)


def _script_part(lines: list[str], suffix: str) -> tuple[str, str] | None:
    """(".js" or ".ts", text) for the <script> parts of a .vue or .svelte file, other lines left blank so line
    numbers stay right; None for other files or when no script is there."""
    if suffix.lower() not in (".vue", ".svelte"):
        return None
    text = "\n".join(lines)
    keep = [" " * len(x) for x in lines]
    lang = ".js"
    found = False
    for m in _SCRIPT_OPEN.finditer(text):
        end = text.find("</script>", m.end())
        end = len(text) if end < 0 else end
        if re.search(r"lang\s*=\s*[\"']ts", m.group(1)):
            lang = ".ts"
        start_line = text.count("\n", 0, m.end())
        body = text[m.end() : end].split("\n")
        for k, part in enumerate(body):
            if start_line + k < len(keep):
                keep[start_line + k] = (" " * (m.end() - text.rfind("\n", 0, m.end()) - 1) if k == 0 else "") + part
        found = True
    return (lang, "\n".join(keep)) if found else None


def code_only(line: str) -> str:
    """Drop string-literal text but keep interpolated expressions ({x}, ${x}) and comments removed."""
    line = re.sub(r"(^|\s)(#|//).*$", "", line)
    return STRING.sub(lambda m: " " + " ".join(INTERP.findall(m.group(2))) + " ", line)


class ScanError(Exception):
    """Messages are selected by code. Never pass Git output through to reports."""

    reasons = {
        "url": "Use an HTTPS repository URL.",
        "host": "An access token goes only to the server it was made for: github.com, gitlab.com, or the server you connected.",
        "branch": "This branch does not exist any more. Choose another one.",
        "moved": "This repository has another address now. Use the new one.",
        "connection": "The access to this repository was refused during the download. Connect again.",
        "git": "Git is unavailable. Install Git on the scanner and restart it.",
        "access": "Repository not found or access denied. Check the URL. For private repositories start a new scan with read access.",
        "token": "The server refused the access token, and the repository is not public. Check that the token has not expired "
        "and has read access to this repository, then start a new scan.",
        "size": f"The checkout exceeds the {MAX_REPO_MB} MB limit. Review DPDP_MAX_REPO_MB on the scanner.",
        "network": "Git could not connect. Check network and proxy access from the scanner.",
        "tls": "Git could not verify the TLS connection. Check the scanner’s trusted certificates.",
        "timeout": "Git download exceeded 180 seconds. Check the scanner connection and retry.",
        "transfer": "Git download was interrupted. Check the connection and retry.",
        "disk": "Not enough temporary disk space on the scanner. Free space and retry.",
        "checkout": "Git could not write the checkout. Check filename compatibility and temporary folder permissions.",
        "download": "Git download failed. Check the repository URL and Git access from the scanner.",
    }

    def __init__(self, code):
        self.reason = self.reasons.get(code, self.reasons["download"])
        super().__init__(self.reason)


def _git_failure(stderr):
    message = stderr.lower()
    for code, markers in (
        ("disk", ("no space left", "not enough space", "disk full")),
        ("tls", ("ssl certificate", "certificate verify", "schannel:", "ssl peer certificate")),
        ("branch", ("remote branch",)),
        (
            "moved",
            ("error: 301", "error: 302", "error: 307", "error: 308", "unable to update url base from redirection"),
        ),
        ("access", ("repository not found", "authentication failed", "could not read username", "403", "401")),
        ("checkout", ("filename too long", "invalid path", "unable to create", "checkout failed", "permission denied")),
        ("network", ("could not resolve", "failed to connect", "could not connect")),
        ("transfer", ("early eof", "http/2 stream", "connection reset", "transfer closed", "unexpected disconnect")),
    ):
        if any(marker in message for marker in markers):
            return code
    return "download"


def history_for(max_files: int | None) -> int:
    """How many commits of history a scan reads, by the mode's file limit (Quick, Standard, In-depth)."""
    if max_files is None:
        return HISTORY_COMMITS
    return 50 if max_files <= 500 else 200 if max_files <= 10_000 else 1000


def deepen(dest: str, commits: int, env: dict, timeout_s: float) -> bool:
    """Fetch up to `commits` commits of history into a shallow clone, from the same repository. Never raises: without
    the history the scan says that old versions could not be confirmed."""
    if commits <= 1 or timeout_s <= 1:
        return False
    try:
        p = subprocess.run(
            ["git", "-C", dest, "fetch", "--quiet", "--no-tags", f"--deepen={commits - 1}", "origin"],
            capture_output=True,
            timeout=timeout_s,
            env=env,
        )
        return p.returncode == 0
    except Exception:
        return False


def _branch_of(dest: str) -> str:
    """The branch that is checked out, or "" (a tag, or no answer)."""
    try:
        cmd = ["git", "-C", dest, "symbolic-ref", "--short", "-q", "HEAD"]
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _git_user(u, access: dict | None) -> str:
    """The name that Git sends with a token, only when the token belongs to exactly this server and port."""
    from ..connectors import repositories

    where = (u.hostname or "").lower() + (f":{u.port}" if u.port not in (None, 443) else "")
    service, server = repositories.by_address(f"https://{where}/")
    user = access["user"] if access else service.git_user if service else ""
    if u.username or u.password or not user or where != (access["server"] if access else server):
        raise ScanError("host")
    return user


def clone(
    url: str,
    token: str | None,
    dest: str,
    timeout_s: float = 180,
    history: int = 0,
    access: dict | None = None,
) -> None:
    """Shallow-clone a repository into dest within timeout_s; the token is used for this call only and never stored.
    Files over 1 MB are left on the server until the checkout needs them (the scan never reads them).
    access: {"server", "user", "branch"} of a connected account. Exactly this branch is downloaded, never another one."""
    from ..connectors import repositories

    url = url.strip()
    u = urlparse(url)
    if u.scheme != "https" or not u.netloc:
        raise ScanError("url")
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    if token:
        # Keep the token out of process arguments and the checkout's remote URL.
        value = base64.b64encode(f"{_git_user(u, access)}:{token}".encode()).decode()
        where = f"http.https://{u.netloc.lower().removesuffix(':443')}/"
        # GitLab sends the short address on to this one, and with a token we follow nobody
        url = url.rstrip("/").removesuffix(".git") + ".git"
        env.update(
            GIT_CONFIG_COUNT="2",
            GIT_CONFIG_KEY_0=where + ".extraHeader",
            GIT_CONFIG_VALUE_0="Authorization: Basic " + value,
            GIT_CONFIG_KEY_1=where + ".followRedirects",  # the token must not travel to another server
            GIT_CONFIG_VALUE_1="false",
        )
    env["GCM_INTERACTIVE"] = "never"
    env["GIT_LFS_SKIP_SMUDGE"] = "1"  # large files kept elsewhere are not fetched
    branch = (access or {}).get("branch") or ""
    if branch and not repositories.branch_ok(branch):
        raise ScanError("branch")
    only = ["--branch", branch, "--single-branch"] if branch else []
    deadline = time.monotonic() + timeout_s
    for attempt in range(2):
        cmd = ["git", "-c", "core.longpaths=true"]
        if attempt:
            cmd += ["-c", "http.version=HTTP/1.1"]
        remaining = min(timeout_s, deadline - time.monotonic())
        if remaining <= 0:
            raise ScanError("timeout")
        try:
            p = subprocess.run(
                [
                    *cmd,
                    "clone",
                    "--depth",
                    "1",
                    *only,
                    "--filter=blob:limit=1m",
                    "--no-tags",
                    "--quiet",
                    url,
                    dest,
                ],
                capture_output=True,
                text=True,
                errors="replace",
                timeout=remaining,
                env=env,
            )
        except FileNotFoundError:
            raise ScanError("git") from None
        except subprocess.TimeoutExpired:
            raise ScanError("timeout") from None
        if not p.returncode:
            if branch and _branch_of(dest) != branch:  # Git also takes a tag with this name: that is not the branch
                raise ScanError("branch")
            # old versions, for passwords deleted from the files (1b): a share of what is left, never the whole scan
            deepen(dest, history, env, min(90.0, (deadline - time.monotonic()) / 2))
            return
        code = _git_failure(p.stderr or "")
        # Retry only if Git cleaned up the failed checkout itself.
        if attempt or code != "transfer" or os.path.exists(dest):
            raise ScanError(code)


def split_ident(tok: str) -> list[str]:
    """Split an identifier into lower-case words (camelCase and snake_case)."""
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", tok)
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", s)
    return [p for p in s.lower().split("_") if p]


class Classifier:
    """Classify identifiers as personal-data fields using the dictionary, with a cache."""

    def __init__(self, pii):
        self.ignore = set(pii.get("ignore", []))
        self.ignore_parts = set(pii.get("ignore_parts", []))
        self.ignore_runs = [r.split("_") for r in pii.get("ignore_runs", [])]  # "income_statement", "good_faith"
        self.terms = []  # (parts, category)
        self.meta = pii["categories"]
        for cat, c in pii["categories"].items():
            for t in c["terms"]:
                self.terms.append((t.split("_"), cat))
        self.terms.sort(key=lambda x: -len("_".join(x[0])))
        # Index candidates without changing longest-term and dictionary tie precedence.
        self.by_first = defaultdict(list)
        for rank, (parts, category) in enumerate(self.terms):
            self.by_first[parts[0]].append((rank, parts, category))
        self.cache = {}

    def classify(self, tok: str):
        """Personal-data category for an identifier, or None."""
        if tok in self.cache:
            return self.cache[tok]
        parts = split_ident(tok)
        joined = "_".join(parts)
        res = None
        if (
            joined not in self.ignore
            and len(parts) <= 6
            and not self.ignore_parts.intersection(parts)
            and not any(parts[i : i + len(r)] == r for r in self.ignore_runs for i in range(len(parts)))
        ):
            best = len(self.terms)
            for i, part in enumerate(parts):
                for rank, term, cat in self.by_first.get(part, ()):
                    if rank >= best:
                        break
                    if parts[i : i + len(term)] == term:
                        best, res = rank, cat
                        break
        self.cache[tok] = res
        return res


def submodules(root: Path) -> int:
    """How many other repositories this one points to. They are never downloaded, and the result says so."""
    try:
        with open(root / ".gitmodules", encoding="utf-8", errors="replace") as f:
            return len(re.findall(r"(?m)^\s*\[submodule\b", f.read(200_000)))
    except OSError:
        return 0


def check_size(root: Path):
    """Raise if the checkout is larger than the configured limit."""
    total = 0
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d != ".git"]
        for fn in fns:
            try:
                total += os.lstat(os.path.join(dp, fn)).st_size
            except OSError:
                pass
            if total > MAX_REPO_MB * 1024 * 1024:
                raise ScanError("size")


PRIORITY = (
    "package.json",
    "requirements",
    "pyproject",
    "settings",
    "config",
    ".env",
    "route",
    "urls",
    "api",
    "controller",
    "view",
    "handler",
    "model",
    "schema",
    "serializer",
    "log",
    "consent",
    "privacy",
    "user",
    "account",
)


def _priority(root: Path, p: Path) -> tuple:
    """Quick mode reads priority code first: manifests and configuration, request handlers, models, logging."""
    rel = p.relative_to(root).as_posix().lower()
    hit = next((i for i, w in enumerate(PRIORITY) if w in rel), len(PRIORITY))
    return (hit, rel.count("/"), rel)


def changed_files(path: str, since: str) -> set[str]:
    """PR mode: files changed between a git ref and HEAD in a local checkout (added, copied, modified, renamed).
    The ref is passed as a single argument; it never reaches a shell."""
    if not re.fullmatch(r"[\w./~^@{}-]{1,200}", since or ""):
        raise ValueError("Use a branch, tag or commit for --changed-since")
    out = subprocess.run(
        ["git", "-C", path, "diff", "--name-only", "--diff-filter=ACMR", f"{since}...HEAD"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if out.returncode:
        raise ValueError("Could not compare with that ref. Fetch it first (for example: git fetch origin main)")
    return {line.strip().replace("\\", "/") for line in out.stdout.splitlines() if line.strip()}


def select_files(root: Path, max_files: int | None, only: set[str] | None = None, skipped: list | None = None):
    """The files a mode reads, plus how many supported files were left out by its file limit. skipped: filled with
    (path, why) for files of the organisation's own that could not be read (too big, or a format not read)."""
    files = list(iter_files(root, skipped))
    if only is not None:  # PR mode: changed files only
        files = [p for p in files if p.relative_to(root).as_posix() in only]
    if not max_files or len(files) <= max_files:
        return files, 0
    files.sort(key=lambda p: _priority(root, p))
    return files[:max_files], len(files) - max_files


def _walk(top: str):
    """os.walk order (a folder's files, then its subfolders in listing order), but each entry's link status and
    size come from the folder listing itself: on Windows that saves two system calls per file."""
    try:
        with os.scandir(top) as it:
            entries = list(it)
    except OSError:
        return
    dirs, files = [], []
    for e in entries:
        try:
            (dirs if e.is_dir() else files).append(e)
        except OSError:
            files.append(e)
    yield top, dirs, files
    for d in dirs:
        # Never follow links out of the scan root (symlinked folders or files are skipped)
        if not skip_dir(d.path, d.name) and not d.is_symlink():
            yield from _walk(d.path)


def iter_files(root: Path, skipped: list | None = None):
    """Yield files to scan: source code, configuration, and data or text files, skipping dependency and build folders,
    symbolic links, minified bundles and lock files. A file of the organisation's own that is over the size limit, or
    in a format the scan cannot read (a spreadsheet, a PDF, a database file), goes to `skipped` instead."""
    n = 0
    for dp, _dirs, entries in _walk(str(root)):
        for e in entries:
            fn = e.name
            if e.is_symlink():
                continue
            p = Path(dp) / fn
            suffix = p.suffix.lower()
            readable = suffix in SRC_EXT or suffix in DATA_EXT or fn.startswith(".env")
            if suffix in UNREADABLE_EXT or (readable and not fn.endswith(SKIP_SUFFIXES)):
                try:
                    size = e.stat(follow_symlinks=False).st_size
                except OSError:
                    continue
                own = skipped is not None and not is_sample(p.relative_to(root).as_posix())
                if suffix in UNREADABLE_EXT:
                    if own:
                        skipped.append((p.relative_to(root).as_posix(), f"a {suffix} file the scan cannot read"))
                    continue
                if size > MAX_DATA_FILE:
                    if own:
                        skipped.append((p.relative_to(root).as_posix(), "over 20 MB"))
                    continue
                n += 1
                if n > MAX_FILES:
                    return
                yield p


def run_gitleaks(root: Path, timeout_s: float = 300):
    """Run Gitleaks with --redact if it is installed; None when it is not or it fails. TimeoutError when it does not
    finish within its share of the scan time: secrets are then Not checked, never passed.

    The repository under test does not decide what is looked for. Its own .gitleaks.toml and "gitleaks:allow" comments
    are read afterwards: what they would have hidden comes back with "excused", and a person decides."""
    if not shutil.which("gitleaks"):
        return None
    end = time.monotonic() + timeout_s
    leaks = _gitleaks(root, None, timeout_s)
    own = root / ".gitleaks.toml"
    if not leaks:
        return leaks
    kept = None
    if own.is_file():
        try:
            left = _gitleaks(root, own, max(1.0, end - time.monotonic()))
            kept = None if left is None else {(x.get("File"), x.get("StartLine")) for x in left}
        except TimeoutError:
            pass  # without this answer every find counts, which is the stricter way
    for x in leaks:
        if kept is not None and (x.get("File"), x.get("StartLine")) not in kept:
            x["excused"] = "the file .gitleaks.toml of this repository leaves it out"
        elif "gitleaks:allow" in _line_of(root / _rel(root, x.get("File", "")), x.get("StartLine")):
            x["excused"] = "a comment in the line (gitleaks:allow) asks to leave it out"
    return leaks


def _line_of(file: Path, n) -> str:
    try:
        return file.read_text(encoding="utf-8", errors="ignore").splitlines()[int(n or 1) - 1]
    except (OSError, IndexError, ValueError):
        return ""


def _gitleaks(root: Path, config: Path | None, timeout_s: float):
    """One run over the files. config: rules of the repository, else the standard rules of Gitleaks."""
    with tempfile.TemporaryDirectory(prefix="dpdp-gitleaks-") as tmp:
        out, rules = Path(tmp) / "out.json", config or Path(tmp) / "standard.toml"
        if config is None:
            rules.write_text("[extend]\nuseDefault = true\n", encoding="utf-8")
        cmd = [
            "gitleaks",
            "detect",
            "--no-git",
            "--no-banner",
            "--redact",
            "--exit-code",
            "0",
            "--ignore-gitleaks-allow",
        ]
        cmd += ["-s", str(root), "-c", str(rules), "-i", tmp, "-r", str(out), "-f", "json"]
        try:
            res = subprocess.run(cmd, capture_output=True, timeout=timeout_s)
            if res.returncode != 0:  # with --exit-code 0, any non-zero exit means the tool itself failed
                return None
            return json.loads(out.read_text(encoding="utf-8") or "[]")
        except subprocess.TimeoutExpired:
            raise TimeoutError from None
        except Exception:
            return None


def _rel(root, f) -> str:
    """A path inside the scanned tree as 'dir/file.py' on every OS: file:line links and reports need forward
    slashes, and an absolute path (which on a laptop holds the user's folder name) must never reach a report.
    Resolving both sides also expands Windows 8.3 short names, which Gitleaks reports for temp folders."""
    p = Path(str(f))
    if not p.is_absolute():
        return str(f).replace("\\", "/")
    try:
        return p.resolve().relative_to(Path(root).resolve()).as_posix()
    except (ValueError, OSError):
        s, r = str(f).replace("\\", "/"), str(root).replace("\\", "/").rstrip("/") + "/"
        return s[len(r) :] if s.lower().startswith(r.lower()) else p.name


@lru_cache(maxsize=65536)
def _location(value):
    if re.search(r"[?#@]|(?:token|password|secret|session)=", value, re.I):
        return "[redacted]"
    parts = re.split(r"([/\\. ])", str(value))
    return mask_text(
        "".join("[redacted]" if re.search(r"[A-Za-z0-9_-]{32,}", p) and not _readable(p) else p for p in parts)
    )


def _readable(name: str) -> bool:
    """Is a long name made of words (PaymentGatewayConfigurationService), or of random signs like a token?"""
    words = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", name)
    letters = [w for w in words if w.isalpha()]
    if not letters or sum(map(len, letters)) / len(letters) < 3.5:
        return False
    short = sum(len(w) < 3 for w in letters) / len(letters)
    changes = len(re.findall(r"[A-Za-z]\d|\d[A-Za-z]", name))
    return short <= 0.4 and changes <= 4


LOG_METHODS = {"debug", "info", "warning", "warn", "error", "exception", "critical", "fatal", "log"}
LOGGER_NAMES = re.compile(r"(^|_)(log|logger|logging|logs)$", re.I)
SANITIZERS = re.compile(
    r"(mask|redact|hash|anonymi[sz]e|pseudonymi[sz]e|sanitiz|sanitis|encrypt|tokeni[sz]e|scrub)", re.I
)


def python_log_findings(source: str, classify) -> tuple[list[tuple[int, list[str]]], bool]:
    """CODE-SEC-002 for Python via the syntax tree: logging or print calls whose arguments reference personal-data
    variables, attributes or f-string fields. Comments and plain string text never count; values passed through a
    masking helper are treated as protected. Returns ([(line, categories)], parsed)."""
    import ast

    try:
        tree = syntax.parse_quietly(source)
    except (SyntaxError, ValueError):
        return [], False
    out = []

    def names(node):
        """Identifiers that reach the call, skipping anything wrapped by a sanitiser."""
        if isinstance(node, ast.Call):
            fn = node.func
            fname = fn.attr if isinstance(fn, ast.Attribute) else (fn.id if isinstance(fn, ast.Name) else "")
            if SANITIZERS.search(fname or ""):
                return []
            return [n for a in [*node.args, *[k.value for k in node.keywords]] for n in names(a)] + (
                names(fn.value) if isinstance(fn, ast.Attribute) else []
            )
        if isinstance(node, ast.Name):
            return [node.id]
        if isinstance(node, ast.Attribute):
            return [node.attr]
        if isinstance(node, ast.Subscript):
            key = node.slice
            return names(node.value) + (
                [key.value] if isinstance(key, ast.Constant) and isinstance(key.value, str) else []
            )
        if isinstance(node, ast.JoinedStr):
            return [n for v in node.values if isinstance(v, ast.FormattedValue) for n in names(v.value)]
        if isinstance(node, ast.FormattedValue):
            return names(node.value)
        if isinstance(node, (ast.BinOp,)):
            return names(node.left) + names(node.right)
        if isinstance(node, (ast.Tuple, ast.List)):
            return [n for e in node.elts for n in names(e)]
        return []  # constants: plain text in a string is never personal data flowing to a log

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        is_log = (
            isinstance(fn, ast.Attribute)
            and fn.attr in LOG_METHODS
            and isinstance(fn.value, (ast.Name, ast.Attribute))
            and LOGGER_NAMES.search(fn.value.id if isinstance(fn.value, ast.Name) else fn.value.attr)
        ) or (isinstance(fn, ast.Name) and fn.id == "print")
        if not is_log:
            continue
        cats = sorted(
            {c for a in [*node.args, *[k.value for k in node.keywords]] for n in names(a) if (c := classify(n))}
        )
        if cats:
            out.append((node.lineno, cats))
    return out, True


# Five kinds of personal data that need extra care (dictionaries/pii_fields.yaml, review: true): a name says what they are,
# never a format, so a check that uses only them asks a person and never fails (feat/more-checks, stage A)
REVIEW_REASON = (
    "Only data that needs extra care (caste, religion, income, pregnancy or mental health) is involved, found by a "
    "name: please check. It is never a failed check by itself."
)
CONTROL_KEYS = ("masking_crypto", "audit_log", "log_retention", "consent_model", "deletion", "age_gate")
# What a control check still needs when only a word was found (stage A1: a word is never proof)
CONTROL_NEEDS = {
    "CODE-SEC-005": "Nothing shows that Aadhaar, PAN or other sensitive fields are encrypted or masked.",
    "CODE-SEC-006": "Nothing shows that each view or change of personal data is written to an audit log.",
    "CODE-SEC-007": "No setting was read that keeps logs for at least one year.",
    "CODE-CON-001": "No consent record with person, purpose, notice version, time and withdrawal was confirmed.",
    "CODE-RET-001": "No job or route was confirmed that deletes a person's data when it is no longer needed.",
    "CODE-CHD-001": "No age check together with a parent's consent was confirmed.",
}
CONTROL_OFF = {"masking_crypto": "Encryption is switched off", "audit_log": "Audit or access logging is switched off"}
ROUTE_DOES = {
    "CODE-CON-002": "withdraws consent",
    "CODE-DPR-001": "returns a person's own data",
    "CODE-DPR-002": "corrects or erases a person's data",
    "CODE-DPR-003": "records a grievance",
    "CODE-DPR-004": "records a nominee",
}


# Languages whose code is read line by line only: logging, third-party and hashing checks cannot pass there (A1, 10.9)
UNPARSED = {
    ".php": "PHP",
    ".rb": "Ruby",
    ".cs": "C#",
    ".kt": "Kotlin",
    ".kts": "Kotlin",
    ".scala": "Scala",
    ".swift": "Swift",
    ".dart": "Dart",
}
FLOW_CHECKS = (
    ("CODE-SEC-002", "logging calls"),
    ("CODE-TP-002", "calls to other companies"),
    ("CODE-SEC-004", "weak hashing"),
)
# Sentry for Python (A1, 10.10): from SDK 3 send_default_pii is gone and data_collection replaces it, with wider defaults
_SENTRY_PIN = re.compile(
    r"sentry[-_]sdk(?:\[[^\]]*\])?[\"']?\s*(?:=\s*[\"'{][^\n]*?)?(===?|>=|~=|\^|~)\s*v?(\d+)", re.I
)
_SENTRY_LOCK = re.compile(r'name\s*=\s*"sentry-sdk"\s*\n\s*version\s*=\s*"(\d+)', re.I)
SENTRY_FILES = (
    "requirements*.txt",
    "pyproject.toml",
    "Pipfile",
    "Pipfile.lock",
    "poetry.lock",
    "setup.py",
    "setup.cfg",
)


def _sentry_major(root: Path) -> int | None:
    """The Sentry Python SDK's major version from the repository's pins, or None when it cannot be known.
    ">=2" could install 3, so only ">=" 3 or more counts; "==", "~=", "^" and lock files give the version."""
    found = set()
    for pattern in SENTRY_FILES:
        for f in [*root.glob(pattern), *root.glob(f"*/{pattern}")][:20]:
            try:
                text = f.read_text(encoding="utf-8", errors="ignore")[:500_000]
            except OSError:
                continue
            for m in _SENTRY_LOCK.finditer(text):
                found.add(int(m.group(1)))
            for m in _SENTRY_PIN.finditer(text):
                major = int(m.group(2))
                if m.group(1) != ">=" or major >= 3:
                    found.add(major)
    return found.pop() if len(found) == 1 else None


PERSON_TABLE = re.compile(
    r"^(user|customer|member|account|profile|patient|student|employee|applicant|candidate|lead|contact|subscriber|"
    r"people|person|client|guest|visitor|borrower|citizen|beneficiary|learner|pupil|child|parent|guardian|voter|"
    r"tenant|resident|passenger|driver|rider|donor|nominee)s?$",
    re.I,
)
CONSENT_FIELDS = {
    "the person": re.compile(r"user|customer|principal|subject|person|member|patient|student|employee|account|profile|learner|"
                             r"client|individual", re.I),
    "the purpose": re.compile(r"purpose", re.I),
    "the notice version": re.compile(r"notice|policy_?version|terms_?version|version", re.I),
    "the time": re.compile(r"(given|granted|consented|created|recorded|accepted|collected|captured)_?(at|on|time|date)|"
                           r"timestamp|^time$|^date$", re.I),
    "the withdrawal": re.compile(r"withdraw|revoke|status|state|active|valid_?until", re.I),
}  # fmt: skip
ROUTE_NEEDS = {  # rule -> (what the handler must do, the facts it needs)
    "CODE-CON-002": ("changes the signed-in person's consent record", ("person", "writes", "consent", "withdraws")),
    "CODE-DPR-001": ("reads the signed-in person's own data", ("person", "reads")),
    "CODE-DPR-002": ("changes or erases the signed-in person's data", ("person", "writes")),
    "CODE-DPR-003": ("stores the complaint", ("writes", "complaint")),
    "CODE-DPR-004": ("records a nominee for the signed-in person", ("person", "writes", "nominee")),
}
_FACT_SAYS = {
    "person": "does not use the signed-in person",
    "writes": "does not change any record",
    "reads": "does not read any data",
    "consent": "does not touch consent",
    "withdraws": "switches consent on, or never changes it",
    "complaint": "does not name a complaint in what it stores",
    "nominee": "does not name a nominee in what it stores",
}


_PATH_PARAM = re.compile(r"<(?:\w+:)?(\w+)>|\{(\w+)(?::[^}]*)?\}|:(\w+)|\(\?P<(\w+)>")
# Addresses that everybody may open: the login itself, a shop window, a page about the company, a call from another system
_OPEN_TO_ALL = re.compile(
    r"(?:^|[/_.-])(?:login|log-?in|signin|sign-?in|signup|sign-?up|register|registration|forgot|reset|verify|otp|captcha|health\w*|"
    r"ping|status|ready|live|metrics|webhooks?|callback|hooks?|public|products?|catalog\w*|categor\w+|search|blogs?|posts?|articles?|news|"
    r"faqs?|about|team|contact|contact-?us|authors?|speakers?|doctors|stores?|branches|locations?|reviews?|testimonials?|events?|"
    r"docs|swagger|openapi|robots|sitemap|favicon|static|assets|images?|track|unsubscribe)(?:$|[/_.-])",
    re.I,
)
_INSIDE_PATH = re.compile(
    r"(?:^|[/_-])(?:admin|internal|backoffice|back-office|staff|manage|management|dashboard|export|dump|private)(?:$|[/_-])",
    re.I,
)
_BY_NUMBER = (
    "opens a record by its number ({ids}) and nothing ties it to the signed-in person or a permission check. "
    "Please check that a person can open only their own records."
)
_SAY_CANNOT = "Reading code cannot prove that this works: a person confirms."
_SAY_NONE = "This is not proof that there is none: a person confirms."


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _all_routes(pf: dict) -> list[dict]:
    """The routes of every file. A Django address names its view, and the view stands in another file: its own file and
    line are given. When several views have that name, the one beside the address list is taken, else none."""
    views = defaultdict(list)
    for f in pf["functions"]:
        if f["file"].endswith(".py"):
            views[f["name"]].append(f)
    out = list(pf["routes"])
    for u, name, file in pf["urls"]:
        near = [f for f in views[name] if f["file"].rpartition("/")[0] == file.rpartition("/")[0]]
        found = near if len(near) == 1 else views[name]
        h = found[0] if len(found) == 1 else None
        path = "/" + re.sub(r"^\^|\$$", "", u).lstrip("/")
        out.append(
            {
                "method": "ANY",
                "path": path,
                "line": h["line"] if h else 0,
                "handler": h,
                "file": h["file"] if h else file,
            }
        )
    return out


def _more_code_checks(pf: dict) -> dict:
    """Stage B of feat/more-checks, from the facts of every function: {rule: {hits, could_not_confirm, checked, said}}.
    A hit is "please check"; what cannot be followed is "could not confirm"; nothing here is ever a pass.
    CODE-SEC-008: a route opens a record by a number from the request and ties it to nobody.
    CODE-SEC-012: a route reads and returns data about people, and no check for a login was seen on its way.
    CODE-SEC-009: personal data printed, downloaded or exported with no record of who did it.
    CODE-CON-003: a message or a session link sent before consent is saved in the same function."""
    routes = _all_routes(pf)
    out = {
        rid: {"hits": [], "could_not_confirm": [], "checked": 0}
        for rid in ("CODE-SEC-008", "CODE-SEC-012", "CODE-SEC-009", "CODE-CON-003")
    }
    route_of = {}

    def personal(h, path=""):
        people = set(h.get("pii") or ()) - {"ADDRESS", "LOCATION"}  # a city or a PIN code alone describes a place
        return bool(people or h.get("nouns")) or any(
            syntax.RECORD_NOUN.match(w) or PERSON_TABLE.match(w) for w in split_ident(re.sub(r"\W+", "_", path))
        )

    def name(h, r=None):
        return h.get("name") if h.get("name") not in (None, "<anonymous>") else (r or {}).get("path", "?")

    by_ref: dict = {}
    for f in pf["functions"]:  # a handler declared in another file: Laravel [Controller::class, 'show'], WordPress
        by_ref.setdefault((f.get("cls"), f["name"]), []).append(f)
        by_ref.setdefault((None, f["name"]), []).append(f)

    def resolve(r):
        ref = r.get("ref") or {}
        got = by_ref.get((ref.get("cls"), ref.get("method"))) if ref.get("method") else None
        return got[0] if got and len(got) == 1 else None

    x = out["CODE-SEC-008"]
    for r in routes:
        h, path = r.get("handler") or resolve(r), str(r.get("path") or "")
        params = {v.lower() for g in _PATH_PARAM.findall(path) for v in g if v}
        if h:
            route_of[(r["file"], h.get("line"), h.get("name"))] = r  # the function list holds copies of the facts
        if not params and not (h or {}).get("request_input"):
            continue  # nothing from the request chooses the record
        if not h:
            x["checked"] += 1
            x["could_not_confirm"].append(path)
            continue
        found = [
            lk
            for lk in h.get("lookups", ())
            if set(lk["ids"]) & params or set(lk.get("names", ())) & params or (not params and lk["ids"])
        ]
        where = f"{r['method']} {path}"
        if found:
            x["checked"] += 1
            if all(lk["owned"] for lk in found) or h.get("authz") or h.get("owner_check") or r.get("authz"):
                continue
            if h.get("person"):
                x["could_not_confirm"].append(name(h, r))  # the signed-in person is used, not visibly on this record
            elif personal(h, path):
                ids = ", ".join(sorted({i for lk in found for i in lk["ids"] or set(lk.get("names", ())) & params}))
                x["hits"].append(
                    {
                        "file": r["file"],
                        "line": r.get("line") or h.get("line"),
                        "function": name(h, r),
                        "snippet": f"{where}: {name(h, r)} " + _BY_NUMBER.format(ids=ids),
                        "weak": True,
                        "reason": _SAY_CANNOT,
                    }
                )
        elif params & set(h.get("passes", ())) and personal(h, path):
            x["checked"] += 1
            x["could_not_confirm"].append(name(h, r))  # the number goes to code we do not follow

    asked = {(e["file"], e["line"]) for e in x["hits"]}  # the question who may open a record covers the login as well
    x = out["CODE-SEC-012"]

    def handled(r):  # the function may stand in another file: taken only when one function of the project has that name
        same = by_ref.get((None, r.get("named"))) if r.get("named") else None
        got = list({(f["file"], f["line"]): f for f in same or ()}.values())
        return (
            r.get("handler")
            or resolve(r)
            or (got[0] if len(got) == 1 and pf.get("named", {}).get(r["named"], 1) == 1 else None)
        )

    guard_of = {id(r): syntax.route_guards(r.get("between") or ()) for r in routes}
    checked = lambda r, h: bool(
        guard_of[id(r)] == "login" or r.get("authz") or (h and (h.get("login") or h.get("person") or h.get("authz")))
    )  # noqa: E731
    elsewhere = sum(checked(r, handled(r)) for r in routes)
    for r in routes:
        h, path = handled(r), str(r.get("path") or "")
        if (
            r["method"] not in ("GET", "ANY", "ALL")
            or not h
            or not (h.get("reads") and h.get("answers") and personal(h, path))
        ):
            continue
        if _OPEN_TO_ALL.search(path):
            continue
        x["checked"] += 1
        if checked(r, h) or (r["file"], r.get("line") or h.get("line")) in asked:
            continue
        if guard_of[id(r)] == "unknown" or pf.get("central_login") or not (elsewhere or _INSIDE_PATH.search(path)):
            x["could_not_confirm"].append(path)  # something may ask for a login, or nothing in the project does
            continue
        x["hits"].append(
            {
                "file": r["file"],
                "line": r.get("line") or h.get("line"),
                "function": name(h, r),
                "snippet": f"{r['method']} {path} returns data about people, and no login check was seen. Please check that "
                "only signed-in people with the right role can open it.",
                "weak": True,
                "reason": _SAY_CANNOT,
            }
        )

    x = out["CODE-SEC-008"]
    for v in pf.get("viewsets", ()):  # DRF viewsets and Django detail views: the number comes from the URL
        x["checked"] += 1
        if not v["owned"]:
            x["could_not_confirm"].append(v["name"])  # permissions may be set for every view in settings

    x = out["CODE-SEC-009"]
    for f in pf["functions"]:
        if not (f.get("exports") and personal(f)):
            continue
        x["checked"] += 1
        if f.get("logged"):
            continue
        r = route_of.get((f["file"], f.get("line"), f.get("name")))
        where = f"{r['method']} {r['path']}" if r else f"{f['name']} ({f['file']}:{f['line']})"
        if pf.get("access_mw"):
            x["could_not_confirm"].append(name(f, r))  # one place may log every request: we cannot tell
            continue
        x["hits"].append(
            {
                "file": f["file"],
                "line": f["line"],
                "function": name(f, r),
                "snippet": f"{where} prints, downloads or exports personal data and writes no record of who did it. "
                "Please check that every export is logged with who, what and when (Rule 6(1)(c)).",
                "weak": True,
                "reason": _SAY_CANNOT,
            }
        )

    x = out["CODE-CON-003"]
    senders = {f["name"] for f in pf["functions"] if f.get("sends") and not f.get("not_a_message")}
    for f in pf["functions"]:
        if f.get("not_a_message"):
            continue
        sends = sorted({*f.get("sends", ()), *(i for n, i in f.get("calls", ()) if n in senders and n != f["name"])})
        if not sends:
            continue
        saves = f.get("consent_saves") or []
        if saves:
            x["checked"] += 1
            if sends[0] < saves[0]:
                r = route_of.get((f["file"], f.get("line"), f.get("name")))
                where = f"{r['method']} {r['path']}" if r else f"{f['name']} ({f['file']}:{f['line']})"
                x["hits"].append(
                    {
                        "file": f["file"],
                        "line": f["line"],
                        "function": name(f, r),
                        "snippet": f"{where} sends a message or a link before it saves consent (lines "
                        f"{sends[0] + 1} and {saves[0] + 1} of {name(f, r)}). Please check that consent is saved "
                        "first, or that this message needs none.",
                        "weak": True,
                        "reason": _SAY_CANNOT,
                    }
                )
        elif f.get("consent_checks") and min(f["consent_checks"]) < sends[0]:
            x["checked"] += 1  # the person's consent is read before the message: nothing is sent without it
        elif f.get("consent_said"):
            x["checked"] += 1
            x["could_not_confirm"].append(
                name(f, route_of.get((f["file"], f.get("line"), f.get("name"))))
            )  # consent is passed on, saved out of sight

    said = {
        "CODE-SEC-008": (
            "route that opens a record by a number from the request ties it to the signed-in person or a permission check",
            "routes that open a record by a number from the request tie it to the signed-in person or a permission check",
            "No route was seen that opens a record by a number from the request",
        ),
        "CODE-SEC-012": (
            "address that returns data about people asks for a login",
            "addresses that return data about people ask for a login",
            "No address was seen that returns data about people",
        ),
        "CODE-SEC-009": (
            "export, print or download of personal data is logged",
            "exports, prints or downloads of personal data are logged",
            "No print, download or export of personal data was seen",
        ),
        "CODE-CON-003": (
            "function that sends a message and saves consent saves consent first",
            "functions that send a message and save consent save consent first",
            "No function was seen that sends a message and saves consent",
        ),
    }
    for rid, x in out.items():
        open_places = len(x["could_not_confirm"])  # two views may have the same name
        could = sorted(set(x["could_not_confirm"]))
        x["could_not_confirm"] = could
        one, many, none = said[rid]
        ok = max(0, x["checked"] - open_places)
        head = f"{none}." if not x["checked"] and not could else f"{ok} {one if ok == 1 else many}."
        if ok == 1 and rid == "CODE-SEC-008":
            head = "1 route that opens a record by a number from the request ties it to the signed-in person or a permission check."
        tail = f" Could not confirm {_plural(len(could), 'place')}: {', '.join(could[:5])}." if could else ""
        x["said"] = head + tail + " " + (_SAY_CANNOT if x["checked"] or could else _SAY_NONE)
    return out


_OWN_VERB = {"CODE-DPR-001": ("GET", "ANY"), "CODE-DPR-002": ("DELETE", "PATCH", "PUT", "ANY")}
_ACCOUNT = re.compile(r"(^|/)(accounts?|profiles?)(/|$)", re.I)


def _control_proofs(pf: dict, sensitive: set, classify) -> dict:
    """{rule: (found, partial)} from the facts of every file; each is (sentence, file, line) or None.

    found: the parts of the control are in the code. That is never a pass: reading code shows that a control exists, not
    that it works, so a person opens the place and confirms. partial: something is missing, and the sentence says what."""
    from .. import rulepack

    out: dict = {}
    noops = {f["name"].lower() for f in pf["functions"] if f.get("noop")}
    written = defaultdict(list)
    for name, at in pf["writes"]:
        written[_norm(name)].append(at)
    schemas = pf["schemas"]
    by_norm = {_norm(x["name"]): x for x in schemas} | {_norm(x["table"]): x for x in schemas if x.get("table")}

    def person_table(name: str) -> bool:
        """A table about people: its noun (the last word) names people, or its known fields hold personal data."""
        x = by_norm.get(_norm(name))
        words = split_ident(name or "")
        return bool(words and PERSON_TABLE.match(words[-1])) or bool(x and any(classify(f) for f in x["fields"]))

    # Consent records: a consent table with the person, purpose, notice version, time and withdrawal, written to
    best = None
    for x in schemas:
        if "consent" not in _norm(x["name"]) + _norm(x.get("table") or ""):
            continue
        missing = [g for g, rx in CONSENT_FIELDS.items() if not any(rx.search(f) for f in x["fields"])]
        at = written.get(_norm(x["name"])) or written.get(_norm(x.get("table") or ""))
        where = f"{x['file']}:{x['line']}"
        if not missing and at:
            out["CODE-CON-001"] = (
                (
                    f"A consent table {x['name']} ({where}) has fields for the person, purpose, notice version, time and "
                    f"withdrawal, and the code writes to it at {at[0]}.",
                    x["file"],
                    x["line"],
                ),
                None,
            )
            break
        said = (
            f"A consent table {x['name']} was found at {where}, but it does not store " + ", ".join(missing) + "."
            if missing
            else f"A consent table {x['name']} was found at {where}, but nothing in the code writes to it."
        )
        best = best or (said, x["file"], x["line"])
    else:
        if best:
            out["CODE-CON-001"] = (None, best)

    # Rights routes: a route whose handler does the job (not a stub) for the signed-in person
    routes = _all_routes(pf)
    endpoints = {k: re.compile(v, re.I) for k, v in rulepack.load()["patterns"]["endpoints"].items()}
    for rule, rx in endpoints.items():
        what, needs = ROUTE_NEEDS[rule]
        partial = None
        for r in routes:
            h = r.get("handler") or {}
            text = f'{r["method"]} {r["path"]} .{str(r["method"]).lower()}("{r["path"]}") {h.get("name", "")}'
            own = (
                _OWN_VERB.get(rule) and h.get("person") and re.search(r"/(accounts?|profile)/?$", r["path"] or "", re.I)
            )
            if not rx.search(text) and not (own and str(r["method"]).upper() in _OWN_VERB[rule]):
                continue
            if h and _ACCOUNT.search(r["path"]) and not h.get("person"):
                continue  # an account may be a bank account or a customer's: it is the own one only for who signed in
            where = f"{r['file']}:{r['line'] or h.get('line', '')}"
            lacks = [_FACT_SAYS[k] for k in needs if not h.get(k)]
            if h and not h.get("stub") and not lacks:
                said = f"The route {r['method']} {r['path']} ({where}) looks like it {what}."
                out[rule] = ((said, r["file"], r["line"] or h.get("line")), None)
                break
            why = (
                "its handler could not be found"
                if not h
                else ("its handler does nothing or answers 'not implemented'" if h.get("stub") else " and ".join(lacks))
            )
            partial = partial or (
                f"A route {r['method']} {r['path']} at {where} fits, but {why}.",
                r["file"],
                r["line"] or None,
            )
        else:
            if partial:
                out[rule] = (None, partial)

    # Erasure: a scheduled job that deletes personal data older than a set age
    scheduled = pf["scheduled"]
    partial = None
    for f in pf["functions"]:
        if re.search(r"(^|/)(migrations?|alembic)/", f["file"]):
            continue  # a change of the database's shape, run once
        command = pf["commands"].get(f["file"])
        runs = f.get("scheduled") or f["name"].lower() in scheduled or (command and command.lower() in scheduled)
        for d in f.get("deletes", ()):
            where = f"{f['file']}:{f['line']}"
            personal = person_table(d["target"])
            if personal and d["aged"] and runs:
                said = f"{f['name']} ({where}) deletes old rows of {d['target']}, and a schedule names it."
                out["CODE-RET-001"] = ((said, f["file"], f["line"]), None)
                break
            lacks = [
                s
                for s, ok in (
                    (
                        f"{d['target']} is not a table about people"
                        if d["target"]
                        else "it could not be seen which table",
                        personal,
                    ),
                    ("it has no age rule", d["aged"]),
                    (f"nothing was found that runs {f['name']} on a schedule", runs),
                )
                if not ok
            ]
            partial = partial or (f"{f['name']} at {where} deletes data, but {'; '.join(lacks)}.", f["file"], f["line"])
        if "CODE-RET-001" in out:
            break
    else:
        if partial:
            out["CODE-RET-001"] = (None, partial)

    # Encryption: every sensitive type found is encrypted, tokenised or masked (a password: hashed for passwords)
    covered: dict = {}
    names = rulepack.load()["pii"]["categories"]
    label = lambda c: (names.get(c) or {}).get("label") or c.replace("_", " ").lower()
    for p in pf["protections"]:
        if p["callee"].split(".")[-1].lower() in noops:
            continue  # a helper named encrypt that returns its input unchanged protects nothing
        for c in p["categories"]:
            if c == "CREDENTIAL" or not p.get("password_only"):
                covered.setdefault(c, f"{p['file']}:{p['line']} ({p['callee']})")
    for x in schemas:
        for field in x.get("encrypted", ()):
            if c := classify(field):
                covered.setdefault(c, f"{x['file']}:{x['line']} (encrypted field {field})")
    for field in pf["encrypted"]:
        if c := classify(field):
            covered.setdefault(c, f"encrypted field {field}")
    if sensitive:
        done = {c: covered[c] for c in sorted(sensitive) if c in covered}
        left = sorted(c for c in sensitive if c not in covered)
        if not left:
            first = next(iter(done.values())).split(" ")[0]
            file, _, line = first.rpartition(":")
            said = "Encryption is called on every sensitive type found: " + "; ".join(
                f"{label(c)} at {w}" for c, w in done.items()
            )
            out["CODE-SEC-005"] = ((said + ".", file or None, int(line) if line.isdigit() else None), None)
        elif done:
            first = next(iter(done.values())).split(" ")[0]
            file, _, line = first.rpartition(":")
            out["CODE-SEC-005"] = (
                None,
                (
                    f"Encryption or masking is applied to {', '.join(map(label, done))}, but not to {', '.join(map(label, left))}.",
                    file or None,
                    int(line) if line.isdigit() else None,
                ),
            )

    # Audit: an audit record written where personal data is read or changed, or a whole table kept under audit
    for f in pf["functions"]:
        calls = [
            a for a in f.get("audit", ()) if re.split(r"[.\s]", a)[-1].lower() not in noops and a.lower() not in noops
        ]
        if calls and f.get("pii") and not f.get("noop"):
            said = (
                f"An audit record is written ({calls[0]}) in {f['name']} at {f['file']}:{f['line']}, which handles "
                f"personal data ({', '.join(map(label, f['pii'][:3]))})."
            )
            out["CODE-SEC-006"] = ((said, f["file"], f["line"]), None)
            break
    else:
        for name in pf["audit_reg"] + [x["name"] for x in schemas if x.get("history")]:
            if person_table(name):
                at = next((x for x in schemas if x["name"] == name), {})
                said = f"{name}, a table about people, is registered for an audit history."
                out["CODE-SEC-006"] = ((said, at.get("file"), at.get("line")), None)
                break

    # Age gate: the age is checked against 18, and the same code asks for a parent's or guardian's consent
    for f in pf["functions"]:
        if f.get("age") and f.get("parent"):
            said = f"{f['name']} ({f['file']}:{f['line']}) compares an age with 18 and names a parent's or guardian's consent."
            out["CODE-CHD-001"] = ((said, f["file"], f["line"]), None)
            break
        if f.get("age") and "CODE-CHD-001" not in out:
            out["CODE-CHD-001"] = (
                None,
                (f"{f['name']} at {f['file']}:{f['line']} checks the age against 18, but does not ask for a "
                 "parent's or guardian's consent.", f["file"], f["line"]),
            )  # fmt: skip
    return out


def _count(n: int, what: str) -> str:
    return f"{n} {what} file{'s' if n != 1 else ''}"


def _span(days: int) -> str:
    if days >= 100_000:
        return "no time limit"
    return "1 day" if days == 1 else f"{days} days"


_NEXT_APP = re.compile(r"(?:^|/)app/((?:[^/]+/)*)route\.[cm]?[jt]sx?$")
_NEXT_PAGES = re.compile(r"(?:^|/)pages/(api/.+?)(?:/index)?\.[cm]?[jt]sx?$")


def _next_routes(rel: str, functions, text: str) -> list[dict]:
    """The routes of Next.js, whose address is the path of the file: app/api/me/route.ts exports GET and DELETE,
    pages/api/me.ts exports one handler for every method."""
    app, pages = _NEXT_APP.search(rel), _NEXT_PAGES.search(rel)
    if not app and not pages:
        return []
    parts = (app or pages).group(1).strip("/").split("/")
    path = "/" + "/".join(
        re.sub(r"^\[+(?:\.\.\.)?(\w+)\]+$", r":\1", p) for p in parts if p and not p.startswith(("(", "@"))
    )
    if app:
        verbs = ("GET", "POST", "PUT", "PATCH", "DELETE")
        found = [(f["name"], f) for f in functions if f["name"] in verbs]
        found += [
            (v, None) for v in verbs if v not in {n for n, _ in found} and re.search(rf"export\s+const\s+{v}\b", text)
        ]
    else:
        m = re.search(r"export\s+default\s+(?:async\s+)?(?:function\s+)?(\w+)?", text)
        name = m.group(1) if m else None
        h = next((f for f in functions if f["name"] == name), None) or (functions[0] if len(functions) == 1 else None)
        found = [("ANY", h)] if m else []
    return [
        {"method": v, "path": path, "line": (h or {}).get("line", 1), "handler": h, "text": f"{v} {path}"}
        for v, h in found
    ]


PARALLEL_MIN = 300  # files: below this, starting worker processes costs more than it saves


@lru_cache(maxsize=1)
def _file_rules():
    rp = rulepack.load()
    pat = {k: re.compile(v, re.I) for k, v in rp["patterns"].items() if isinstance(v, str)}
    return pat, Classifier(rp["pii"])


_YES_OR_NO = re.compile(
    r"(?:is|has|should|can|allow|enable|disable|show|hide|send|use|verify|needs?|require)(?=_|[A-Z])"
)


@lru_cache(maxsize=8)
def _names_in_code(own: str = "[]"):
    """(extra names, the organisation's own names, log names, own patterns) for source code. own: its types as JSON."""
    from .. import datatypes, protection

    custom, main = json.loads(own), _file_rules()[1]
    extra, mine = datatypes.CodeClassifier(), datatypes.CodeClassifier(custom, built_in=False)

    def in_log(name):
        """The type of a name that must not reach a log: every tier, except those a log may hold (an IP address)."""
        if _YES_OR_NO.match(name):
            return None  # sendEmailToOwner, hasPhone: a setting, not the address
        c = main.classify(name) or extra.classify(name)
        return None if c and (protection.types().get(c) or {}).get("logs_ok") else c

    own_patterns = {k: partial(datatypes.own_match, rx) for k, rx in datatypes.own_patterns(custom).items()}
    return extra, mine, in_log, own_patterns


def _workers(n_files: int) -> int:
    """Worker processes for reading n files: DPDP_REPO_WORKERS (default: up to 4 processor cores; 1 switches it off)."""
    if n_files < PARALLEL_MIN:
        return 1
    try:
        want = int(os.environ.get("DPDP_REPO_WORKERS", "0"))
    except ValueError:
        want = 0
    return max(1, want if want > 0 else min(4, os.cpu_count() or 1))


WORKER_ARGS = ["-m", "dpdp_guard.scanners.repo_worker"]  # after sys.executable; tests replace it to break a worker


def _worker_env() -> dict:
    """The environment for worker processes: this running copy of dpdp_guard comes first on PYTHONPATH, so a worker
    never imports a different installed copy (a second checkout, a Docker image, a run from source)."""
    import dpdp_guard

    here = str(Path(dpdp_guard.__file__).resolve().parents[1])
    rest = [x for x in os.environ.get("PYTHONPATH", "").split(os.pathsep) if x and x != here]
    return {**os.environ, "PYTHONPATH": os.pathsep.join([here, *rest])}


FILE_SECONDS = 30.0  # the longest time for one file
# Read even a few files in a process of their own, so that none can hold up the scan. The app and the command line switch it
# on for every scan; it costs about a second.
ALONE: ContextVar[bool] = ContextVar("dpdp_read_alone", default=False)


@contextlib.contextmanager
def read_alone():
    """A real scan of somebody's repository. DPDP_READ_ALONE=0 switches the extra process off."""
    before = ALONE.set(os.environ.get("DPDP_READ_ALONE", "1") != "0")
    try:
        yield
    finally:
        ALONE.reset(before)


START_SECONDS = 60.0  # and for the start of a worker, on a slow computer: never counted as time for a file


def wipe(folder) -> None:
    """Delete a copy of somebody's code, all of it. Git marks its files read-only, and Windows does not delete those: the
    whole history stayed in the temporary folder there."""
    for where, _, files in os.walk(folder):
        for name in files:
            path = os.path.join(where, name)
            with contextlib.suppress(OSError):
                if not os.path.islink(path):  # never the file a link points to
                    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    shutil.rmtree(folder, ignore_errors=True)


class _Reader:
    """One worker process and its answers. A thread takes the answers, so that the scan never waits longer than it wants:
    a pattern that runs away in one file cannot be stopped from inside, only by ending its process."""

    def __init__(self, root: Path, own: str, files: list[Path]):
        self.lines: queue.Queue = queue.Queue()
        self.ended = False
        self.new = True  # it still has to start
        # Separate `python -m` processes rather than multiprocessing: on Windows multiprocessing re-runs the calling
        # script in every worker. Paths go over stdin, never in process arguments.
        self.proc = subprocess.Popen(
            [sys.executable, *WORKER_ARGS],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            env=_worker_env(),
        )
        threading.Thread(target=self._take, daemon=True).start()
        try:
            self.proc.stdin.write(json.dumps({"root": str(root), "own": own, "files": [str(p) for p in files]}))
            self.proc.stdin.close()
        except (OSError, ValueError):  # it ended before it took its work
            self.stop()
            raise

    def _take(self):
        try:
            for line in self.proc.stdout:
                self.lines.put(line)
        except (OSError, ValueError):
            pass
        self.lines.put("")  # the end

    def ready(self, seconds: float) -> bool:
        """Wait until the worker has started. Its first line says so; a slow start is no fault of the first file."""
        self.new = False
        try:
            return bool(json.loads(self.lines.get(timeout=max(0.05, seconds))).get("ready"))
        except (queue.Empty, ValueError, AttributeError):
            return False

    def next(self, seconds: float) -> dict | None:
        """The next answer. queue.Empty when it takes too long; None when the worker has ended or sends nonsense."""
        line = self.lines.get(timeout=max(0.05, seconds))
        try:
            return json.loads(line)
        except ValueError:  # nothing more, or nonsense
            self.ended = True
            return None

    def stop(self):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait()
        with contextlib.suppress(OSError, ValueError):
            self.proc.stdout.close()


def _file_results(
    root: Path, files: list[Path], notes: list | None = None, own: str = "[]", end: float | None = None, alone=False
):
    """(path, result) for each file, in file order. A big checkout is read by worker processes; each result is plain
    data, so the scan's findings are identical either way. Unstarted work is cancelled when the reader stops early.

    alone: read a small checkout in one worker too, so that no file can hold up the scan. A file that takes longer than
    FILE_SECONDS, or longer than the scan has left (end), gives {"slow": True}; its worker is ended and a new one goes on.
    A worker that cannot start, stops early or sends something unreadable is not fatal: its remaining files are read
    in this process instead (same results, only slower) and one note, with no file names, goes to `notes`."""
    workers = _workers(len(files))
    if workers < 2 and not alone:
        for p in files:
            yield p, _read_one(root, p, own)
        return
    # Worker k reads files k, k+W, k+2W...; asking the workers in turn restores the file order.
    readers: list[_Reader | None] = []

    def start(first: int) -> _Reader | None:
        """A worker for this file and the later ones of the same turn."""
        try:
            return _Reader(root, own, files[first::workers])
        except (OSError, ValueError):
            return None

    def note():
        said = "A file-reading worker could not run; its files were read in the scan's own process."
        if notes is not None and said not in notes:
            notes.append(said)

    try:
        readers += [start(k) for k in range(min(workers, len(files)))]
        if None in readers:
            note()
        for i, p in enumerate(files):
            k = i % workers
            res = None
            reader = readers[k]
            if reader and reader.new and not reader.ready(START_SECONDS):
                reader.stop()
                readers[k] = reader = None
                note()
            if reader:
                left = math.inf if end is None else end - time.monotonic()
                try:
                    res = reader.next(min(FILE_SECONDS, left))
                except queue.Empty:
                    reader.stop()
                    readers[k] = start(i + workers) if i + workers < len(files) else None
                    yield p, {"slow": True, "late": left <= FILE_SECONDS}  # late: it was the scan that ran out of time
                    continue
                if reader.ended:
                    reader.stop()
                    readers[k] = None
                    note()
            if not readers[k] or (res and "error" in res and "path" not in res):
                # read here: a file the worker could not analyse then fails or succeeds exactly as a serial read would
                res = _read_one(root, p, own)
            yield p, res
    finally:
        for reader in readers:  # stops unfinished work when the reader stops early (time limit) or fails
            if reader:
                reader.stop()


def _read_one(root: Path, p: Path, own: str) -> dict | None:
    """One file, read in this process. A file with thousands of brackets or "+" inside one another is too deep for the
    parsers; it is left out and named, and the rest of the scan goes on."""
    try:
        return _analyse_file(root, p, own)
    except (RecursionError, MemoryError):
        return {"unread": "it is nested too deeply"}


# A word that means something else in this file: {type: (the words, what shows the other meaning, what shows this one)}
_TWO_MEANINGS = {
    "CHILD": (
        re.compile(r"kids?|pupils?|wards?", re.I),
        re.compile(r"\bjwt|\bjwk|\bjws|jose\b|get_unverified_header|\balg\b|\biris\b|dilat|light_?reaction|\beyes?\b|hospital|\bicu\b|pupil_?(?:size|left|right)|(?:left|right)_?pupil", re.I),
        re.compile(r"student|school|guardian|parent|child|teacher|admission|toddler|minor", re.I),
    ),
    "PASSPORT": (
        re.compile(r"passport", re.I),
        re.compile(r"passport\.(?:use|authenticate|initialize|session|serializeUser|deserializeUser)|(?:from|require\(|import)\s*['\"]passport|passport-(?:local|jwt|google|oauth)", re.I),
        re.compile(r"passport_?(?:no|num|number|expiry|issue|country)|nationality|\bvisa\b", re.I),
    ),
    "PAN": (
        re.compile(r"(?:on|is|max|min|start|end|enable|can)?_?pan(?:_?(?:x|y|zoom|start|end|move|to|by|gesture|responder|enabled|speed|offset|handler))?", re.I),
        re.compile(r"\bzoom|panResponder|\bcamera\b|gesture|viewport|\btilt\b|drag(?:ging)?\b|\bstereo", re.I),
        re.compile(r"aadhaar|\bgst|income_?tax|\bkyc\b|pan_?(?:no|num|number|card)|taxpayer", re.I),
    ),
}  # fmt: skip


_EYE = re.compile(
    r"pupil\w*(?:size|react|light|dilat|diameter|shape)|(?:left|right|both|equal)_?pupil", re.I
)  # of an eye


class _InThisFile:
    """The classifier for one file. "kid" is the number of a signing key in a file about signed tokens, "passport" is a
    sign-in library, and "pan" moves a map. Such a word counts only when the file also speaks of children, travel papers
    or tax. Database columns are not judged this way: a table says what it holds."""

    def __init__(self, clf, text: str):
        self._clf = clf
        self._off = [
            (c, w) for c, (w, other, this) in _TWO_MEANINGS.items() if other.search(text) and not this.search(text)
        ]

    def classify(self, name: str):
        got = self._clf.classify(name)
        if got == "CHILD" and _EYE.search(name):
            return None
        if not got or not self._off:
            return got
        words = split_ident(name)
        for c, w in self._off:
            if got == c and (w.fullmatch(name) or (c == "CHILD" and any(w.fullmatch(x) for x in words))):
                return None
        return got

    def __getattr__(self, name):
        return getattr(self._clf, name)


JOINED = (
    "open_calls",
    "weak_helpers",
    "secret_calls",
    "log_helpers",
    "given",
    "log_wrappers",
    "defined",
)  # joined over the files of a project


def _log_place(rel: str, h: dict) -> dict:
    """The place of a log that is given personal data: a logger, or a file that is used as a log."""
    what = ", ".join(h["categories"]) or "a whole record (" + ", ".join(h.get("whole") or ()) + ")"
    how = f"Logging call passes {what}"
    if why := h.get("file"):
        how = f"{what} written to a file that is used as a log ({why})"
        how = how[:1].upper() + how[1:]
    keys = [w for w in h.get("whole") or () if syntax.is_sign_in_key(w)]
    kinds = {k for k, on in (("secret", keys), ("whole", set(h.get("whole") or ()) - set(keys))) if on}
    return {
        "file": rel,
        "line": h["line"],
        "snippet": f"{how} (syntax tree)",
        "categories": h["categories"],
        "whole": sorted(kinds),
    }


def _open_places(where: list[str], what: str, why: str) -> str:
    """One sentence for all places of a project that the scan could not judge: their number, and the first two."""
    more = f" and {len(where) - 2} more" if len(where) > 2 else ""
    return f"The code {what} at {', '.join(where[:2])}{more}, and {why}."


def _analyse_file(root: Path, p: Path, own: str = "[]") -> dict | None:
    """Everything one file contributes to a repository scan, in reading order; None if it cannot be read.
    Runs in the scan's process or in a worker process. Identifier values are masked here and never returned."""
    pat, clf = _file_rules()
    extra, mine, in_log, own_patterns = _names_in_code(own)
    rel = p.relative_to(root).as_posix()
    try:
        lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return None
    text = "\n".join(lines)
    clf, extra = _InThisFile(clf, text), _InThisFile(extra, text)
    out = {"path": rel}
    sample = is_sample(rel)  # tests, mocks, fixtures, examples, docs: no inventory, controls or routes from here
    rel = _location(rel)
    adds, found_at, routes, flows = [], {}, [], []
    sentry: list = []  # Python sentry_sdk.init calls and the settings they pass
    inventory: dict = {}
    more: dict = {}  # names only the shared list knows, and own types: listed, they never switch a check on
    values: dict = {}  # identifiers of other types written into the code: listed only
    parsed: dict = {}
    framework_at = None
    checked_lines = 0

    def add(rule, evidence, confidence=None):
        adds.append((rule, evidence, confidence))

    suffix = p.suffix.lower()
    try:
        big = p.stat().st_size > MAX_PARSE
    except OSError:
        big = False
    out["calls"] = []  # addresses that this file calls (calls.py)
    out["big_source"] = big and suffix not in DATA_EXT and suffix not in {".json", ".xml", ".sql"}
    is_code = suffix not in {".json", ".xml"} and suffix not in DATA_EXT and not big
    config = suffix in _CONFIG_EXT or p.name.startswith(".env")
    count_contacts = not sample and not _CONTACT_SKIP_FILE.search(out["path"])
    contacts: set = set()
    contact_line = 0
    deadline = time.monotonic() + 30 if big else None
    kind = ".env" if p.name.startswith(".env") else p.suffix  # ".env.example" is written like ".env"
    no_comments, bare = strip_lines(lines, kind) if is_code else (lines, lines)
    whole = "\n".join(bare) if is_code and _ROTATE_ANY.search("\n".join(bare)) else ""  # logrotate: read its period
    if is_code and not sample:
        out["calls"] = calls.found("\n".join(no_comments), suffix)
    controls: dict = {}  # control -> up to 5 places where a word or a setting was seen (never a proof by itself)
    proofs: dict = {"functions": [], "protections": [], "schemas": [], "routes": []}  # what can prove a control
    py_ast = False
    tree = None
    script = (
        None if big else _script_part(lines, p.suffix)
    )  # .vue and .svelte: the <script> part, read as JavaScript or TypeScript
    if script:
        tree = syntax.analyse(script[0], script[1], clf.classify, in_log)
    elif is_code and syntax.supported(p.suffix):
        tree = syntax.analyse(p.suffix, "\n".join(lines), clf.classify, in_log)
    if tree is not None:
        lang = tree["language"]
        parsed[lang] = parsed.get(lang, 0) + 1
        for h in tree["logs"]:
            add("CODE-SEC-002", _log_place(rel, h))
        for h in tree["hashes"]:
            if h["password"] or h["categories"]:
                add(
                    "CODE-SEC-004",
                    {
                        "file": rel,
                        "line": h["line"],
                        "categories": h["categories"],
                        "snippet": f"{h['callee']} on {'a password' if h['direct'] else 'data in a function handling personal fields'} (syntax tree)",
                    },
                    confidence="Confirmed" if h["direct"] and syntax.PROMOTED.get("CODE-SEC-004") else None,
                )
        for r in (
            [*tree["routes"], *_next_routes(rel, tree.get("functions", ()), "\n".join(no_comments))]
            if not sample
            else ()
        ):
            routes.append((r["text"], f"{rel}:{r['line']}"))
            framework_at = framework_at or f"{rel}:{r['line']}"
            proofs["routes"].append(
                {k: r.get(k) for k in ("method", "path", "line", "handler", "ref", "authz", "between", "named")}
            )
        if not sample:
            proofs["functions"] += tree.get("functions", [])
            proofs["protections"] += tree.get("protections", [])
            out["dynamic"] = tree.get("dynamic", 0)
        for f in tree["flows"]:
            flows.append({**f, "file": rel, "_sample": sample})
        out["joins"] = {k: tree[k] for k in JOINED}
    if suffix == ".py" and not big:
        py = syntax.python_analysis("\n".join(lines), clf.classify, in_log)
        py_ast = py is not None
        if py:
            out["joins"] = {k: py[k] for k in JOINED}
        parsed["python"] = parsed.get("python", 0) + int(py_ast)
        parsed["python_failed"] = parsed.get("python_failed", 0) + int(not py_ast)
        for h in (py or {}).get("logs", ()):
            place = _log_place(rel, h)
            if not h["categories"]:
                place["reason"] = (
                    f"A whole record ({', '.join(h['whole'])}) is written to a log; it may hold personal data."
                )
            add("CODE-SEC-002", place)
        for f in (py or {}).get("flows", ()):
            flows.append({**f, "file": rel, "_sample": sample})
        for h in (py or {}).get("hashes", ()):
            if h["password"] or h["categories"]:
                add(
                    "CODE-SEC-004",
                    {
                        "file": rel,
                        "line": h["line"],
                        "categories": h["categories"],
                        "snippet": f"{h['callee']} on {'a password' if h['direct'] else 'personal data'} (syntax tree)",
                    },
                )
        if not sample:
            sentry += [{**x, "file": rel} for x in (py or {}).get("sentry", ())]
            for f in (py or {}).get("functions", ()):
                proofs["functions"].append(f)
                if f.get("route"):
                    proofs["routes"].append({**f["route"], "line": f["line"], "handler": f})
            proofs["protections"] += (py or {}).get("protections", [])
            proofs["schemas"] += (py or {}).get("schemas", [])

    header = lines[0] if suffix in (".csv", ".tsv") and lines else ""  # a CSV header names every row's columns

    def identifiers(text: str, i: int, ev: dict):
        prepped = _prep_identifiers(text)
        reported, listed = in_code_line(prepped, TOKEN.findall(text))
        if own_patterns and is_code:
            texts = [m.group(2) for m in STRING.finditer(text)]
            listed += [k for k, matches in own_patterns.items() if any(matches(t) for t in texts)]
        for cat in listed if not sample else ():
            values.setdefault(cat, []).append(f"{rel}:{i}")
        around = prepped + " " + header
        if not any(cat == "PHONE" for cat, _ in reported) and _PHONE_WORD.search(around):
            reported = [*reported, *(("LANDLINE", m.group()) for m in _LANDLINE.finditer(prepped))]
        for cat, val in reported:
            doubt = _identifier_doubt("PHONE" if cat == "LANDLINE" else cat, val, prepped, around)
            if cat == "LANDLINE" and doubt != "skip":
                cat, doubt = (
                    "PHONE",
                    "A +91 number next to a word for a phone. It is not a mobile number: check whose it is.",
                )
            if doubt == "skip":
                continue
            if example := shown_as_example(out["path"], prepped, val):
                doubt = example
            add(
                "CODE-SEC-001",
                {
                    **ev,
                    "snippet": f"Validated {cat} pattern (masked)" if not doubt else f"Possible {cat} pattern (masked)",
                    "categories": [cat],
                    "value": mask_value(val),
                    **({"written_as": name} if cat == "PHONE" and (name := written_as(prepped, val)) else {}),
                    **({"reason": doubt} if doubt else {}),
                    **({"example": True} if example else {}),
                },
                confidence="Possible" if doubt else None,
            )

    for i, line in enumerate(lines, 1):
        if deadline and time.monotonic() > deadline:
            out["partial"] = True  # a very large file read only in part: no pass rests on it
            break
        if line.strip():
            checked_lines += 1
        pw_kind = _password_kind(line, config)
        if pw_kind:
            reason = (
                f"A password is written at {rel}:{i}. Keep it in a secret store or the environment, not in the code."
            )
            if pw_kind == "Confirmed" and in_example(out["path"], lines, i):
                pw_kind = "Possible"
                reason = EXAMPLE
            add(
                "CODE-SEC-003",
                {
                    "file": rel,
                    "line": i,
                    "snippet": "A password is written in code or settings (value not kept)",
                    "reason": reason,
                },
                confidence=pw_kind,
            )
        if count_contacts and len(contacts) < 50 and ("@" in line or _DATE.search(line)):
            if not _AUTHOR_LINE.search(line):
                got = _contacts(line)
                if got and not contacts:
                    contact_line = i
                contacts.update(got)
        if len(line) > 1000:  # a long line (minified code, a one-line data file): searched in pieces for identifiers
            for k in range(0, len(line), 960):
                identifiers(
                    line[k : k + 1000],
                    i,
                    {"file": rel, "line": i, "snippet": "Weak hash pattern near a personal field"},
                )
            continue
        code = code_only(line) if is_code else line
        if not sample:
            # Settings are read in code and in JSON or XML configuration; a word counts only in code, never in a
            # comment, a string, a translation file or a package name.
            text = bare[i - 1] if is_code else line
            for k in CONTROL_KEYS:
                hits = controls.setdefault(k, [])
                if len(hits) >= 5:
                    continue
                m = pat[k].search(text)
                setting = _setting(k, text, whole or text) if (m or k in _OFF) else None
                if setting is not None and not is_code and setting.get("days") is None and not setting.get("off"):
                    setting = None  # a number with no unit in a data file says nothing
                if setting is None and not (m and is_code):
                    continue
                hits.append({"file": rel, "line": i, "word": (m.group(0) if m else "")[:40], **(setting or {})})
        cats = set()
        if is_code and not sample:
            for tok in set(TOKEN.findall(code)) | _names_in_strings(line):
                c = clf.classify(tok)
                if c:
                    cats.add(c)
                other = None if c else mine.classify(tok) or extra.classify(tok)
                if c or other:
                    inv = (inventory if c else more).setdefault(c or other, [0, set()])
                    inv[0] += 1
                    inv[1].add(_location(tok))
        ev = {"file": rel, "line": i, "snippet": "Weak hash pattern near a personal field"}
        if is_code and not py_ast and tree is None and pat["log_calls"].search(line):
            stmt, j = line, i
            while stmt.count("(") > stmt.count(")") and j < len(lines) and j < i + 6:
                stmt += " " + lines[j].strip()
                j += 1
            lcats = {c for t in set(TOKEN.findall(code_only(stmt))) if (c := in_log(t))}
            if lcats:
                add(
                    "CODE-SEC-002",
                    {
                        "file": rel,
                        "line": i,
                        "snippet": "Logging call references " + ", ".join(sorted(lcats)),
                        "categories": sorted(lcats),
                    },
                )
        if tree is None and not py_ast and pat["weak_hash"].search(line) and (cats or "password" in line.lower()):
            add("CODE-SEC-004", ev)
        identifiers(line, i, ev)
        live = no_comments[i - 1]  # a route in a comment is no route
        framework = not sample and is_code and bool(pat["route_def"].search(live) or ROUTE_FRAMEWORK.search(live))
        if framework and not framework_at:
            framework_at = f"{rel}:{i}"
        if not sample and tree is None and (framework or re.search(r"""['"]/[a-z0-9_\-/{}:]+['"]""", live, re.I)):
            routes.append((live + " " + " ".join(no_comments[i : i + 2]), f"{rel}:{i}"))
    if not sample and not big and suffix not in DATA_EXT:
        facts = _file_proof_facts("\n".join(no_comments), out["path"])
        proofs["schemas"] += facts.pop("schemas")
        proofs.update(facts)
        keep = ("route", "deletes", "audit", "age", "parent", "noop", "scheduled", "writes", "person")
        keep += ("lookups", "exports", "sends", "consent_saves")
        gives = lambda f: f.get("reads") and f.get("answers") and (f.get("pii") or f.get("nouns"))  # noqa: E731
        proofs["functions"] = [f for f in proofs["functions"] if gives(f) or any(f.get(k) for k in keep)][:300]
    if len(contacts) >= 3:
        add(
            "CODE-SEC-001",
            {
                "file": rel,
                "line": contact_line,
                "snippet": f"{len(contacts)} personal-looking e-mail addresses, UPI IDs or dates of birth in one file (values not kept)",
                "reason": f"{len(contacts)} different personal-looking e-mail addresses, UPI IDs or dates of birth are written in {rel}.",
            },
            confidence="Possible",
        )
    if not sample:  # message templates, cloud files, error reports from the browser (stage C)
        stage_c = code_more.facts(rel, lines, suffix, is_code, clf.classify)
        if stage_c:
            out["stage_c"] = stage_c
    out.update(
        rel=rel,
        sample=sample,
        lines=len(lines),
        checked=checked_lines,
        parsed=parsed,
        adds=adds,
        found=found_at,
        controls={k: v for k, v in controls.items() if v},
        sentry=sentry,
        proofs=proofs,
        inventory={c: (n, sorted(fields)) for c, (n, fields) in inventory.items()},
        more={c: (n, sorted(fields)) for c, (n, fields) in more.items()},
        values=values,
        routes=routes,
        framework_at=framework_at,
        flows=flows,
    )
    return out


def scan_path(
    root: Path,
    progress=lambda m: None,
    max_files: int | None = None,
    time_budget_s: int | None = None,
    only: set[str] | None = None,
    name_hint: str = "",
    own_types: list | None = None,
    history_commits: int | None = None,
    history_seconds: float | None = None,
    history_root: Path | None = None,
    alone: bool = False,
) -> dict:
    """Scan a local folder and return the repository results. own_types: the organisation's own data types. alone: read
    the files in a process of their own even when they are few, so that no file can hold up the scan (every real scan).
    history_commits, history_seconds: how much of the checked-out branch's history to read for passwords and keys."""
    # The external process reads the same immutable checkout. Join even on errors
    # so the temporary directory is never removed while Gitleaks is reading it.
    # Gitleaks runs beside the file analysis and gets the same share of the time: both stop at the deadline.
    n = HISTORY_COMMITS if history_commits is None else max(0, history_commits)
    wait = min(120.0, (time_budget_s or 360) / 3) if history_seconds is None else max(0.0, history_seconds)
    with ThreadPoolExecutor(max_workers=2) as pool:
        secrets = pool.submit(run_gitleaks, root, timeout_s=min(300, time_budget_s or 300))
        old = pool.submit(read_history, history_root or root, n, time.monotonic() + wait)
        apart = outside_git(history_root or root)  # the folder itself: a copy of it has no .git
        return _inspect(
            root, progress, max_files, time_budget_s, secrets, only, name_hint, own_types, old, alone, apart
        )


# ---------------------------------------------------------------- "committed" is only what Git holds (pilot test, 31 Dec 2026)
GIT_IGNORES = (
    "This file is only in this folder: Git ignores it, so the password is not shared with the code. Keep the file out of "
    "backups, archives and images."
)
NEXT_COMMIT = (
    "This file is not in Git yet, and Git does not ignore it: the next commit could share it. Add it to .gitignore."
)


def outside_git(root: Path) -> dict[str, str]:
    """{file: why it is not shared} for the files that the folder's own Git does not hold; {} without Git, and for a fresh
    download, where every file is in Git. No setting of the folder can start a program here."""
    if not (root / ".git").exists():
        return {}
    quiet = ("-c", "core.fsmonitor=false", "-c", f"core.hooksPath={os.devnull}", "-c", "core.untrackedCache=false")
    listed = lambda *a: [
        x for x in _git_text(root, *quiet, "ls-files", "-z", "--others", *a, timeout=20).split("\0") if x
    ]
    try:
        return dict.fromkeys(listed("--ignored", "--exclude-standard"), GIT_IGNORES) | dict.fromkeys(
            listed("--exclude-standard"), NEXT_COMMIT
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}  # Git did not answer: every find counts, which is the stricter way


# ---------------------------------------------------------------- passwords and keys in old versions (feat/code-gaps 1b)
HISTORY_COMMITS = 500  # a local scan; a clone fetches what its mode allows (scan_repo)
_HISTORY_ENV = {
    "GIT_ALLOW_PROTOCOL": "file",
    "GIT_TERMINAL_PROMPT": "0",
    "GCM_INTERACTIVE": "never",
}  # never the network
_HISTORY_BYTES = 64 * 1024 * 1024
_OLD_FIX = (
    "Deleting a password from the files does not remove it from the history: anyone with a copy can still read it. "
    "Change it (a new password or key, and the old one switched off), then remove it from the history if you need to."
)


@contextlib.contextmanager
def own_view(root: Path):
    """A git folder of our own that borrows the commits of another one. The settings of a folder that somebody sent can
    name programs that git starts while it shows a change; here only our own, empty settings count. Nothing is written to
    the other folder, and nothing is copied but the name of its newest commit."""
    say = lambda *a: _git_text(root, *a, timeout=10).strip()  # noqa: E731
    with tempfile.TemporaryDirectory(prefix="dpdp-history-") as tmp:
        view = Path(tmp) / "view.git"
        subprocess.run(["git", "init", "-q", "--bare", str(view)], check=True, capture_output=True, timeout=20)
        # in bytes: Windows ends a line of a text file with two characters, and Git takes the first for a part of the name
        put = lambda name, line: (view / name).write_bytes(line.encode() + b"\n")  # noqa: E731
        objects = (root / say("rev-parse", "--git-path", "objects")).resolve()
        put("objects/info/alternates", objects.as_posix())
        shallow = root / say("rev-parse", "--git-path", "shallow")
        if shallow.is_file():
            shutil.copyfile(shallow, view / "shallow")
        head = say("rev-parse", "HEAD")
        if not re.fullmatch(r"[0-9a-f]{40,64}", head):
            raise ValueError("no commit")
        (view / "refs" / "heads").mkdir(parents=True, exist_ok=True)
        put("refs/heads/scan", head)
        put("HEAD", "ref: refs/heads/scan")
        yield view


def _git_text(root: Path, *args, timeout: float) -> str:
    return subprocess.run(
        ["git", "-C", str(root), "-c", "core.quotepath=off", *args],
        capture_output=True,
        encoding="utf-8",  # what Git writes; Windows would read it in its own old code page
        errors="replace",
        timeout=max(0.5, timeout),
        env={**os.environ, **_HISTORY_ENV},
        check=True,
    ).stdout


def _history_gitleaks(root: Path, n: int, timeout_s: float):
    """Gitleaks over the last n commits of the checked-out branch, redacted; None when it is missing or fails."""
    if not shutil.which("gitleaks") or timeout_s <= 1:
        return None
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tf:
        out = tf.name
    try:
        res = subprocess.run(
            ["gitleaks", "detect", "--no-banner", "--redact", "--exit-code", "0", "--ignore-gitleaks-allow"]
            + ["-s", str(root)]
            + ["--log-opts", f"--max-count={n} HEAD", "-r", out, "-f", "json"],
            capture_output=True,
            timeout=timeout_s,
            env={**os.environ, **_HISTORY_ENV},
        )
        if res.returncode != 0:
            return None
        return json.loads(Path(out).read_text(encoding="utf-8") or "[]")
    except Exception:
        return None
    finally:
        Path(out).unlink(missing_ok=True)


def read_history(root: Path, max_commits: int, deadline: float) -> dict:
    """Passwords and keys that are only in old versions of the checked-out branch, read within max_commits and the
    deadline: {state, commits_read, commits_available, shallow, limit, left_out, said, found}. state is "complete",
    "partial", "none" (could not confirm) or "absent" (a folder without version history). Each found item gives file,
    line, commit, date and how sure it is; line texts are compared in memory and never kept."""
    out = {"state": "none", "commits_read": 0, "commits_available": 0, "shallow": False, "limit": max_commits}
    out.update(left_out="", said="", found=[])
    if not (root / ".git").exists():
        out.update(state="absent", said="This folder has no version history, so old versions were not read.")
        return out
    if max_commits <= 0:
        out["said"] = (
            "Old versions were not read in this mode: a password deleted from the files could not be confirmed."
        )
        return out
    try:
        with own_view(root) as view:
            return _read_history(root, view, max_commits, deadline, out)
    except Exception:
        out["said"] = "The version history could not be read, so old versions could not be confirmed."
        return out


def _read_history(root: Path, view: Path, max_commits: int, deadline: float, out: dict) -> dict:
    """root: the files of today. view: the history (own_view)."""
    try:
        shallow = _git_text(view, "rev-parse", "--is-shallow-repository", timeout=10).strip() == "true"
        total = int(_git_text(view, "rev-list", "--count", "HEAD", timeout=20).strip() or 0)
    except Exception:
        out["said"] = "The version history could not be read, so old versions could not be confirmed."
        return out
    out.update(shallow=shallow, commits_available=total)
    if total <= 1 and shallow:
        out["said"] = "Only the latest version was fetched, so old versions could not be read: could not confirm."
        return out
    n = min(total, max_commits)
    if time.monotonic() >= deadline:
        out["said"] = "No time was left to read old versions, so a deleted password could not be confirmed."
        return out
    # 1. this scan's own password rule on every line a commit added (it reads values Gitleaks cannot)
    candidates, seen, cut = [], 0, ""
    cmd = ["git", "-C", str(view), "-c", "core.quotepath=off", "log", f"--max-count={n}", "--format=%x01%H %cs"]
    cmd += ["-p", "--unified=0", "--no-color", "--no-renames", "--no-ext-diff", "--no-textconv", "HEAD", "--"]
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            encoding="utf-8",
            errors="replace",
            env={**os.environ, **_HISTORY_ENV},
        )
    except OSError:
        out["said"] = "Git could not be run, so old versions could not be confirmed."
        return out
    commit = date = file = None
    lineno, size = 0, 0
    try:
        for raw in proc.stdout or ():
            size += len(raw)
            if time.monotonic() > deadline:
                cut = "time"
                break
            if size > _HISTORY_BYTES:
                cut = "size"
                break
            if raw.startswith("\x01"):
                commit, _, date = raw[1:].strip().partition(" ")
                seen += 1
                continue
            if raw.startswith("+++ "):
                path = raw[4:].strip()
                file = path[2:] if path.startswith("b/") else None
                continue
            if raw.startswith("@@"):
                m = re.search(r"\+(\d+)", raw)
                lineno = int(m.group(1)) if m else 0
                continue
            if raw.startswith("+") and file and commit:
                suffix = Path(file).suffix.lower()
                readable = suffix in SRC_EXT or suffix in DATA_EXT or Path(file).name.startswith(".env")
                if readable and not any(part in SKIP_DIRS for part in file.split("/")):
                    text = raw[1:].rstrip("\n")
                    config = suffix in _CONFIG_EXT or Path(file).name.startswith(".env")
                    kind = _password_kind(text, config)
                    if kind:
                        candidates.append(
                            {"file": file, "line": lineno, "commit": commit, "date": date, "kind": kind, "text": text}
                        )
                lineno += 1
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait()
    read = n if not cut else max(0, seen - 1)  # the commit being read when the limit came is not counted
    # 2. Gitleaks over the same commits, with the time that is left
    leaks = _history_gitleaks(view, read, deadline - time.monotonic()) if read else None
    for lk in leaks or ():
        file, c = lk.get("File", ""), lk.get("Commit", "")
        body = []
        try:
            body = _git_text(
                view, "show", "--no-textconv", f"{c}:{file}", timeout=max(1.0, deadline - time.monotonic())
            ).splitlines()
            text = body[int(lk.get("StartLine") or 1) - 1]
        except Exception:
            text = ""
        doubt = secret_doubt(body, lk, _is_program(file), str(file)) if body else ""
        if doubt == "no":
            continue
        at = int(lk.get("StartLine") or 1)
        if body and not doubt and lk.get("RuleID") in ("generic-api-key", "jwt") and in_example(file, body, at):
            doubt = EXAMPLE  # the same question as for the files of today
        candidates.insert(
            0,
            {
                "file": file,
                "line": lk.get("StartLine"),
                "commit": c,
                "date": (lk.get("Date") or "")[:10],
                "kind": None,
                "text": text,
                "rule": lk.get("RuleID"),
                "doubt": doubt,
            },
        )
    # 3. only what is no longer in the files: a password still there is the current scan's finding
    current: dict = {}
    keep: dict = {}
    for cand in candidates:
        f = cand["file"]
        if f not in current:
            try:
                current[f] = {ln.strip() for ln in (root / f).read_text(encoding="utf-8", errors="ignore").splitlines()}
            except OSError:
                current[f] = set()
        line = cand.pop("text").strip()
        if line and line in current[f]:
            continue
        key = (f, hashlib.sha256(line.encode()).hexdigest() if line else f"{cand['commit']}:{cand['line']}")
        if key not in keep or (keep[key]["kind"] and cand["kind"] is None):
            keep[key] = cand  # one per line; Gitleaks' finding first
    out["found"] = [{**v, "commit": (v["commit"] or "")[:8], "commit_full": v["commit"] or ""} for v in keep.values()][
        :100
    ]
    out["commits_read"] = read
    older = total - read
    parts = []
    if cut == "time":
        parts.append(f"the time limit was reached after {read} commit{'s' if read != 1 else ''}")
    elif cut == "size":
        parts.append(f"the size limit was reached after {read} commit{'s' if read != 1 else ''}")
    if older > 0 and not cut:
        parts.append(f"{older} older commit{'s' if older != 1 else ''} not read (limit {max_commits})")
    if shallow:
        parts.append("older commits were not fetched with this copy")
    if leaks is None and read:
        parts.append("Gitleaks did not read the history, so only this scan's own password rule did")
    out["left_out"] = "; ".join(parts)
    out["state"] = "partial" if parts else "complete"
    if not read:
        out["state"] = "none"
    branch = "the checked-out branch"
    out["said"] = (
        f"Old versions: {read} of {total} commit{'s' if total != 1 else ''} of {branch} read"
        + (f" ({out['left_out']})" if out["left_out"] else "")
        + ". Other branches and tags were not read."
        if read
        else "Old versions could not be read in time, so a deleted password could not be confirmed."
    )
    return out


def _inspect(
    root,
    progress,
    max_files,
    time_budget_s,
    secrets,
    only=None,
    name_hint="",
    own_types=None,
    old=None,
    alone=False,
    apart=None,
):
    rp = rulepack.load()
    endpoints = {k: re.compile(v, re.I) for k, v in rp["patterns"]["endpoints"].items()}
    meta = rp["pii"]["categories"]
    review_types = {k for k, v in meta.items() if v.get("review")}

    signals = defaultdict(list)
    inventory = defaultdict(lambda: {"count": 0, "files": set(), "fields": set()})
    more = defaultdict(lambda: {"count": 0, "files": set(), "fields": set()})
    values = defaultdict(list)
    own = json.dumps(own_types or [], sort_keys=True)
    found = defaultdict(bool)  # codebase-level pattern presence
    found_at = {}  # where each control indicator was first seen: "file:line"
    ctrl = defaultdict(list)  # control -> places where its word or a setting was seen, with values read
    route_ctx = []  # text near route definitions
    route_at = []  # file:line of each route_ctx entry
    files_scanned = 0
    parsed = {"python": 0, "python_failed": 0}
    flows = []  # personal-data field -> sink (log, third-party, storage), file:line
    loc = 0
    checked_lines = 0
    paths = []

    from .. import live

    not_shared = {_location(f): why for f, why in (apart or {}).items()}
    sample_signals = defaultdict(list)
    left_out: dict = defaultdict(int)  # rule -> finds beyond MAX_PER_RULE: counted, and said
    # The file being read, as reported and whether it is a test or sample file. Decided on the real path: a reported
    # path can be "[redacted]" (for example a 32-character test name), which would hide that it is a test file.
    current = {"rel": None, "sample": False, "doc": False}

    def add(rule, evidence, confidence=None, sample=None, doc=None):
        if rule == "CODE-SEC-003" and not evidence.get("history") and (why := not_shared.get(evidence.get("file"))):
            confidence = "Possible"
            evidence = {**evidence, "reason": why, **({"apart": True} if why == GIT_IGNORES else {})}
        own = set(evidence.get("categories") or ())
        if own and own <= review_types:
            # caste, religion, income, pregnancy, mental health only: "please check", never Failed (stage A)
            confidence = "Possible"
            evidence = {**evidence, "weak": True, "reason": REVIEW_REASON}
        if sample is None:
            sample = current["sample"] and evidence.get("file") == current["rel"]
        if doc is None:
            doc = (current["doc"] and evidence.get("file") == current["rel"]) or is_doc(evidence.get("file"))
        counted = rule in ("CODE-SEC-001", "CODE-SEC-003") and doc and (sample or is_sample(evidence.get("file")))
        if counted:
            # Documentation and examples (A1, decision 6c): a value or a key there counts, as Needs review only
            sample = False
            confidence = "Possible"
            evidence = {
                **evidence,
                "reason": "Found in documentation or examples. Such values are often made up: confirm, and remove real ones.",
            }
        if not counted and (
            sample or evidence.get("example") or evidence.get("apart") or is_sample(evidence.get("file"))
        ):
            # never Confirmed: listed as Needs review under Test and sample data
            if len(sample_signals[rule]) < MAX_PER_RULE:
                sample_signals[rule].append(
                    {"rule_id": rule, "evidence": {**evidence, "sample": True}, "confidence": "Possible"}
                )
            return
        sig = {"rule_id": rule, "evidence": evidence, **({"confidence": confidence} if confidence else {})}
        kept = signals[rule]
        weaker = None
        if len(kept) >= MAX_PER_RULE and confidence != "Possible":  # a proven find takes the place of a possible one
            weaker = next((i for i in range(len(kept) - 1, -1, -1) if kept[i].get("confidence") == "Possible"), None)
        if len(kept) >= MAX_PER_RULE:
            left_out[rule] += 1
        if weaker is not None:
            del kept[weaker]
        if len(kept) < MAX_PER_RULE:
            kept.append(sig)
            if evidence.get("line"):  # a located signal is worth showing while the scan runs
                live.emit(rule, f"{evidence.get('file')}:{evidence.get('line')}", "code")

    framework_at = None  # first route-framework location outside test and sample files
    unparsed: dict = defaultdict(int)  # language -> files of the organisation's own that were not parsed
    joins: dict = {k: [] for k in JOINED}
    dynamic_calls = 0  # PHP and C# calls by a name built while running: could not confirm
    api_calls: list[dict] = []
    pf: dict = {k: [] for k in ("functions", "protections", "schemas", "routes", "writes", "audit_reg", "urls")}
    pf["encrypted"], pf["scheduled"], pf["commands"] = [], set(), {}
    pf["access_mw"], pf["viewsets"], pf["stage_c"], pf["central_login"] = [], [], [], []
    sentry_hits: list = []

    not_read: list = []  # files of the organisation's own that could not be read (too big, or a format not read)
    selected, over_limit = select_files(root, max_files, only, not_read)
    big_sources = 0
    partly_read: list = []
    t0 = time.monotonic()
    timed_out = False
    next_update = t0
    worker_notes: list[str] = []
    end = t0 + time_budget_s if time_budget_s else None
    with closing(_file_results(root, selected, worker_notes, own, end, alone)) as results:
        for index, (_p, res) in enumerate(results, 1):
            now = time.monotonic()
            if time_budget_s and now - t0 > time_budget_s:
                timed_out = True
                break
            if now >= next_update:
                progress(f"Analyzing file {index:,} of {len(selected):,} · Personal data, logs and API routes")
                next_update = now + 1
            if res is None:  # locked by another program, or no right to read it
                not_read.append((_p.relative_to(root).as_posix(), "it could not be opened"))
                continue
            if res.get("late"):
                timed_out = True
                break
            if res.get("slow") or res.get("unread"):
                not_read.append((_p.relative_to(root).as_posix(), res.get("unread") or "it took too long to read"))
                continue
            # Replay what the file contributed, in the order the file was read: results match a one-by-one read.
            paths.append(res["path"])
            rel = res["rel"]
            current.update(rel=rel, sample=res["sample"], doc=is_doc(res["path"]))
            if not res["sample"]:
                big_sources += int(bool(res.get("big_source")))
                if res.get("partial"):
                    partly_read.append(rel)
            files_scanned += 1
            loc += res["lines"]
            checked_lines += res["checked"]
            for k, v in res["parsed"].items():
                parsed[k] = parsed.get(k, 0) + v
            for rule, evidence, confidence in res["adds"]:
                add(rule, evidence, confidence)
            for k, at in res["found"].items():
                if not found[k]:
                    found[k] = True
                    found_at[k] = at
            for k, hits in res.get("controls", {}).items():
                if len(ctrl[k]) < 20:
                    ctrl[k] += hits
            for part, whole in ((res["inventory"], inventory), (res["more"], more)):
                for c, (n, fields) in part.items():
                    inv = whole[c]
                    inv["count"] += n
                    inv["fields"].update(fields)
                    if len(inv["files"]) < 5:
                        inv["files"].add(rel)
            for c, places in res["values"].items():
                values[c] += places
            for text, at in res["routes"]:
                route_ctx.append(text)
                route_at.append(at)
                found["routes"] = True
            framework_at = framework_at or res["framework_at"]
            flows += res["flows"]
            sentry_hits += res.get("sentry", [])
            api_calls += [{**x, "file": rel} for x in res.get("calls") or ()]
            if res.get("stage_c"):
                pf["stage_c"].append((rel, res["stage_c"]))
            got = res.get("proofs") or {}
            for k in ("functions", "protections", "schemas", "routes"):
                pf[k] += [{**x, "file": rel} for x in got.get(k, ())]
            pf["writes"] += [(n, f"{rel}:{ln}") for n, ln in got.get("writes", ())]
            pf["audit_reg"] += got.get("audit_reg", [])
            if got.get("access_mw"):
                pf["access_mw"].append(rel)
            if got.get("central_login"):
                pf["central_login"].append(rel)
            pf["viewsets"] += got.get("viewsets", [])
            pf["urls"] += [(u, h, rel) for u, h in got.get("urls", ())]
            pf["encrypted"] += got.get("encrypted", [])
            pf["scheduled"].update(got.get("scheduled", ()))
            if got.get("command"):
                pf["commands"][rel] = got["command"]
            suffix_ = Path(res["path"]).suffix.lower()
            if not res["sample"] and (lang := UNPARSED.get(suffix_)) and not syntax.supported(suffix_):
                unparsed[lang] += 1  # PHP and C# are read by syntax tree when their parsers are installed
            dynamic_calls += res.get("dynamic", 0)
            if not res["sample"]:
                for k, got_ in (res.get("joins") or {}).items():
                    joins[k] += [(rel, x) for x in got_]

    helpers = {name: f"{f}:{line}" for f, (name, line) in joins["weak_helpers"] if len(name) > 2}
    for f, (name, line) in joins["secret_calls"]:
        if name in helpers and f"{f}:{line}" != helpers[name]:
            told = f"{name}() is given a password, and it uses MD5 or SHA-1 ({helpers[name]})"
            add("CODE-SEC-004", {"file": f, "line": line, "categories": [], "snippet": told})

    loggers = {name: f"{f}:{line}" for f, (name, line) in joins["log_helpers"]}
    for f, (name, line, cats) in joins["given"]:  # a function of the project that writes what it is given to a log file
        if name in loggers and f"{f}:{line}" != loggers[name]:
            told = f"{name}() is given {', '.join(cats) or 'a whole record'}, and it writes to a log file ({loggers[name]})"
            add("CODE-SEC-002", {"file": f, "line": line, "categories": cats, "snippet": told})

    # a function of the project that hands what it is given to a logger. Only when its name stands for one function: in
    # another file "save" can be something else
    named = pf["named"] = Counter(name for _, name in joins["defined"])
    wrappers = {name: f"{f}:{line}" for f, (name, line) in joins["log_wrappers"] if named[name] <= 1}
    for f, (name, line, cats) in joins["given"]:
        if name in wrappers and name not in loggers and f"{f}:{line}" != wrappers[name]:
            told = f"{name}() is given {', '.join(cats) or 'a whole record'}, and it writes to a log ({wrappers[name]})"
            add("CODE-SEC-002", {"file": f, "line": line, "categories": cats, "snippet": told})

    seen_flow = set()
    # test code does not show how production data moves
    flows = [{k: v for k, v in f.items() if k != "_sample"} for f in flows if not f["_sample"]]
    for f in flows:
        key = (f["file"], f["line"], f["field"], f["sink"])
        if key in seen_flow:
            continue
        seen_flow.add(key)
        where = {"file": f["file"], "line": f["line"], "categories": [f["category"]] if f.get("category") else []}
        if f["sink"] == "third-party":
            add("CODE-TP-002", {**where, "snippet": f"{f['field']} → {f['call']} (third-party)"})
        elif f["sink"] == "storage":
            add("CODE-INV-001", {**where, "snippet": f"{f['field']} → {f['call']} (storage)"})

    sentry_note = None
    if sentry_hits:
        major = _sentry_major(root)
        h = sentry_hits[0]
        if major is None:
            sentry_note = (
                f"Sentry is set up at {h['file']}:{h['line']}, but its version could not be read, "
                "so what it sends about people is not known."
            )
        for h in sentry_hits[:3]:
            reason = None
            if major is not None and major >= 3 and not h["data_collection"]:
                reason = (
                    f"Sentry SDK {major} is set up at {h['file']}:{h['line']} without a data_collection setting; "
                    "from version 3 it sends details about users by default."
                )
            elif major is not None and major < 3 and h["send_default_pii"]:
                reason = (
                    f"Sentry is set up at {h['file']}:{h['line']} with send_default_pii=True, so it sends details "
                    "about users such as IP addresses and user IDs."
                )
            if reason:
                add("CODE-TP-002", {"file": h["file"], "line": h["line"], "snippet": reason, "reason": reason})

    # Gitleaks (OSS) for secrets
    skipped = set()
    errors = []
    progress("Reviewing repository controls")
    if not secrets.done():
        progress(f"{files_scanned:,} files analyzed · Finishing the credential check")
    try:
        leaks = secrets.result()
        why = "Gitleaks not available or failed - secret scanning skipped"
    except TimeoutError:
        leaks, why = None, "Gitleaks stopped at its time limit - secret scanning not checked"
    unproven = {}  # what the scan could not read or follow: one sentence per check, never a pass (A1 contract)
    if leaks is None:
        skipped.add("CODE-SEC-003")
        errors.append(why)
        unproven["CODE-SEC-003"] = (
            "Gitleaks did not run, so keys and passwords committed to the code were not searched for in full."
            if "stopped" not in why
            else "Gitleaks stopped at its time limit, so keys and passwords were not searched for in full."
        )
    else:
        for l in leaks:
            where = _rel(root, l.get("File", ""))
            text = _lines_of(root / where)
            doubt = secret_doubt(text, l, _is_program(where), where)
            if doubt == "no":
                continue
            # the key of a provider in its own form (sk_live_..., AKIA...) is real until somebody shows that it is not
            if not doubt and l.get("RuleID") in ("generic-api-key", "jwt") and in_example(where, text, l["StartLine"]):
                doubt = EXAMPLE
            sample = is_sample(where)
            label = "example key" if sample else "secret redacted"  # docs and mocks carry sample keys
            e = {"file": _location(where), "line": l.get("StartLine"), "snippet": f"[{label}] ({l.get('RuleID')})"}
            if why_not := l.get("excused"):  # perhaps judged by a developer, perhaps hidden: a person decides
                e["snippet"] += f": {why_not}"
                e["reason"] = "Somebody marked this as no secret. Please check that it is none, or that it was changed."
            elif doubt:
                e["reason"] = doubt
            unsure = why_not or doubt
            add("CODE-SEC-003", e, confidence="Possible" if unsure else None, sample=sample, doc=is_doc(where))

    history = old.result() if old is not None else {"state": "absent", "said": "", "found": []}
    for h in history["found"]:
        f = _location(h["file"])
        what = f"a key ({h['rule']})" if h.get("rule") else "a password"
        add(
            "CODE-SEC-003",
            {
                "file": f,
                "line": h["line"],
                "commit": h["commit"],
                "commit_full": h.get("commit_full") or "",  # the link opens the version that holds it
                "date": h["date"],
                "history": True,
                "snippet": f"{what.capitalize()} is only in old versions of {f} (commit {h['commit']}, {h['date']}); the "
                "files no longer hold it (value not kept). Change it.",
                "reason": h.get("doubt") or _OLD_FIX,
            },
            confidence="Possible" if h.get("doubt") else h["kind"],
            sample=is_sample(h["file"]),
            doc=is_doc(h["file"]),
        )
    progress("Reviewing third-party libraries and tracking SDKs")
    # SDKs from manifests
    sdks = []
    for m in rp["sdks"]["manifests"]:
        for mp in list(root.glob(m)) + list(root.glob(f"*/{m}")) + list(root.glob(f"*/*/{m}")):
            if any(s in mp.parts for s in (*SKIP_DIRS, "vendor")):
                continue
            txt = mp.read_text(encoding="utf-8", errors="ignore").lower()
            for s in rp["sdks"]["sdks"]:
                if s["match"].lower() in txt and s["name"] not in {x["name"] for x in sdks}:
                    sdks.append({**s, "manifest": _location(mp.relative_to(root).as_posix())})
    for s in sdks:
        add("CODE-TP-001", {"file": s["manifest"], "snippet": f"{s['name']} ({s['kind']})"})

    progress("Checking consent, retention, access and deletion controls")
    has_pii = bool(inventory)
    sensitive = [c for c in inventory if meta[c].get("sensitive")]
    child = "CHILD" in inventory

    inside = submodules(root)  # other repositories that this one points to: not downloaded, so not read
    # PR mode cannot prove a control is absent
    truncated = bool(over_limit or timed_out or only is not None or inside)
    passes = {}  # rule -> evidence of a found control (code location), shown as the reason a check passed
    unread = set()  # absence cannot be concluded from part of the codebase: Not Tested, never Failed

    def place(h):
        return f"{h['file']}:{h['line']}"

    def warn(rule, h, reason, weak=False, seen=False):
        add(
            rule,
            {
                "file": h["file"],
                "line": h["line"],
                "snippet": reason,
                "reason": reason,
                **({"weak": True} if weak else {}),
                **({"found": True} if seen else {}),  # all parts are there: a person confirms that it works
            },
        )

    def absent(rule, flag, condition=True, msg=""):
        """A control found in the code is Needs Review with "found": a person confirms that it works. Only a value that
        was read can pass (logs kept a year or more). A setting that switches it off is a warning sign; a word or a part
        of a control is a weak sign, with what is missing; nothing at all is the usual gap."""
        if not condition:
            skipped.add(rule)
            return
        hits = ctrl.get(flag, [])
        offs = [h for h in hits if h.get("off")]
        for h in offs[:5]:
            warn(rule, h, f"{CONTROL_OFF[flag]} at {place(h)}.")
        if offs:
            return
        whole, partial = proven.get(rule, (None, None))
        if whole:
            warn(rule, {"file": whole[1], "line": whole[2]}, whole[0], weak=True, seen=True)
            return
        if partial:
            warn(rule, {"file": partial[1], "line": partial[2]}, partial[0], weak=True)
            return
        if flag == "log_retention":
            read = [h for h in hits if h.get("days") is not None]
            short = [h for h in read if h["days"] < 365]
            for h in short[:5]:
                assumed = f" (assuming {h['assumed']})" if h.get("assumed") else ""
                warn(
                    rule,
                    h,
                    f"Logs are kept for {_span(h['days'])} at {place(h)}{assumed}. "
                    "Rule 6(1)(e) asks for at least one year.",
                )
            if short:
                return
            if read and truncated:
                unread.add(rule)
                return
            if read:
                passes[rule] = (
                    "Logs are kept for at least one year: "
                    + ", ".join(f"{_span(h['days'])} at {place(h)}" for h in read[:3])
                    + "."
                )
                return
        if hits:
            h = hits[0]
            said = (
                f"The word '{h['word']}' appears at {place(h)}."
                if h.get("word")
                else f"A setting at {place(h)} has a number with no unit that could be read."
            )
            warn(rule, h, f"{said} {CONTROL_NEEDS[rule]}", weak=True)
            return
        if truncated:
            unread.add(rule)
        else:
            add(rule, {"file": "(codebase)", "snippet": msg})

    proven = _control_proofs(pf, {c for c in inventory if meta[c].get("sensitive")}, _file_rules()[1].classify)
    asked = {**_more_code_checks(pf), **code_more.decide(pf["stage_c"])}  # proposed checks (stages B and C)
    asked = {rid: x for rid, x in asked.items() if rid in rp["rules"]}
    nothing_to_ask: list[str] = []  # checks that only ask, and saw nothing to ask about
    for rid, x in asked.items():
        for ev in x["hits"]:
            add(rid, ev, confidence="Possible")
        if not x["hits"]:
            unproven[rid] = x["said"]
            if not x["could_not_confirm"]:
                nothing_to_ask.append(rid)
    absent(
        "CODE-SEC-005",
        "masking_crypto",
        bool(sensitive),
        "Sensitive fields found ("
        + ", ".join(meta[c]["label"] for c in sensitive)
        + ") but no encryption/masking code",
    )
    absent("CODE-SEC-006", "audit_log", has_pii, "No audit/access logging found")
    absent("CODE-SEC-007", "log_retention", has_pii, "No log retention configuration found")
    absent("CODE-CON-001", "consent_model", has_pii, "No consent records/model found")
    absent("CODE-RET-001", "deletion", has_pii, "No deletion/retention logic found")
    kids = ", ".join(sorted(inventory["CHILD"]["fields"])[:4]) if child and "CHILD" in inventory else ""
    kids = f" (names in the code: {kids})" if kids else ""
    absent("CODE-CHD-001", "age_gate", child, f"Child/guardian data found{kids} but no age-gate or parental consent")
    if child:
        tracking = [s["name"] for s in sdks if s.get("tracking")]
        if tracking:
            add(
                "CODE-CHD-002",
                {"file": "(dependencies)", "snippet": f"Tracking SDKs with child data{kids}: " + ", ".join(tracking)},
            )
    else:
        skipped.add("CODE-CHD-002")

    api = found["routes"] and has_pii
    for rule, rx in endpoints.items():
        if not api:
            skipped.add(rule)
            continue
        whole, partial = proven.get(rule, (None, None))
        if whole:
            warn(rule, {"file": whole[1], "line": whole[2]}, whole[0], weak=True, seen=True)
            continue
        n = next((n for n, c in enumerate(route_ctx) if rx.search(c)), None)
        if partial:
            warn(rule, {"file": partial[1], "line": partial[2]}, partial[0], weak=True)
            continue
        if n is None:
            if truncated:
                unread.add(rule)
            else:
                add(
                    rule,
                    {
                        "file": "(API routes)",
                        "snippet": "No address for this was recognised among the routes. It may have a name that the scan does not know",
                    },
                )
            continue
        # A route whose name fits is a weak sign only: its handler may do something else, or nothing (Rule 14)
        m = rx.search(route_ctx[n])
        file, _, line = route_at[n].rpartition(":")
        warn(
            rule,
            {"file": file, "line": int(line) if line.isdigit() else None},
            f"A route at {route_at[n]} matches '{m.group(0)[:40] if m else ''}', but the scan did not confirm "
            f"that it {ROUTE_DOES[rule]}.",
            weak=True,
        )

    # A library or SDK: consent, rights and deletion are the services' duty, not the library's (owner rule).
    guess = repo_kind(root, framework_at, name_hint)
    kind = (
        guess
        if guess["kind"] != "library" or guess["sure"]
        else {
            "kind": "service",
            "reason": "Treated as a service: " + ", ".join(guess["reasons"]) + ", but not sure it is a library",
        }
    )
    na_reasons = {}
    if kind["kind"] == "library" and only is None:
        found_why = kind["reason"][len("Library or SDK: ") :]
        why = (
            f"Does not apply to a library or SDK. Found {found_why}. "
            "The services that use it record consent, answer rights requests and delete data: scan those."
        )
        for rule in [*endpoints, "CODE-CON-001", "CODE-RET-001", *asked]:
            if rule.startswith(LIBRARY_NA):
                signals.pop(rule, None)
                unproven.pop(rule, None)
                passes.pop(rule, None)
                unread.discard(rule)
                skipped.add(rule)
                na_reasons[rule] = why

    for c, v in more.items():  # added only now: these names never decide whether a check applies
        inventory[c]["count"] += v["count"]
        inventory[c]["fields"] |= v["fields"]
        inventory[c]["files"] = set(sorted(inventory[c]["files"] | v["files"])[:5])
    from ..datatypes import categories

    meta = categories(own_types or [])
    inv_list = [
        {
            "category": c,
            "label": meta[c]["label"],
            "sensitive": bool(meta[c].get("sensitive")),
            "child": bool(meta[c].get("child")),
            "occurrences": v["count"],
            "fields": sorted(v["fields"])[:10],
            "files": sorted(v["files"]),
        }
        for c, v in sorted(inventory.items(), key=lambda x: -x[1]["count"])
    ]
    review_found = [x for x in inv_list if x["category"] in review_types]
    if review_found and "CODE-INV-002" in rp["rules"]:  # proposed check: on once the reviewer adds it to rules.yaml
        signals["CODE-INV-002"].append(
            {
                "rule_id": "CODE-INV-002",
                "confidence": "Possible",
                "evidence": {
                    "file": "(codebase)",
                    "categories": [x["category"] for x in review_found],
                    "snippet": "Fields about "
                    + ", ".join(f"{x['label'].lower()} ({', '.join(x['fields'][:3])})" for x in review_found)
                    + ". Please check that you need them, say why in your notice and limit who can read them.",
                    "where": [f for x in review_found for f in x["files"]][:5],
                    "weak": True,
                    "reason": REVIEW_REASON,
                },
            }
        )
    elif "CODE-INV-002" in rp["rules"]:
        unproven["CODE-INV-002"] = (
            "No field for caste, religion, income, pregnancy or mental health was seen by its name. "
            "This is not proof that there is none."
        )
        nothing_to_ask.append("CODE-INV-002")
    executed = {}
    if timed_out:
        errors.append(
            f"Time limit of {time_budget_s} s reached: {files_scanned} of {len(selected)} selected files were read"
        )

    for rule, n in left_out.items():
        if signals.get(rule):
            signals[rule][-1]["evidence"]["more"] = n

    def apart(rule):  # matches in test and sample files are reported separately and never scored
        n = len(sample_signals.get(rule, ()))
        return (
            f"; {n} match{'es' if n != 1 else ''} in test and sample files listed separately, not scored" if n else ""
        )

    if checked_lines and not truncated:
        read = f"{checked_lines} non-empty lines across {files_scanned} files"
        executed["CODE-SEC-001"] = (
            f"No validated identifier patterns outside test and sample files ({read} read)"
            if sample_signals.get("CODE-SEC-001")
            else f"No validated identifier patterns in {read}"
        ) + apart("CODE-SEC-001")
    if not truncated and files_scanned:
        if not signals.get("CODE-SEC-002"):
            executed["CODE-SEC-002"] = (
                f"No logging call and no write to a log file passes personal data in {files_scanned} files"
                + (f" ({parsed['python']} Python files checked by syntax tree)" if parsed["python"] else "")
                + apart("CODE-SEC-002")
            )
        if not signals.get("CODE-SEC-004"):
            executed["CODE-SEC-004"] = (
                f"No MD5 or SHA-1 hashing of passwords or personal fields in {files_scanned} files"
                + apart("CODE-SEC-004")
            )
    for rule, why in passes.items():
        if not signals.get(rule):
            executed[rule] = why
    tree_files = sum(parsed.get(k, 0) for k in ("javascript", "typescript", "tsx", "java", "go")) + parsed["python"]
    if not truncated and tree_files and not signals.get("CODE-TP-002"):
        executed["CODE-TP-002"] = (
            f"No personal-data field reaches a third-party SDK or API call in {tree_files} files read by syntax tree"
            + apart("CODE-TP-002")
        )
    # What the scan could not read or follow is never a pass (stage A1, contract): one sentence per check
    if not_read or partly_read:
        names = [f"{_location(f)} ({why})" for f, why in not_read[:3]] + [
            f"{f} (read in part)" for f in partly_read[:2]
        ]
        more_n = len(not_read) + len(partly_read) - len(names)
        executed.pop("CODE-SEC-001", None)
        unproven["CODE-SEC-001"] = (
            f"{_count(len(not_read) + len(partly_read), 'own')} could not be searched for identifiers: "
            + ", ".join(names)
            + (f" and {more_n} more" if more_n > 0 else "")
            + "."
        )
    # A code file that was left out may hold anything: the checks that read code say so too, and never pass
    left_out = [(f, why) for f, why in not_read if _is_program(f) and not is_sample(f)]
    for rule, what in FLOW_CHECKS if left_out else ():
        if not signals.get(rule):
            executed.pop(rule, None)
            unproven[rule] = (
                f"{_count(len(left_out), 'code')} {'were' if len(left_out) != 1 else 'was'} not read for {what}: "
                + ", ".join(f"{_location(f)} ({why})" for f, why in left_out[:3])
                + "."
            )
    if unparsed or parsed["python_failed"] or big_sources:
        parts = [_count(n, lang) for lang, n in sorted(unparsed.items())]
        if parsed["python_failed"]:
            parts.append(_count(parsed["python_failed"], "Python") + " that could not be parsed")
        if big_sources:
            parts.append(_count(big_sources, "source") + " over 2 MB")
        total = sum(unparsed.values()) + parsed["python_failed"] + big_sources
        listing = " and ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts)
        for rule, what in FLOW_CHECKS:
            if not signals.get(rule):
                executed.pop(rule, None)
                unproven[rule] = f"{listing} {'were' if total != 1 else 'was'} not read for {what}."
    for sink, rule, what in (
        ("third-party", "CODE-TP-002", "sends data to another company"),
        ("log", "CODE-SEC-002", "writes data to a log"),
    ):
        at = {kind: [] for kind in ("", "data", "name")}
        for f, c in joins["open_calls"]:
            if c["sink"] == sink:
                at[c.get("file", "")].append(f"{f}:{c['line']}")
        if any(at.values()) and rule in executed:
            executed.pop(rule)
            unproven[rule] = " ".join(
                _open_places(found, *said)
                for found, said in (
                    (at[""], (what, "the scan could not see what is in it")),
                    (at["data"], ("adds text to a file that is used as a log", "the scan could not see what is in it")),
                    (
                        at["name"],
                        ("writes personal data to a file", "the scan could not see whether that file is a log"),
                    ),
                )
                if found
            )
    if dynamic_calls:  # call_user_func, $this->$method(), reflection: where the data goes is decided while running
        for rule in ("CODE-SEC-002", "CODE-TP-002"):
            if not signals.get(rule):
                executed.pop(rule, None)
                said = (
                    f"{dynamic_calls} place{'s' if dynamic_calls != 1 else ''} call code by a name built while the "
                    "program runs (call_user_func, reflection): personal data passed there could not be followed."
                )
                unproven[rule] = (unproven[rule] + " " + said) if unproven.get(rule) else said
    if sentry_note and not signals.get("CODE-TP-002"):
        executed.pop("CODE-TP-002", None)
        unproven["CODE-TP-002"] = sentry_note
    if leaks is not None and not signals.get("CODE-SEC-003") and files_scanned:
        executed["CODE-SEC-003"] = (
            "Gitleaks completed on the working tree without a match"
            if not leaks
            else "Gitleaks found no secret outside test, sample and documentation files" + apart("CODE-SEC-003")
        ) + (f". {history['said']}" if history.get("said") else "")
        if history["state"] == "none":  # a clone without its history: a deleted password could still be there
            executed.pop("CODE-SEC-003", None)
            unproven["CODE-SEC-003"] = (
                "The current files hold no password or key, but old versions could not be read. "
                + history["said"]
                + " Could not confirm."
            )
    if inside:
        said = f"{inside} other {'repositories' if inside != 1 else 'repository'} inside this one"
        errors.append(f"Not read: {said} (Git submodules). To check that code too, scan it as its own repository.")
        for rule in ("CODE-SEC-001", "CODE-SEC-003", *(r for r, _what in FLOW_CHECKS)):
            if not signals.get(rule):
                executed.pop(rule, None)
                more = f"{said} {'were' if inside != 1 else 'was'} not read."
                unproven[rule] = f"{unproven[rule]} {more}" if unproven.get(rule) else more
    return {
        "executed": executed,
        # what was not read may hold the code that a check is about
        "inapplicable": set() if inside else skipped - {"CODE-SEC-003"},
        "inapplicable_reasons": na_reasons,
        "unproven": unproven,
        "nothing_to_ask": nothing_to_ask,
        "signals": _with_code(root, [s for v in signals.values() for s in v], _file_rules()[1], flows),
        "sample_signals": [s for v in sample_signals.values() for s in v],
        "skipped": skipped | unread,
        "errors": errors,
        "inventory": {
            "pii_fields": inv_list,
            "values": [  # types and places only: the values are never kept
                {"category": c, "label": meta[c]["label"], "count": len(at), "where": at[:5]}
                for c, at in sorted(values.items())
            ],
            "sdks": sdks,
            "kind": {k: guess[k] for k in ("kind", "reasons", "sure")},  # the guess, for a question on screen
            "owners": _owners(root, {s["evidence"].get("file") for v in signals.values() for s in v}),
            "looked": _looked(
                paths,
                [*partly_read, *(f for f, _why in not_read)],
                whole=only is None and not timed_out and not over_limit and len(selected) < MAX_FILES,
            ),
            "flows": [dict(t) for t in {tuple(sorted(f.items())) for f in flows}][:300],
            "api": calls.kept(_all_routes(pf), api_calls, bool(pf["schemas"] or pf["writes"])),  # who calls whom
        },
        "stats": {
            "scope_hash": digest([sorted(paths), max_files]),
            "files_limit": max_files,
            "files_over_limit": over_limit,
            "timed_out": timed_out,
            "python_parsed": parsed["python"],
            "python_parse_failed": parsed["python_failed"],
            "syntax_parsed": {k: v for k, v in parsed.items() if k not in ("python", "python_failed")},
            "checked_lines": checked_lines,
            "files_scanned": files_scanned,
            "lines": loc,
            "has_api_routes": bool(found["routes"]),
            "history": {k: v for k, v in history.items() if k != "found"},
            **(
                {"more_checks": {rid: {k: x[k] for k in ("checked", "could_not_confirm")} for rid, x in asked.items()}}
                if asked
                else {}
            ),
            "repo_kind": {k: v for k, v in kind.items() if k in ("kind", "reason")},
            "sample_files": sum(map(is_sample, paths)),
            # honest scope (brief §7): every supported file in scope, read or not
            "files_in_scope": len(selected) + over_limit,
            **({"worker_notes": worker_notes} if worker_notes else {}),
        },
    }


def _with_code(root: Path, signals: list, clf, flows) -> list:
    """Beside each finding on a line: a few lines of code with every possible value hidden (excerpt.py)."""
    from . import excerpt

    try:
        excerpt.attach(
            root, [s for s in signals if not s["rule_id"].startswith(("CODE-INV", "CODE-TP-001"))], clf.classify, flows
        )
    except Exception:  # the lines are a help for the reader; a finding never depends on them
        pass
    return signals


LISTED = 5_000  # files whose names a result keeps; with more, a missing line of code is "Not checked again"


def _looked(read: list[str], not_read: list[str], whole: bool) -> dict:
    """Which files were read, so that a later scan can say "Fixed" only about a file that it read again (issues.py).
    all: every file of the code is in one of the two lists, so a file in neither of them is not there."""
    unread = sorted(set(not_read))
    if len(read) + len(unread) > LISTED:
        return {"read": [], "unread": [], "all": False}
    return {"read": sorted({str(f) for f in read} - set(unread)), "unread": unread, "all": whole}


def _owners(root: Path, files) -> dict[str, str]:
    """{file: "@organisation/team"} from CODEOWNERS, for the files with a finding. Teams only: a person's user name or
    email address there is personal data, and is not kept."""
    listed = next(
        (root / p for p in ("CODEOWNERS", ".github/CODEOWNERS", "docs/CODEOWNERS") if (root / p).is_file()), None
    )
    if not listed or listed.is_symlink():
        return {}
    rules = []
    for line in listed.read_text(encoding="utf-8", errors="ignore").splitlines()[:2000]:
        rule, *who = line.split("#")[0].split() or [""]
        if rule and not rule.startswith("["):
            rules.append((_owner_rule(rule), next((w for w in who if re.fullmatch(r"@[\w.-]+/[\w.-]+", w)), "")))
    out = {}
    for f in filter(None, files):
        team = next((who for rx, who in reversed(rules) if rx.match(f)), "")  # the last rule that fits counts
        if team:
            out[f] = team
    return out


def _owner_rule(rule: str) -> re.Pattern:
    """A CODEOWNERS pattern: like .gitignore, "/" at the start or inside ties it to the root, "*" stays in one folder."""
    tied = "/" in rule.rstrip("/")
    body = (
        re.escape(rule.strip("/"))
        .replace(r"\*\*/", "(?:.*/)?")
        .replace(r"\*\*", ".*")
        .replace(r"\*", "[^/]*")
        .replace(r"\?", "[^/]")
    )
    return re.compile(
        ("" if tied else "(?:.*/)?")
        + body
        + ("/.*" if rule.endswith("/") else "$" if rule.endswith("/*") else "(?:/.*)?$")
    )


def _copy_tree(src: str, dest: str) -> None:
    """Snapshot a local folder: the same files as shutil.copytree (links kept as links, skipped folders left out),
    with up to 8 files copied at once. On Windows, creating files one at a time is most of a local scan's time."""
    with ThreadPoolExecutor(max_workers=8) as pool:
        copies = []
        shutil.copytree(
            src,
            dest,
            symlinks=True,
            ignore=lambda folder, names: [n for n in names if skip_dir(os.path.join(folder, n), n)],
            copy_function=lambda s, d: copies.append(pool.submit(shutil.copy2, s, d)),
        )
        for c in copies:
            c.result()  # a file that could not be copied fails the scan, as before


def scan_repo(
    url: str,
    token: str | None = None,
    allow_local: bool = False,
    progress=lambda m: None,
    max_files: int | None = None,
    time_budget_s: int | None = None,
    changed_since: str | None = None,
    own_types: list | None = None,
    access: dict | None = None,
) -> dict:
    """Clone and scan a repository, then delete the checkout. access: see clone()."""
    only = None
    if changed_since:
        if not (allow_local and os.path.isdir(url)):
            raise ValueError("--changed-since works on a local checkout (the CI working copy)")
        only = changed_files(url, changed_since)
    started = time.monotonic()
    # One deadline for the whole scan: the clone may use up to two thirds of it, the reading gets what is left.
    clone_s = min(180, max(15, (time_budget_s or 270) * 2 // 3))
    tmp = tempfile.mkdtemp(prefix="dpdp-repo-")
    try:
        dest = os.path.join(tmp, "repo")
        if allow_local and os.path.isdir(url):  # local path (CLI / tests only, never from the web app)
            _copy_tree(url, dest)
        else:
            token_refused = False
            try:
                more = {"access": access} if access else {}
                clone(url, token, dest, timeout_s=clone_s, history=history_for(max_files), **more)
            except ScanError as e:
                # GitHub answers 401 to an expired, revoked or out-of-scope token even for a public repository,
                # which the owner saw as "Repository not found". Retry once without it: a public repository opens.
                if not token or e.reason != ScanError.reasons["access"]:
                    raise
                if access:  # the account was asked a moment ago, and it could read this repository
                    raise ScanError("connection") from None
                wipe(dest)
                try:
                    clone(
                        url,
                        None,
                        dest,
                        timeout_s=max(5, clone_s - (time.monotonic() - started)),
                        history=history_for(max_files),
                    )
                except ScanError as again:
                    if again.reason == ScanError.reasons["access"]:
                        raise ScanError("token") from None
                    raise
                token_refused = True
        check_size(Path(dest))
        progress("Reading code files")
        name = urlparse(url).path.rstrip("/").removesuffix(".git").split("/")[-1] if "://" in url else Path(url).name
        left = max(5, int(time_budget_s - (time.monotonic() - started))) if time_budget_s else None
        local = allow_local and os.path.isdir(url)  # the copy leaves .git out: read the original folder's history
        result = scan_path(
            Path(dest),
            progress,
            max_files,
            left,
            only,
            name,
            own_types,
            history_commits=history_for(max_files),
            history_root=Path(url) if local else None,
            alone=ALONE.get(),
        )
        if only is not None:
            result["stats"].update(pr_mode=True, changed_since=changed_since, changed_files=len(only))
            result["inapplicable"] = set()  # a diff cannot show that a check does not apply to the codebase
        if not (allow_local and os.path.isdir(url)):
            if token_refused:
                result["errors"].append(
                    "The server refused the access token (expired, revoked or without access to this "
                    "repository); the public repository was read without it"
                )
            sha = subprocess.check_output(["git", "-C", dest, "rev-parse", "HEAD"], text=True, timeout=10).strip()
            if re.fullmatch(r"[a-f0-9]{40}", sha):
                result["stats"]["commit"] = sha
                branch = subprocess.check_output(
                    ["git", "-C", dest, "branch", "--show-current"], text=True, timeout=10
                ).strip()
                # Do not copy arbitrary branch names (which may contain personal data) to reports.
                if branch in {"main", "master", "develop", "development", "staging", "production"}:
                    result["stats"]["branch"] = branch
                elif branch and branch == (access or {}).get(
                    "branch"
                ):  # chosen by a person: shown when it is only a name
                    from ..connections import branch_to_keep

                    result["stats"].update({"branch_hidden": True} if branch_to_keep(branch) else {"branch": branch})
                result["stats"]["scope_hash"] = digest([result["stats"]["scope_hash"], branch])
        return result
    finally:
        wipe(tmp)
