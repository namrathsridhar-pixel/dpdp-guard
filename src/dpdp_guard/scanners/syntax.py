"""Syntax-tree analysis for JavaScript/TypeScript, Java and Go (tree-sitter, MIT) and Python (ast) (brief §7).

What it reads from a file, never executing it:
  logs     : log or print calls whose arguments carry a personal-data field (comments and plain text never count;
             values passed through a masking helper are treated as protected)
  hashes   : MD5 or SHA-1 calls, and whether a password or personal field is hashed in the same function
  routes   : route definitions (method, path, handler) from code, not from comments
  flows    : personal-data field -> sink, where the sink is a log, a third-party SDK or HTTP call, or storage

Only names, categories and file:line positions leave this module; no value is read or kept.
"""

from __future__ import annotations

import re

SANITIZERS = re.compile(
    r"(mask|redact|hash|encrypt|anonymi[sz]e|pseudonymi[sz]e|tokeni[sz]e|obfuscate|scrub|sanitize|lastfour|last4)", re.I
)
LOGGER = re.compile(
    r"^(console|log|logger|LOG|LOGGER|Log|logging|slog|zap|logrus|sugar|Timber)$|(^|\.)(log|logger|LOG|LOGGER)$"
)
LOG_METHOD = re.compile(
    r"^(log|info|warn|warning|error|debug|trace|fatal|critical|println|printf|print|Print|Printf|Println|"
    r"Info|Infof|Infow|Warn|Warnf|Error|Errorf|Debug|Debugf|Fatal|Fatalf|Panic|Panicf)$"
)
THIRD_PARTY = re.compile(
    r"^(fetch|axios(\.(get|post|put|patch|request))?|\$\.(ajax|post)|http\.(Post|PostForm|Get|NewRequest)|"
    r"(client|httpClient|http_client)\.(Do|Post|Get|send|post)|restTemplate\.\w+|webClient\.\w+|requests\.(post|put|get|patch)|"
    r"httpx\.(post|put|get|patch)|(analytics|mixpanel|segment|amplitude|posthog|heap|clevertap|moengage|webengage)\.\w+|"
    r"gtag|fbq|Sentry\.\w+|.*\.chat\.completions\.create|.*\.messages\.create|openai\.\w+)$"
)
STORAGE = re.compile(
    r"^((localStorage|sessionStorage|AsyncStorage)\.setItem|document\.cookie|"
    r".*\b(repository|repo|Repo|Repository|db|DB|session|em|entityManager|collection|model|Model|jdbcTemplate|cursor|tx)"
    r"\.(save|saveAll|insert|insertOne|insertMany|create|bulkCreate|persist|merge|update|upsert|add|execute|"
    r"executeUpdate|Exec|ExecContext|Create|Save|Insert|InsertOne))$"
)
WEAK = re.compile(r"(^|\.)(md5|MD5|sha1|SHA1|Md5|Sha1)$|createHash$|getInstance$|^(md5|sha1)\.(Sum|New)$")
SECRETISH = re.compile(r"(passw|pwd|passcode|pin$|otp|secret|token)", re.I)
ROUTE_JS = re.compile(r"^(app|router|server|r|api|routes|fastify)\.(get|post|put|patch|delete|del|all|route)$")
ROUTE_GO = re.compile(r"(^|\.)(HandleFunc|Handle|GET|POST|PUT|PATCH|DELETE|Get|Post|Put|Patch|Delete)$")
ROUTE_JAVA = re.compile(r"^(Get|Post|Put|Patch|Delete|Request)Mapping$|^(GET|POST|PUT|DELETE|PATCH|Path)$")

# Signals promoted to Confirmed. A syntax-tree signal is promoted only after a BLIND labelled set (bench/blind.py,
# written before it is run) shows precision of at least 0.97 for it. None has been proven blind yet, so every
# syntax-tree signal stays Needs review (owner decision, 21 Dec 2026).
PROMOTED: dict[str, str] = {}

LANG = {
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".java": "java",
    ".go": "go",
}
STRINGS = {
    "string",
    "string_literal",
    "interpreted_string_literal",
    "raw_string_literal",
    "string_fragment",
    "template_string",
    "character_literal",
    "text_block",
    "comment",
    "line_comment",
    "block_comment",
}
IDENTS = {
    "identifier",
    "property_identifier",
    "field_identifier",
    "shorthand_property_identifier",
    "shorthand_property_identifier_pattern",
    "type_identifier",
}
CALLS = {"call_expression", "method_invocation", "new_expression", "object_creation_expression"}
_PARSERS = {}


