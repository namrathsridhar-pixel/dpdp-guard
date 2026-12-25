"""Is a file that the code writes used as a log? (CODE-SEC-002)

file_put_contents('/tmp/kyc.log', $_POST['aadhaar'], FILE_APPEND) writes a log without any logger. A file counts as a log
when its name or folder says so (log, debug, dump, trace, tmp) or when lines are added to a text file. Exports, uploads,
templates, caches, counters and settings are ordinary files. Only the call and its place are looked at; nothing is run.
"""

from __future__ import annotations

import ast
import re
from typing import NamedTuple


class Write(NamedTuple):
    """One file write: what the code says about the file, whether it adds to it, and the parts of the call with the data."""

    target: str
    append: bool
    data: list


LOG, ORDINARY, UNSURE = "log", "ordinary", "unsure"
_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+")
_LOG_WORD = re.compile(r"^(?:\w*log|\w*logs|logfiles?|loggers?|logging|debug\w*|dumps?|traces?|tracing|stderr|stdout)$")
_NO_LOG = re.compile(r"^(?:\w*blog|\w*catalog|\w*dialog|changelog|analog|prolog|epilog|backlog|datalog)s?$")
_TMP = {"tmp", "temp", "tmpdir", "tempdir"}
_ORDINARY = {
    *(
        "export",
        "exports",
        "exported",
        "upload",
        "uploads",
        "uploaded",
        "download",
        "downloads",
        "cache",
        "caches",
        "cached",
    ),
    *("template", "templates", "view", "views", "config", "configs", "configuration", "setting", "settings", "counter"),
    *("counters", "invoice", "invoices", "report", "reports", "receipt", "receipts", "statement", "statements"),
    *("backup", "backups", "archive", "attachment", "attachments", "document", "documents", "image", "images", "photo"),
    *("photos", "avatar", "avatars", "picture", "pictures", "thumbnail", "fixture", "fixtures", "seed", "seeds"),
    *("session", "sessions", "manifest", "schema", "certificate", "certificates", "key", "keys", "letter", "letters"),
}
_DATA_FILE = set(
    "json xml html htm css scss js mjs ts jsx tsx php py java go cs sql ini cfg conf yaml yml toml env properties lock md rst "
    "pdf doc docx odt rtf xls xlsx ods ppt pptx png jpg jpeg gif svg webp ico mp3 mp4 wav webm zip gz tar tgz bz2 7z rar db "
    "sqlite sqlite3 parquet avro pem crt cer key p12 pfx ics vcf eml tex bib woff woff2 ttf map bin exe jar class so dll".split()
)
_SHEET = {"csv", "tsv"}
_DOWNLOAD = {"export", "exports", "exported", "download", "downloads", "report", "reports", "template", "statement"}
_TEXT = re.compile(r"'([^'\n]*)'|\"([^\"\n]*)\"|`([^`\n]*)`")
_NOT_A_FILE = re.compile(
    r"php://(?:output|memory|temp|input)|OutputStream\(\)|getWriter\(|\bSystem\.|\bConsole\.|\b(?:socket|response|resp|res|"
    r"stringwriter|memorystream|ms|memory|stream|bytes?io|stringio)\b",
    re.I,
)
# What a helper is given to write down; the names of counts, states and errors say that it is something else
OPEN_TEXT = re.compile(
    r"^(?:msg|message|line|lines|text|str|string|entry|info|details?|context|extra|row|item|value|val|buf|buffer|bytes|"
    r"output|log_?(?:line|msg|message|data|entry|text)|record|what|s|m)$",
    re.I,
)


def words(text: str) -> list[str]:
    """kycLog/debug_file.txt -> kyc, log, debug, file, txt."""
    return [w.lower() for w in _WORD.findall(text)]


