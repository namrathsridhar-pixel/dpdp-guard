"""A few lines of code around a finding, safe to keep and show.

The words of the code stay: names of variables and functions, calls, structure. Everything that could be a real value
goes: the text inside quotes, comments, long numbers, patterns and text between tags. What is a string or a comment is
read from the syntax tree (or Python's own tokenizer), never guessed; when a file cannot be read that way there is no
excerpt at all. Inside quotes only this stays: {names} that the code puts in, a route path, and known field names."""

from __future__ import annotations

import io
import re
import tokenize
from pathlib import Path

from . import syntax

BEFORE, AFTER, WIDTH, MOST = 3, 2, 200, 300
HIDDEN = "…"
PLAIN = {".py", ".js", ".mjs", ".cjs", ".ts", ".java", ".go"}  # the whole window
MARKUP = {".jsx", ".tsx"}  # page text sits between tags: the marked line only
_STRINGS = {
    *("string", "template_string", "regex", "string_literal", "character_literal", "text_block", "jsx_text"),
    *("interpreted_string_literal", "raw_string_literal", "rune_literal"),
}
_COMMENTS = {"comment", "line_comment", "block_comment", "html_comment", "hash_bang_line"}
_NUMBERS = re.compile(r"\d[\d_.]{3,}\d*")
_NAME = re.compile(r"\$?\{([A-Za-z_][\w.]*)(?:![rsa])?(?::[^{}]{0,12})?\}")
_ROUTE = re.compile(r"/[a-z_\-/]*(?:[{:<][A-Za-z_:]+[}>]?[a-z_\-/]*)*")
_SETTING = re.compile(r"^(\s*(?:export\s+)?[\"']?)([A-Za-z_][\w.\-]{0,60})([\"']?\s*[:=]).*$")
_SECRET_NAME = re.compile(r"(?i)pass|pwd|secret|token|key|credential|dsn|url|uri|conn")
_WORDS = {"ok", "id", "status", "token", "error", "message", "data", "type", "name", "utf-8", "%s", "", "utf8", "hex"}


def _shown(literal: str, classify) -> str:
    """A string without its text. Its quotes stay, so the line still reads like code."""
    m = re.match(r"(?s)([A-Za-z]{0,3})(\"\"\"|'''|[\"'`])(.*?)(\2)?$", literal)
    if not m:
        return HIDDEN
    prefix, quote, text = m[1], m[2], m[3]
    quote = quote[0]
    if text in _WORDS or (re.fullmatch(r"[A-Za-z_]{2,40}", text) and classify(text)):
        return f"{prefix}{quote}{text}{quote}"
    if len(text) < 80 and _ROUTE.fullmatch(text):
        return f"{prefix}{quote}{text}{quote}"
    names = [f"{{{n}}}" for n in _NAME.findall(text)] if "f" in prefix.lower() or quote == "`" else []
    return prefix + quote + HIDDEN + "".join(n + HIDDEN for n in names) + quote


def _python(source: str, classify):
    """[(start line, start column, end line, end column, shown)] of strings and comments, or None."""
    out, depth, start, names = [], 0, None, []
    try:
        for t in tokenize.generate_tokens(io.StringIO(source).readline):
            kind = tokenize.tok_name[t.type]
            if kind == "FSTRING_START":  # Python 3.12 and later cut an f-string into pieces
                if not depth:
                    start, names = t.start, []
                depth += 1
            elif kind == "FSTRING_END":
                depth -= 1
                if not depth:
                    text = "".join(f"{{{n}}}{HIDDEN}" for n in names)
                    out.append((*start, *t.end, f'f"{HIDDEN}{text}"'))
            elif depth:
                if t.type == tokenize.NAME and (not names or names[-1] != t.string):
                    names.append(t.string)
            elif t.type == tokenize.STRING:
                out.append((*t.start, *t.end, _shown(t.string, classify)))
            elif t.type == tokenize.COMMENT:
                out.append((*t.start, *t.end, ""))
    except (tokenize.TokenError, SyntaxError, IndentationError, ValueError):
        return None
    return out


def _tree(source: str, suffix: str, classify):
    p = syntax.parser(syntax.LANG.get(suffix, "")) if suffix in syntax.LANG else None
    if p is None:
        return None
    src = source.encode("utf-8", "ignore")
    root = p.parse(src).root_node
    if root.has_error:  # what is text and what is code is not certain
        return None
    lines = src.split(b"\n")
    col = lambda point: len(lines[point[0]][: point[1]].decode("utf-8", "ignore"))
    out, stack = [], [root]
    while stack:
        n = stack.pop()
        if n.type in _STRINGS or n.type in _COMMENTS:
            text = src[n.start_byte : n.end_byte].decode("utf-8", "ignore")
            if n.type in _COMMENTS:
                shown = ""
            elif n.type in ("regex", "jsx_text"):
                shown = HIDDEN if text.strip() else text
            else:
                shown = _shown(text, classify)
            a, b = n.start_point, n.end_point
            out.append((a[0] + 1, col(a), b[0] + 1, col(b), shown))
        else:
            stack.extend(n.children)
    return out