def parser(lang: str):
    """A tree-sitter parser, or None when the grammar is not installed (the line scanner is then used)."""
    if lang in _PARSERS:
        return _PARSERS[lang]
    p = None
    try:
        from tree_sitter import Language, Parser

        if lang == "javascript":
            import tree_sitter_javascript as m

            lg = m.language()
        elif lang in ("typescript", "tsx"):
            import tree_sitter_typescript as m

            lg = m.language_tsx() if lang == "tsx" else m.language_typescript()
        elif lang == "java":
            import tree_sitter_java as m

            lg = m.language()
        elif lang == "go":
            import tree_sitter_go as m

            lg = m.language()
        else:
            lg = None
        p = Parser(Language(lg)) if lg else None
    except Exception:
        p = None
    _PARSERS[lang] = p
    return p


def supported(suffix: str) -> bool:
    """True if a syntax-tree parser is available for this file suffix."""
    return suffix.lower() in LANG and parser(LANG[suffix.lower()]) is not None


def _text(src: bytes, node) -> str:
    return src[node.start_byte : node.end_byte].decode("utf-8", "ignore")


def _callee(src, node) -> str:
    if node.type == "method_invocation":  # Java: object.name(...)
        obj, name = node.child_by_field_name("object"), node.child_by_field_name("name")
        return (_text(src, obj) + "." if obj else "") + (_text(src, name) if name else "")
    fn = (
        node.child_by_field_name("function")
        or node.child_by_field_name("constructor")
        or node.child_by_field_name("type")
    )
    return re.sub(r"\s+", "", _text(src, fn)) if fn else ""


def _args(node):
    return node.child_by_field_name("arguments")


def _names(src, node, out):
    """Identifiers that reach a call's arguments. String text and comments never count; a template substitution
    does; anything wrapped by a masking helper is skipped."""
    if node is None:
        return out
    t = node.type
    if t in CALLS and SANITIZERS.search(_callee(src, node).split(".")[-1] or ""):
        return out
    if t in STRINGS and t != "template_string":
        return out
    if t in IDENTS:
        out.append(_text(src, node))
        return out
    for ch in node.children:
        if node.type == "template_string" and ch.type != "template_substitution":
            continue
        _names(src, ch, out)
    return out


def _first_string(src, args) -> str | None:
    if args is None:
        return None
    for ch in args.named_children:
        if ch.type in (
            "string",
            "string_literal",
            "interpreted_string_literal",
            "raw_string_literal",
            "template_string",
        ):
            return _text(src, ch).strip("'\"`")
        return None
    return None


def _enclosing_names(src, node) -> list[str]:
    fn = node
    while fn is not None and fn.type not in (
        "function_declaration",
        "method_declaration",
        "function_expression",
        "arrow_function",
        "method_definition",
        "func_literal",
        "constructor_declaration",
    ):
        fn = fn.parent
    return _names(src, fn, []) if fn is not None else []


def _classify(names, classify):
    cats, fields = set(), []
    for n in names:
        c = classify(n)
        if c:
            cats.add(c)
            fields.append(n)
    return sorted(cats), fields