def judge(target: str, append: bool) -> tuple[str, str]:
    """(LOG, ORDINARY or UNSURE, why) for the words of the code that name the file."""
    if re.search(r"php://(?:stderr|stdout)", target):
        return LOG, "stderr"
    said = words(target)
    names = [a or b or c for a, b, c in _TEXT.findall(target)]
    ends = {m[1].lower() for n in names if (m := re.search(r"\.([A-Za-z0-9]{1,8})$", n.strip()))}
    if ends & {*_SHEET, "pdf", "xls", "xlsx", "docx", "zip"} and set(said) & _DOWNLOAD:
        return ORDINARY, ""  # activity-log-export.csv: a download about a log
    if hit := next((w for w in said if _LOG_WORD.match(w) and not _NO_LOG.match(w)), None):
        return LOG, hit
    if set(said) & _ORDINARY or ends & _DATA_FILE:
        return ORDINARY, ""
    if ends & _SHEET:
        return (UNSURE if append else ORDINARY), ""
    if set(said) & _TMP:
        return LOG, "tmp"
    if append and names:
        return LOG, "lines are added to a text file"
    return UNSURE, ""


def _resolved(text: str, values: dict[str, str], depth: int = 2) -> str:
    """The words for a file with the values of the names in them: LOG_FILE -> LOG_FILE '/var/app.log'."""
    out, bare = text, _TEXT.sub(" ", text)
    for name in dict.fromkeys(re.findall(r"[A-Za-z_]\w*", bare)):
        if depth and name in values and values[name] != text:
            out += " " + _resolved(values[name][:300], values, depth - 1)
    return out[:2000]


# ---------------------------------------------------------------- JavaScript, TypeScript, Java, Go, PHP and C# (syntax tree)
_WRITES = {  # the call -> does it always add to the file?
    "php": {
        "file_put_contents": None,
        "Storage.append": True,
        "Storage.put": False,
        "File.append": True,
        "File.put": False,
        "FileSystem.append": True,
    },
    "js": {"appendFile": True, "appendFileSync": True, "writeFile": None, "writeFileSync": None, "outputFile": None}
    | {"outputFileSync": None},
    "java": {"Files.writeString": None, "Files.write": None, "FileUtils.writeStringToFile": None}
    | {"FileUtils.write": None, "FileUtils.writeLines": None},
    "go": {"os.WriteFile": False, "ioutil.WriteFile": False},
    "c_sharp": {
        f"File.{verb}All{what}{late}": verb == "Append"
        for verb in ("Append", "Write")
        for what in ("Text", "Lines", "Bytes")
        for late in ("", "Async")
    },
}
_OPENS = {
    "php": {"fopen", "SplFileObject"},
    "js": {"createWriteStream"},
    "java": {"FileWriter", "PrintWriter", "FileOutputStream", "newBufferedWriter", "PrintStream"},
    "go": {"os.OpenFile", "os.Create"},
    "c_sharp": {"StreamWriter", "File.AppendText", "File.CreateText", "File.Open", "FileStream"},
}
_GIVEN_HANDLE = {
    "php": {"fwrite", "fputs"},
    "go": {"fmt.Fprint", "fmt.Fprintf", "fmt.Fprintln", "io.WriteString"},
}
_METHODS = re.compile(r"^(?:write|end|append|println|print|printf|writeString|WriteString|Write|WriteLine|WriteAsync|fwrite|"
                      r"WriteLineAsync|newLine)$")  # fmt: skip
_ADDS = re.compile(
    r"FILE_APPEND|\bAPPEND\b|O_APPEND|FileMode\.Append|append\s*:\s*true|flags?\s*['\"]?\s*:\s*['\"]a\+?['\"]", re.I
)