def _clean(source: str, spans) -> list[str]:
    """The lines of a file with every span replaced. A span over several lines leaves the lines between empty."""
    lines = source.split("\n")
    for l1, c1, l2, c2, shown in sorted(spans, reverse=True):
        head, tail = lines[l1 - 1][:c1], lines[l2 - 1][c2:]
        if l1 == l2:
            lines[l1 - 1] = head + shown + tail
        else:
            lines[l1 - 1], lines[l2 - 1] = head + shown, tail
            for k in range(l1, l2 - 1):
                lines[k] = ""
    return [_NUMBERS.sub(HIDDEN, line).rstrip()[:WIDTH] for line in lines]


def _around(source: str, suffix: str, line: int) -> list[dict]:
    """How the code gets to a line: the route it serves, when there is one, and the function it is in."""
    if suffix == ".py":
        import ast

        try:
            tree = syntax.parse_quietly(source)
        except (SyntaxError, ValueError):
            return []
        inside = [
            n
            for n in ast.walk(tree)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.lineno <= line <= (n.end_lineno or n.lineno)
        ]
        if not inside:
            return []
        fn = max(inside, key=lambda n: n.lineno)
        out = [{"kind": "function", "text": f"{fn.name}()", "line": fn.lineno}]
        for d in fn.decorator_list:
            m = syntax._PY_ROUTE.search("@" + (ast.get_source_segment(source, d) or ""))
            if m and _ROUTE.fullmatch(m["path"]):
                verb = "" if m["verb"].lower() in ("route", "api_route") else m["verb"].upper() + " "
                out.insert(0, {"kind": "route", "text": f"{verb}{m['path']}", "line": d.lineno})
                break
        return out
    p = syntax.parser(syntax.LANG.get(suffix, "")) if suffix in syntax.LANG else None
    if p is None:
        return []
    src = source.encode("utf-8", "ignore")
    text = lambda n: src[n.start_byte : n.end_byte].decode("utf-8", "ignore") if n is not None else ""
    node = p.parse(src).root_node.descendant_for_point_range((line - 1, 10_000), (line - 1, 10_000))
    row = source.split("\n")[line - 1] if line <= source.count("\n") + 1 else ""
    first = len(row) - len(row.lstrip())
    node = p.parse(src).root_node.descendant_for_point_range((line - 1, first), (line - 1, first + 1)) or node
    out: list[dict] = []
    while node is not None:
        if node.type.endswith(("function_declaration", "method_declaration", "method_definition")) and not out:
            out.append(
                {
                    "kind": "function",
                    "text": f"{text(node.child_by_field_name('name'))}()",
                    "line": node.start_point[0] + 1,
                }
            )
        if node.type == "call_expression":
            verb = re.search(r"\.(get|post|put|patch|delete)$", text(node.child_by_field_name("function")))
            args = node.child_by_field_name("arguments")
            path = text(args.named_children[0]).strip("\"'`") if args is not None and args.named_children else ""
            if verb and path.startswith("/") and _ROUTE.fullmatch(path):
                out.insert(0, {"kind": "route", "text": f"{verb[1].upper()} {path}", "line": node.start_point[0] + 1})
                break
        node = node.parent
    return out


def attach(root: Path, signals: list, classify, flows=()) -> None:
    """Add "code" (the lines), "names" (the fields on the line) and "path" (how the data gets there) to findings."""
    by_file: dict[str, list] = {}
    for s in signals:
        e = s.get("evidence") or {}
        if e.get("file") and isinstance(e.get("line"), int) and e["line"] > 0:
            by_file.setdefault(e["file"], []).append(e)
    at: dict[tuple, list] = {}
    for f in flows:
        at.setdefault((f.get("file"), f.get("line")), []).append(f)
    left = MOST
    for file, found in by_file.items():
        path, suffix = root / file, Path(file).suffix.lower()
        if left <= 0 or not path.is_file() or path.is_symlink() or path.stat().st_size > 400_000:
            continue
        try:
            source = path.read_text(encoding="utf-8", errors="ignore").replace("\r\n", "\n")
        except OSError:
            continue
        spans = None
        if suffix in PLAIN | MARKUP:
            spans = _python(source, classify) if suffix == ".py" else _tree(source, suffix, classify)
        lines = _clean(source, spans) if spans is not None else None
        for e in found:
            left -= 1
            n = e["line"]
            here = at.get((file, n), [])
            e["names"] = list(dict.fromkeys(f["field"].removesuffix(" (whole record)") for f in here))[:6]
            if here:
                e["call"] = here[0]["call"]
            if lines is None:
                raw = source.split("\n")
                m = _SETTING.match(raw[n - 1]) if n <= len(raw) else None
                if m and _SECRET_NAME.search(m[2]) and suffix not in (".csv", ".tsv", ".sql", ".txt", ".md"):
                    e["code"] = [{"n": n, "text": f"{m[1].replace('export', 'export')}{m[2]}{m[3]} {HIDDEN}"}]
                continue
            if n > len(lines):
                continue
            window = range(n, n + 1) if suffix in MARKUP else range(max(1, n - BEFORE), min(len(lines), n + AFTER) + 1)
            e["code"] = [{"n": k, "text": lines[k - 1]} for k in window]
            if how := _around(source, suffix, n):
                e["path"] = how