def analyse(suffix: str, text: str, classify, in_log=None) -> dict | None:
    """Syntax-tree findings for one file, or None when the language is not supported here.
    in_log: the types that must not reach a log (default: classify)."""
    in_log = in_log or classify
    lang = LANG.get(suffix.lower())
    p = parser(lang) if lang else None
    if p is None:
        return None
    src = text.encode("utf-8", "ignore")
    tree = p.parse(src)
    out = {"language": lang, "logs": [], "hashes": [], "routes": [], "flows": [], "errors": tree.root_node.has_error}
    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        stack.extend(node.children)
        line = node.start_point[0] + 1
        if node.type == "annotation" or node.type == "marker_annotation":  # Java route annotations
            name = node.child_by_field_name("name")
            if name is not None and ROUTE_JAVA.search(_text(src, name)):
                path = _first_string(src, node.child_by_field_name("arguments")) or ""
                method = node.parent.parent if node.parent is not None else None
                handler = (
                    method.child_by_field_name("name")
                    if method is not None and method.type == "method_declaration"
                    else None
                )
                out["routes"].append(
                    {"line": line, "text": f"{_text(src, name)} {path} {_text(src, handler) if handler else ''}"}
                )
            continue
        if node.type not in CALLS:
            continue
        callee = _callee(src, node)
        last = callee.split(".")[-1]
        obj = callee.rsplit(".", 1)[0] if "." in callee else ""
        args = _args(node)
        if (lang in ("javascript", "typescript", "tsx") and ROUTE_JS.search(callee)) or (
            lang == "go" and ROUTE_GO.search(callee)
        ):
            path = _first_string(src, args)
            if path is not None and path.startswith("/"):
                handler = [
                    _text(src, a)
                    for a in (args.named_children[1:] if args is not None else [])
                    if a.type in IDENTS or a.type in ("member_expression", "selector_expression")
                ]
                out["routes"].append({"line": line, "text": f"{last.upper()} {path} {' '.join(handler)[:80]}"})
            continue
        is_log = (
            LOG_METHOD.search(last) and (LOGGER.search(obj) or obj in ("System.out", "System.err", "fmt", "log"))
        ) or callee in ("print", "println")
        if WEAK.search(callee):
            first = (_first_string(src, args) or "").lower()
            if not callee.endswith(("createHash", "getInstance")) or first in ("md5", "sha1", "sha-1"):
                operands = _names(src, args, [])
                chain = node.parent  # crypto.createHash('md5').update(password): the hashed data is in .update()
                if (
                    callee.endswith("createHash")
                    and chain is not None
                    and chain.type == "member_expression"
                    and chain.parent is not None
                    and chain.parent.type == "call_expression"
                ):
                    operands = _names(src, _args(chain.parent), [])
                scope = operands or _enclosing_names(src, node)  # getInstance("MD5"): the data is updated later
                cats, _ = _classify(scope, classify)
                out["hashes"].append(
                    {
                        "line": line,
                        "categories": cats,
                        "callee": callee[:60],
                        "password": any(SECRETISH.search(n) for n in scope),
                        # the password is the hashed argument itself, not just nearby
                        "direct": any(SECRETISH.search(n) for n in operands),
                    }
                )
            continue
        if args is None:
            continue
        sink = (
            "log"
            if is_log
            else ("third-party" if THIRD_PARTY.search(callee) else ("storage" if STORAGE.search(callee) else None))
        )
        if not sink:
            continue
        kind = in_log if sink == "log" else classify
        cats, fields = _classify(_names(src, args, []), kind)
        if not cats:
            continue
        if sink == "log":
            out["logs"].append({"line": line, "categories": cats})
        for f in sorted(set(fields))[:4]:
            out["flows"].append({"line": line, "field": f, "category": kind(f), "sink": sink, "call": callee[:60]})
    return out


# ---------------------------------------------------------------- Python (ast) flows to third parties and storage
def python_flows(source: str, classify) -> list[dict]:
    """Data flows from personal-data names to logs, network and storage in Python source."""
    import ast

    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return []

    def dotted(fn):
        parts = []
        while isinstance(fn, ast.Attribute):
            parts.append(fn.attr)
            fn = fn.value
        if isinstance(fn, ast.Name):
            parts.append(fn.id)
        return ".".join(reversed(parts))

    def names(node):
        if isinstance(node, ast.Call):
            if SANITIZERS.search(dotted(node.func).split(".")[-1] or ""):
                return []
            return [n for a in [*node.args, *[k.value for k in node.keywords]] for n in names(a)]
        if isinstance(node, ast.Name):
            return [node.id]
        if isinstance(node, ast.Attribute):
            return [node.attr]
        if isinstance(node, ast.Subscript):
            k = node.slice
            return names(node.value) + ([k.value] if isinstance(k, ast.Constant) and isinstance(k.value, str) else [])
        if isinstance(node, ast.JoinedStr):
            return [n for v in node.values if isinstance(v, ast.FormattedValue) for n in names(v.value)]
        if isinstance(node, ast.Dict):
            return [n for v in node.values for n in names(v)] + [
                k.value for k in node.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)
            ]
        if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            return [n for e in node.elts for n in names(e)]
        if isinstance(node, ast.BinOp):
            return names(node.left) + names(node.right)
        return []

    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        callee = dotted(node.func)
        sink = "third-party" if THIRD_PARTY.search(callee) else ("storage" if STORAGE.search(callee) else None)
        if not sink:
            continue
        fields = [n for a in [*node.args, *[k.value for k in node.keywords]] for n in names(a) if classify(n)]
        for f in sorted(set(fields))[:4]:
            out.append({"line": node.lineno, "field": f, "category": classify(f), "sink": sink, "call": callee[:60]})
    return out