def tree_writes(src: bytes, tree, lang: str) -> dict[int, Write]:
    """{id of the call: Write} for the file writes in one syntax tree."""
    from .syntax import CALLS, _args, _callee, _text

    key = "js" if lang in ("javascript", "typescript", "tsx") else lang
    if key not in _WRITES:
        return {}
    nodes, stack = [], [tree.root_node]
    while stack:
        n = stack.pop()
        stack.extend(n.children)
        nodes.append(n)
    nodes.sort(key=lambda n: n.start_byte)

    def called(n) -> str:
        return re.sub(r"^(?:this|self|java\.\w+(?:\.\w+)*|System\.IO|global)\.", "", _callee(src, n))

    def given(n) -> list:
        args = _args(n)
        out = [a for a in (args.named_children if args is not None else []) if "comment" not in a.type]
        return [a.named_children[-1] if a.type == "argument" and a.named_children else a for a in out]

    def known(name: str, table) -> str | None:
        """js: writeFile of any object (fs, fsp, fs.promises); the others with their class or package."""
        last = name.split(".")[-1]
        if key == "js":
            return (
                last if last in table and re.fullmatch(r"(?:.*\b(?:fs\w*|promises|fse|fsExtra)\.)?\w+", name) else None
            )
        if (
            key == "php" and name.startswith("Storage.") and last in ("append", "put")
        ):  # Storage::disk('local')->append(...)
            return f"Storage.{last}" if table is _WRITES["php"] else None
        full = ".".join(name.split(".")[-2:])
        return next((x for x in (full, last) if x in table), None)

    values: dict[str, str] = {}
    handles: dict[str, tuple[str, bool]] = {}

    def opened(n) -> tuple[str, bool] | None:
        """(what names the file, adds?) for a call that opens a file, also inside new BufferedWriter(new FileWriter(...))."""
        if n is None:
            return None
        if n.type in CALLS and known(called(n), _OPENS[key]):
            a = given(n)
            if a and not _NOT_A_FILE.search(_text(src, a[0])):
                more = " ".join(_text(src, x) for x in a[1:])
                inner = opened(a[0])
                adds = bool(_ADDS.search(more) or re.match(r"\s*(?:true\b|['\"][ac]b?t?\+?['\"])", more))
                adds = adds or called(n).endswith("AppendText")
                return inner or (_text(src, a[0]), adds)
        for ch in n.named_children:
            if got := opened(ch):
                return got
            if ch.type in ("identifier", "variable_name", "name") and _text(src, ch).lstrip("$") in handles:
                return handles[_text(src, ch).lstrip("$")]
        return None

    pairs = {
        "variable_declarator": ("name", "value"),
        "assignment_expression": ("left", "right"),
        "short_var_declaration": ("left", "right"),
        "assignment_statement": ("left", "right"),
        "var_spec": ("name", "value"),
        "const_spec": ("name", "value"),
        "resource": ("name", "value"),  # Java: try (FileWriter w = new FileWriter(...))
        "const_element": ("name", "value"),
    }
    for n in nodes:
        if n.type not in pairs:
            continue
        left, right = (n.child_by_field_name(x) for x in pairs[n.type])
        kids = n.named_children
        left, right = left or (kids[0] if kids else None), right or (kids[-1] if len(kids) > 1 else None)
        if left is None or right is None:
            continue
        names = re.findall(r"[A-Za-z_]\w*", _text(src, left))
        if not names:
            continue
        name = names[0] if n.type in ("short_var_declaration", "assignment_statement") else names[-1]
        if got := opened(right):
            handles[name] = (f"{got[0]} {name}", got[1])
        else:
            values.setdefault(name, _text(src, right))

    out: dict[int, Write] = {}
    for n in nodes:
        if n.type not in CALLS:
            continue
        name, a = called(n), given(n)
        if not a:
            continue
        if (w := known(name, _WRITES[key])) and len(a) > 1:
            always = _WRITES[key][w]
            adds = bool(_ADDS.search(" ".join(_text(src, x) for x in a[2:]))) if always is None else always
            adds = adds or (w.startswith("FileUtils") and _text(src, a[-1]) == "true")
            out[n.id] = Write(_resolved(_text(src, a[0]), values), adds, [a[1]])
            continue
        if name in _GIVEN_HANDLE.get(key, ()) and len(a) > 1:
            holder, data = _text(src, a[0]).lstrip("$"), a[1:]
        elif "." in name and _METHODS.match(name.split(".")[-1]):
            holder, data = name.rsplit(".", 1)[0], a
        else:
            continue
        inner = None
        if "(" in holder or key == "c_sharp":  # File.AppendText("a.log").WriteLine(x), new FileWriter("a.log").write(x)
            on = n.child_by_field_name("object") or n.child_by_field_name("function")
            inner = opened(on)
        last = re.findall(r"[A-Za-z_]\w*", holder)[-1:]
        if got := (handles.get(last[0]) if last else None) or inner:
            out[n.id] = Write(_resolved(got[0], values), got[1], data)
        elif last and not _NOT_A_FILE.search(holder) and judge(last[0], False)[0] == LOG:
            out[n.id] = Write(last[0], True, data)  # logStream.write(x): opened somewhere else
    return out


# ---------------------------------------------------------------- Python
_PY_OPEN = re.compile(r"^(?:io\.|codecs\.|aiofiles\.|builtins\.)?open$")


def python_writes(tree: ast.AST, dotted) -> dict[int, Write]:
    """{id of the call: Write} for the file writes in one Python module. dotted: the name of a call, imports followed."""
    values: dict[str, str] = {}
    handles: dict[str, tuple[str, bool]] = {}

    def opened(n) -> tuple[str, bool] | None:
        if isinstance(n, ast.Await):
            n = n.value
        if not isinstance(n, ast.Call):
            return None
        method = isinstance(n.func, ast.Attribute) and n.func.attr == "open" and not _PY_OPEN.match(dotted(n.func))
        if not method and not _PY_OPEN.match(dotted(n.func)):
            return None
        if method and re.search(r"(?i)image|zip|tar|webbrowser|pdf|sock|url", dotted(n.func)):
            return None  # Image.open, zipfile.open: they read, or it is no text
        rest = n.args if method else n.args[1:]
        mode = next((k.value for k in n.keywords if k.arg == "mode"), rest[0] if rest else None)
        mode = mode.value if isinstance(mode, ast.Constant) and isinstance(mode.value, str) else ""
        where = n.func.value if method else (n.args[0] if n.args else None)
        return (ast.unparse(where), "a" in mode) if where is not None else None

    for n in ast.walk(tree):
        pairs = []
        if isinstance(n, ast.Assign):
            pairs = [(t, n.value) for t in n.targets]
        elif isinstance(n, ast.AnnAssign) and n.value is not None:
            pairs = [(n.target, n.value)]
        elif isinstance(n, (ast.With, ast.AsyncWith)):
            pairs = [(i.optional_vars, i.context_expr) for i in n.items if i.optional_vars is not None]
        for target, value in pairs:
            name = target.id if isinstance(target, ast.Name) else getattr(target, "attr", "")
            if not name:
                continue
            if got := opened(value):
                handles[name] = (f"{got[0]} {name}", got[1])  # logFile = open(path, "a"): its own name tells it too
            else:
                values.setdefault(name, ast.unparse(value)[:300])

    def of(holder) -> tuple[str, bool] | None:
        if got := opened(holder):
            return got
        name = holder.id if isinstance(holder, ast.Name) else getattr(holder, "attr", "")
        if name in handles:
            return handles[name]
        if name and not _NOT_A_FILE.search(name) and judge(name, False)[0] == LOG:
            return name, True  # log_file.write(x): opened somewhere else
        return None

    out: dict[int, Write] = {}
    for n in ast.walk(tree):
        if not isinstance(n, ast.Call) or not isinstance(n.func, ast.Attribute) or not n.args:
            continue
        verb, holder = n.func.attr, n.func.value
        if verb in ("write", "writelines"):
            got, data = of(holder), n.args[:1]
        elif verb == "write_text":
            got, data = (ast.unparse(holder), False), n.args[:1]
        elif verb == "dump" and len(n.args) > 1 and dotted(n.func).split(".")[0] in ("json", "yaml", "pickle"):
            got, data = of(n.args[1]), n.args[:1]
        else:
            continue
        if got:
            out[id(n)] = Write(_resolved(got[0], values), got[1], data)
    return out
