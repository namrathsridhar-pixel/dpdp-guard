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
    r"^(console|_?log|_?logger|LOG|LOGGER|Log|Logger|logging|slog|zap|logrus|sugar|Timber|Console|Serilog|Monolog)$|"
    r"(^|\.)(_?log|_?logger|LOG|LOGGER|Logger)$"
)
LOG_METHOD = re.compile(
    r"^(log|info|warn|warning|error|debug|trace|fatal|critical|println|printf|print|Print|Printf|Println|"
    r"Info|Infof|Infow|Warn|Warnf|Error|Errorf|Debug|Debugf|Fatal|Fatalf|Panic|Panicf|notice|alert|emergency|"
    r"LogTrace|LogDebug|LogInformation|LogWarning|LogError|LogCritical|Information|Warning|Verbose|Write|WriteLine)$"
)
THIRD_PARTY = re.compile(
    r"^(fetch|axios(\.(get|post|put|patch|request))?|\$\.(ajax|post)|http\.(Post|PostForm|Get|NewRequest)|"
    r"(client|httpClient|http_client)\.(Do|Post|Get|send|post)|restTemplate\.\w+|webClient\.\w+|requests\.(post|put|get|patch)|"
    r"httpx\.(post|put|get|patch)|(analytics|mixpanel|segment|amplitude|posthog|heap|clevertap|moengage|webengage)\.\w+|"
    r"gtag|fbq|Sentry\.\w+|.*\.chat\.completions\.create|.*\.messages\.create|openai\.\w+|"
    r"Http\.(post|put|patch|get|send)|(guzzle|client|http)\.request|wp_(safe_)?remote_(post|get|request)|curl_setopt|"
    r".*(_?http|_?httpClient|_?client|HttpClient|_?restClient)\.(PostAsJsonAsync|PostAsync|PutAsJsonAsync|PutAsync|"
    r"PatchAsync|SendAsync|GetAsync|GetFromJsonAsync|ExecuteAsync|Execute)|SentrySdk\.\w+|Analytics\.\w+|"
    r"(?i:\w*(mailchimp|sendgrid|hubspot|salesforce|zoho|freshdesk|intercom|klaviyo|brevo|sendinblue|mailgun|"
    r"postmark|braze|clevertap|moengage|webengage|twilio|msg91|gupshup|kaleyra|textlocal)\w*(\.\w+)+))$"
)
STORAGE = re.compile(
    r"^((localStorage|sessionStorage|AsyncStorage)\.setItem|document\.cookie|"
    r".*\b(repository|repo|Repo|Repository|db|DB|session|em|entityManager|collection|model|Model|jdbcTemplate|cursor|tx)"
    r"\.(save|saveAll|insert|insertOne|insertMany|create|bulkCreate|persist|merge|update|upsert|add|execute|"
    r"executeUpdate|Exec|ExecContext|Create|Save|Insert|InsertOne))$"
)
WEAK = re.compile(r"(?i:md5|sha_?1(?!\d))|createHash$|getInstance$")  # md5(...), MD5.Create, SHA1.HashData, md5Hex
_SIGNS = re.compile(r"(?i)hmac|cram|[ht]otp")  # signs a message or a sign-in with a secret: no stored password
SECRETISH = re.compile(r"(passw|pwd|passcode|pin$|otp|secret|token)", re.I)
ROUTE_JS = re.compile(r"^(app|router|server|r|api|routes|fastify)\.(get|post|put|patch|delete|del|all|route)$")
ROUTE_GO = re.compile(r"(^|\.)(HandleFunc|Handle|GET|POST|PUT|PATCH|DELETE|Get|Post|Put|Patch|Delete)$")
ROUTE_JAVA = re.compile(r"^(Get|Post|Put|Patch|Delete|Request)Mapping$|^(GET|POST|PUT|DELETE|PATCH|Path)$")
ROUTE_PHP = re.compile(r"^Route\.(get|post|put|patch|delete|any|match)$")  # Laravel
ROUTE_CS = re.compile(r"(^|\.)Map(Get|Post|Put|Patch|Delete|Methods)$")  # ASP.NET Core minimal APIs
ROUTE_ATTR = re.compile(r"^(Http(Get|Post|Put|Patch|Delete)|Route)$")  # ASP.NET Core and Symfony attributes
STORAGE_PHP = re.compile(
    r"^([A-Z]\w*\.(create|insert|updateOrCreate|firstOrCreate|forceCreate)|DB\..*\.(insert|update)|wpdb\.(insert|update|replace)|"
    r"(wp_insert_user|wp_update_user|update_user_meta|add_user_meta|update_post_meta|add_post_meta)|.*\.(persist|save))$"
)
STORAGE_CS = re.compile(r"^.*(_?db|_?context|Context|Db|DbContext)\w*\.\w+\.(Add|AddAsync|AddRange|Update|Attach)$")
# Calls by a name built while the program runs: what is passed there cannot be followed (could not confirm)
DYNAMIC_PHP = re.compile(r"^(call_user_func(_array)?|forward_static_call(_array)?)$")
DYNAMIC_CS = re.compile(r"(^|\.)(Invoke|InvokeMember|CreateInstance|DynamicInvoke)$")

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
    ".php": "php",
    ".cs": "c_sharp",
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
    "name",  # PHP: $user->email has the names user and email
}
CALLS = {
    *("call_expression", "method_invocation", "new_expression", "object_creation_expression"),
    *(
        "function_call_expression",
        "member_call_expression",
        "scoped_call_expression",
        "nullsafe_member_call_expression",
    ),
    "invocation_expression",  # C#
}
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
        elif lang == "php":
            import tree_sitter_php as m

            lg = m.language_php()
        elif lang == "c_sharp":
            import tree_sitter_c_sharp as m

            lg = m.language()
        else:
            lg = None
        p = Parser(Language(lg)) if lg else None
    except Exception:
        p = None
    _PARSERS[lang] = p
    return p


def parse_quietly(source: str):
    """ast.parse without the warnings a scanned file raises (an odd escape in a string is not ours to report)."""
    import ast
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return ast.parse(source)


def supported(suffix: str) -> bool:
    """True if a syntax-tree parser is available for this file suffix."""
    return suffix.lower() in LANG and parser(LANG[suffix.lower()]) is not None


def _text(src: bytes, node) -> str:
    return src[node.start_byte : node.end_byte].decode("utf-8", "ignore")


def _plain(text: str) -> str:
    """A PHP or C# callee written the JavaScript way: $this->logger->info -> this.logger.info, \\Log::info -> Log.info,
    logger()->info -> logger.info."""
    t = re.sub(r"\?->|->|::", ".", text).replace("$", "").lstrip("\\")
    for _ in range(3):
        t = re.sub(r"\([^()]*\)", "", t)
    return re.sub(r"\s+", "", t)


def _callee(src, node) -> str:
    if node.type == "method_invocation":  # Java: object.name(...)
        obj, name = node.child_by_field_name("object"), node.child_by_field_name("name")
        return (_text(src, obj) + "." if obj else "") + (_text(src, name) if name else "")
    if node.type in ("member_call_expression", "nullsafe_member_call_expression"):  # PHP: $obj->name(...)
        obj, name = node.child_by_field_name("object"), node.child_by_field_name("name")
        return _plain((_text(src, obj) + "." if obj else "") + (_text(src, name) if name else ""))
    if node.type == "scoped_call_expression":  # PHP: Class::name(...)
        scope, name = node.child_by_field_name("scope"), node.child_by_field_name("name")
        return _plain((_text(src, scope) + "." if scope else "") + (_text(src, name) if name else ""))
    if node.type == "function_call_expression":  # PHP: name(...)
        fn = node.child_by_field_name("function")
        return _plain(_text(src, fn)) if fn else ""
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
        if ch.type in ("argument", "attribute_argument") and ch.named_children:  # PHP and C# wrap each argument
            ch = ch.named_children[-1]
        if ch.type == "encapsed_string" and not any(
            c.type not in ("string_content", "string_value") for c in ch.named_children
        ):
            return _text(src, ch).strip("'\"")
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


_ITS_NAME = re.compile(r"\b(\w+)(?:\.|->|\?\.)(?:get)?_?(?:full|first|last|display)?_?name\b(?:\(\))?", re.I)


def _name_of_a_person(text: str, records) -> list[str]:
    """patient.getName(): "name" alone says nothing, but beside a person it is the person's name."""
    return [m.group(0) for m in _ITS_NAME.finditer(text) if m.group(1) in records or PERSON_OBJECT.match(m.group(1))]


_KEYS = re.compile(r"^(jwt|bearer|otp|(access|refresh|id|auth|session|api|user|login|bearer)_?token)$", re.I)


def is_sign_in_key(name: str) -> bool:
    return name.lower() == "token" or bool(_KEYS.match(name.replace("-", "_")))


def _sign_in_keys(text: str, names) -> list[str]:
    """What opens an account, written to a log: accessToken, otp, or "token" where the text speaks of a sign-in. In a
    program that reads a language a token is a word."""
    found = {n for n in names if _KEYS.match(n.replace("-", "_"))}
    if re.search(r"(?i)\b(jwt|bearer|login|log in|sign in|session|auth\w*)\b", text):
        found |= {n for n in names if n.lower() == "token"}
    return sorted(found)


# What a form or a record is called: $_POST['aadhaar'] asks for a person's number, $errors['aadhaar'] is a message about it
_ASKED = re.compile(
    r"^(?:_?(?:post|get|request|req|form|body|query|params|input|payload|data|args|values|fields|row|record|json)|"
    r"(?:form|post|request|req|user|customer|member|patient|employee|student|applicant)_?(?:data|body|form|row|record|info|input|details)?)$",
    re.I,
)
_ASKING = re.compile(r"^(?:getParameter|FormValue|PostFormValue|PostForm|GetPostForm)$")  # only a request has these
_ASKING_OF = re.compile(r"^(?:get|input|post|query|getlist|getString|param|string|Query|Get|value)$")


def _asked_fields(src, node) -> list[str]:
    """The fields that a call reads by their name from a request or a record: $_POST['aadhaar'], req.body["pan"],
    request.getParameter("aadhaar"), r.FormValue("aadhaar")."""
    if node is None:
        return []
    out: list[str] = []
    if node.type in CALLS:
        callee = _callee(src, node)
        if is_sanitizer(callee) or SANITIZERS.search(callee.split(".")[-1]):
            return []
        holder, _, last = callee.rpartition(".")
        of = re.findall(r"\w+", holder)[-1:]
        if _ASKING.match(last) or (of and _ASKING_OF.match(last) and _ASKED.match(of[0])):
            out += [x for x in [_first_string(src, _args(node))] if x]
    elif node.type in ("subscript_expression", "element_access_expression", "index_expression") and node.named_children:
        of = re.findall(r"\w+", re.sub(r"\[[^\]]*\]", "", _text(src, node.named_children[0])))[-1:]
        key = re.fullmatch(r"\W*(['\"`])([\w.-]{1,60})\1\W*", _text(src, node.named_children[-1]))
        if of and key and (_ASKED.match(of[0]) or PERSON_OBJECT.match(of[0])):
            out.append(key[2])
    return out + [f for ch in node.children for f in _asked_fields(src, ch)]


def _handler_name(src, args) -> str:
    """The name of a route's handler, without its object: userController.list and catchAsync(list) give list. It may stand
    in another file."""
    a = next((x for x in reversed(args.named_children if args is not None else []) if x.type != "comment"), None)
    while a is not None and a.type == "call_expression":
        inner = a.child_by_field_name("arguments")
        a = inner.named_children[-1] if inner is not None and inner.named_children else None
    return _text(src, a).split(".")[-1][:80] if a is not None and a.type in ("identifier", "member_expression") else ""


def _between(src, args, first=1) -> list[str]:
    """The names of what stands between the address of a route and its handler, and of a function around the handler."""
    out = []
    kids = [a for a in (args.named_children[first:] if args is not None else []) if a.type != "comment"]
    for i, a in enumerate(kids):
        inner = a.child_by_field_name("function") if a.type == "call_expression" else None
        if inner is not None:
            out.append(_text(src, inner)[:60])
        elif a.type == "array":
            out += [re.split(r"[(\s]", _text(src, x))[0][:60] for x in a.named_children]
        elif i < len(kids) - 1 and a.type not in FUNCTION_NODES:
            out.append(re.split(r"[(\s{]", _text(src, a))[0][:60] or "options")
    return out


def _own_parameters(src, node) -> dict[str, str]:
    """{parameter: function} of the functions around a call, the inner one first."""
    out: dict[str, str] = {}
    while node is not None:
        if node.type in FUNCTION_NODES:
            params = node.child_by_field_name("parameters") or node.child_by_field_name("parameter")
            name = node.child_by_field_name("name")
            up = node.parent
            if name is None and up is not None and up.type in ("variable_declarator", "pair", "assignment_expression"):
                name = up.child_by_field_name("name") or up.child_by_field_name("key") or up.child_by_field_name("left")
            called = _text(src, name).split(".")[-1].strip("'\"$ ") if name is not None else ""
            for p in _names(src, params, []):
                out.setdefault(p.lstrip("$"), called)
        node = node.parent
    return out


_LOG_OBJECT = {"audit", "audits", "log", "logs", "logger", "logging", "journal", "tracer", "syslog"}
_NOT_A_WRITE = re.compile(
    r"^(get|find|list|read|fetch|query|search|count|select|load|use|require|on|parse|validate|check)", re.I
)
_LOG_FORMAT = re.compile(r"(^|\.)(morgan\.token|pinoHttp|pino|createLogger|expressWinston\.\w*[lL]ogger|bunyan\.\w+)$")
_REQUEST_BODY = re.compile(r"\b(?:req|request)(?:\.raw)?\.(body|headers|cookies)\b")
_JUST = re.compile(r"^(?:JSON\.stringify\(|json\.dumps\(|String\(|str\(|\.\.\.|\*{1,2}|\$|&)?\$?(\w+)(?:,[^()]*)?\)?$")


def is_log_object(callee: str) -> bool:
    """An object of the project that keeps a log by its name: audit.write, activityLog.add. Not blog, dialog, catalog, and
    not a call that reads."""
    parts = callee.split(".")
    return (
        len(parts) > 1
        and bool(_LOG_OBJECT & set(split_ident(parts[-2].strip("_$"))))
        and not _NOT_A_WRITE.match(parts[-1])
    )


def _handed_on(texts, params: dict[str, str]) -> set[str]:
    """The functions that pass one of their own parameters, whole, to a log call: calling them is a log call too. A
    part of it (d.id) says nothing about the rest."""
    found = {m.group(1) for t in texts if (m := _JUST.match(re.sub(r"\s+", "", t)))}
    return {params[n] for n in found if n in params and len(params[n]) > 2}


def _to_file(out: dict, write, line: int, call: str, cats, whole, names, known, params: dict[str, str]):
    """One file write that is no logger call: what it means for the check on logs (logfiles.py)."""
    from . import logfiles

    state, why = logfiles.judge(write.target, write.append)
    if state == logfiles.ORDINARY:
        return
    if cats or whole:
        if state == logfiles.LOG:
            out["logs"].append({"line": line, "categories": cats, "whole": sorted(set(whole))[:3], "file": why})
        else:
            out["open_calls"].append({"line": line, "sink": "log", "call": call[:60], "file": "name"})
        return
    plain = [n.lstrip("$") for n in names]
    given = [n for n in plain if n in params and (logfiles.OPEN_TEXT.match(n) or UNKNOWN_BODY.match(n))]
    if (given or (not known and any(UNKNOWN_BODY.match(n) for n in plain))) and (state == logfiles.LOG or write.append):
        out["open_calls"].append({"line": line, "sink": "log", "call": call[:60], "file": "data"})
        if given and state == logfiles.LOG and len(params[given[0]]) > 2:
            out["log_helpers"].append([params[given[0]], line])


def _own_parameter(src, node, operands) -> str:
    """The name of the function around a weak hash when it hashes one of its own parameters: hash(data) with md5 inside is
    called with a password somewhere else."""
    fn = node
    while fn is not None and fn.type not in FUNCTION_NODES:
        fn = fn.parent
    if fn is None:
        return ""
    params = _names(src, fn.child_by_field_name("parameters") or fn.child_by_field_name("parameter"), [])
    if not set(operands) & set(params):
        return ""
    name = fn.child_by_field_name("name")
    if (
        name is None
        and fn.parent is not None
        and fn.parent.type in ("variable_declarator", "pair", "assignment_expression")
    ):
        up = fn.parent
        name = up.child_by_field_name("name") or up.child_by_field_name("key") or up.child_by_field_name("left")
    return _text(src, name).split(".")[-1].strip("'\"$ ") if name is not None else ""


def analyse(suffix: str, text: str, classify, in_log=None) -> dict | None:
    """Syntax-tree findings for one file, or None when the language is not supported here.
    in_log: the types that must not reach a log (default: classify)."""
    from . import logfiles

    in_log = in_log or classify
    lang = LANG.get(suffix.lower())
    p = parser(lang) if lang else None
    if p is None:
        return None
    src = text.encode("utf-8", "ignore")
    tree = p.parse(src)
    out = {"language": lang, "logs": [], "hashes": [], "routes": [], "flows": [], "errors": tree.root_node.has_error}
    sdk_objs, http_objs, consts, taint, wtaint = _js_bindings(src, tree, lang)
    held, held_whole = _bindings(src, tree, lang) if lang in ("java", "go", "php", "c_sharp") else ({}, set())
    out |= {"open_calls": [], "weak_helpers": [], "secret_calls": [], "log_helpers": [], "given": []}
    out["log_wrappers"] = []
    out["functions"], out["protections"] = [], []
    followed = False  # was a call through the library of another company read?
    writes = logfiles.tree_writes(src, tree, lang)
    fn_facts = _tree_functions(src, tree, lang, classify)
    by_name = {f["name"]: f for f in fn_facts.values() if f["name"] != "<anonymous>"}
    out["functions"] = list(fn_facts.values())
    out["defined"] = [f["name"] for f in fn_facts.values() if f["name"] != "<anonymous>"][:2000]

    def handler_of(args_node, first=1):
        """The facts of a route's handler: the last function or function name among the route's arguments."""
        for a in reversed(args_node.named_children[first:] if args_node is not None else []):
            if a.type in ("argument", "attribute_argument") and a.named_children:  # PHP and C#
                a = a.named_children[-1]
            if a.id in fn_facts:
                return fn_facts[a.id]
            if a.type == "identifier" and _text(src, a) in by_name:
                return by_name[_text(src, a)]
            if a.type in ("member_expression", "selector_expression"):
                return by_name.get(_text(src, a).split(".")[-1])
        return None

    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        stack.extend(node.children)
        line = node.start_point[0] + 1
        if node.type == "annotation" or node.type == "marker_annotation":  # Java route annotations
            name = node.child_by_field_name("name")
            if name is not None and ROUTE_JAVA.search(_text(src, name)):
                method = node.parent.parent if node.parent is not None else None
                if method is not None and method.type == "class_declaration":
                    continue  # the prefix of every route in this class, read with each of them
                path, verb = _java_route(src, node, method)
                if path is None:
                    continue  # @Path beside @GET: one route
                handler = (
                    method.child_by_field_name("name")
                    if method is not None and method.type == "method_declaration"
                    else None
                )
                out["routes"].append(
                    {
                        "line": line,
                        "text": f"{_text(src, name)} {path} {_text(src, handler) if handler else ''}",
                        "method": verb,
                        "path": path,
                        "handler": fn_facts.get(method.id) if method is not None else None,
                    }
                )
            continue
        if node.type == "method_declaration" and lang in ("php", "c_sharp"):
            out["routes"] += _attribute_routes(src, node, fn_facts, lang)
        if node.type == "decorator" and lang in ("typescript", "tsx", "javascript"):
            route = _decorator_route(src, node, fn_facts)
            if route:
                out["routes"].append({"line": line, **route})
            continue
        if node.type not in CALLS:
            continue
        callee = re.sub(r"^(window|globalThis|self|this)\.", "", _callee(src, node))
        last = callee.split(".")[-1]
        head = callee.split(".")[0]
        obj = callee.rsplit(".", 1)[0] if "." in callee else ""
        args = _args(node)
        if lang in ("php", "c_sharp"):
            if _dynamic_call(src, node, callee, lang):
                out["dynamic"] = out.get("dynamic", 0) + 1
            route = _call_route(src, node, callee, args, lang, handler_of, by_name)
            if route:
                out["routes"].append({"line": line, **route})
                continue
        if (
            head not in http_objs
            and (lang in ("javascript", "typescript", "tsx") and ROUTE_JS.search(callee))
            or (lang == "go" and ROUTE_GO.search(callee) and not THIRD_PARTY.search(callee))  # http.Post sends
        ):
            path = _first_string(src, args)
            if last == "route":
                continue  # the address of the calls that follow it
            if path is not None and path.startswith("/"):
                handler = [
                    _text(src, a)
                    for a in (args.named_children[1:] if args is not None else [])
                    if a.type in IDENTS or a.type in ("member_expression", "selector_expression")
                ]
                out["routes"].append(
                    {
                        "line": line,
                        "text": f"{last.upper()} {path} {' '.join(handler)[:80]}",
                        "method": last.upper(),
                        "path": path,
                        "handler": handler_of(args),
                        "between": _between(src, args),
                        "named": _handler_name(src, args),
                    }
                )
            continue
        if (
            lang in ("javascript", "typescript", "tsx")
            and last in ("get", "post", "put", "patch", "delete", "all")
            and args is not None
            and ".route(" in callee
            and (path := _chained_path(src, node))
        ):
            handler = {
                "method": last.upper(),
                "path": path,
                "handler": handler_of(args, 0),
                "between": _between(src, args, 0),
                "named": _handler_name(src, args),
            }
            out["routes"].append({"line": line, "text": f"{last.upper()} {path}", **handler})
            continue
        is_log = (
            LOG_METHOD.search(last) and (LOGGER.search(obj) or obj in ("System.out", "System.err", "fmt", "log"))
        ) or callee in ("print", "println", "error_log", "log_message", "logger")
        if lang == "go" and re.fullmatch(r"[A-Z][a-z]+f", last) and LOG_METHOD.search(last) and obj != "fmt":
            is_log = True  # lo.Printf, l.Infof: only loggers have these names
        if (
            args is not None
            and any(SECRETISH.search(n) for n in _names(src, args, []))
            and len(out["secret_calls"]) < 200
        ):
            out["secret_calls"].append([last, line])
        weak_word = callee == "hash" and lang == "php" and (_first_string(src, args) or "").lower() in ("md5", "sha1")
        # in a chain (createHash('md5').update(x).digest) only the last link is this call; the others are looked at on their own
        weak_call = WEAK.search(last if "(" in callee else callee) and not _SIGNS.search(callee)
        if weak_call or weak_word:
            first = (_first_string(src, args) or "").lower()
            if not first and args is not None and args.named_children and args.named_children[0].type == "identifier":
                first = consts.get(_text(src, args.named_children[0]), "").lower()  # const ALG = 'md5'
            first = first.replace("-", "") if first in ("sha-1",) else first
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
                helper = _own_parameter(src, node, operands)
                if helper:
                    out["weak_helpers"].append([helper, line])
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
        if prot := protection_of(callee, _classify(_names(src, args, []), classify)[0]):
            out["protections"].append({**prot, "line": line})
        third = (
            bool(THIRD_PARTY.search(callee)) or head in sdk_objs or head in http_objs or bool(SDK_GLOBAL.match(head))
        )
        followed = followed or head in sdk_objs or (third and bool(_MESSAGE_LIBRARY.search(callee)))
        if third and head not in sdk_objs and head not in http_objs:
            url = _first_string(src, args)
            if url is not None and url.startswith(("/", "./", "../")):
                third = False  # the app's own address, not another company
        if _LOG_FORMAT.search(callee) and (m := _REQUEST_BODY.search(_text(src, args))):
            out["logs"].append({"line": line, "categories": [], "whole": [m.group(0)]})
            continue
        if is_log and (mine := _own_parameters(src, node)):
            given = [_text(src, a) for a in args.named_children]
            out["log_wrappers"] += [[name, line] for name in sorted(_handed_on(given, mine))]
        if not is_log:
            write = writes.get(node.id)
            at = _function_of(node) if held or held_whole else 0
            records = wtaint | {n for f, n in held_whole if f == at}
            data = write.data if write else [args]
            got = [n for d in data for n in [*_names(src, d, []), *_asked_fields(src, d)]]
            known = [t for n in got for t in taint.get(n, [])]
            known += [t for n in got for t in held.get((at, n.lstrip("$")), [])]
            cats, fields = _classify([*got, *known], in_log)
            whole = [w for d in data for w in _wholes(src, d, records)]
            said = " ".join(_text(src, d) for d in data)
            whole = sorted({*whole, *_name_of_a_person(said, records), *_sign_in_keys(said, [*got, *known])})
            if write:
                _to_file(out, write, line, callee, cats, whole, got, known, _own_parameters(src, node))
                for f in sorted(set(fields))[:4] if out["logs"] and out["logs"][-1]["line"] == line else ():
                    flow = {"line": line, "field": f, "category": in_log(f), "sink": "log", "call": callee[:60]}
                    out["flows"].append(flow)
            elif whole and is_log_object(callee):
                out["logs"].append({"line": line, "categories": cats, "whole": whole[:3]})
            elif (cats or whole) and len(out["given"]) < 300:
                out["given"].append([last, line, cats])
        stored = bool(
            STORAGE.search(callee)
            or (lang == "php" and STORAGE_PHP.search(callee))
            or (lang == "c_sharp" and STORAGE_CS.search(callee))
        )
        sink = "log" if is_log else ("third-party" if third else ("storage" if stored else None))
        if not sink:
            continue
        kind = in_log if sink == "log" else classify
        got = _names(src, args, [])
        at = _function_of(node) if held or held_whole else 0
        plain = [n.lstrip("$") for n in got]
        known = [t for n in got for t in taint.get(n, [])] + [t for n in plain for t in held.get((at, n), [])]
        got += known + (_asked_fields(src, args) if sink == "log" else [])
        cats, fields = _classify(got, kind)
        records = wtaint | {n for f, n in held_whole if f == at}
        whole = [] if sink == "storage" else _wholes(src, args, records)
        if sink != "storage":
            whole += _name_of_a_person(_text(src, args), records)
        if sink == "log" and (keys := _sign_in_keys(_text(src, args), got)):
            whole += keys
        if not cats and not whole:
            if sink != "storage" and not known and any(UNKNOWN_BODY.match(n) for n in plain):
                out["open_calls"].append({"line": line, "sink": sink, "call": callee[:60]})
            continue
        if sink == "log":
            out["logs"].append({"line": line, "categories": cats, "whole": sorted(set(whole))[:3]})
        for f in sorted(set(fields))[:4]:
            out["flows"].append({"line": line, "field": f, "category": kind(f), "sink": sink, "call": callee[:60]})
        for w in sorted(set(whole))[:2]:
            out["flows"].append(
                {"line": line, "field": f"{w} (whole record)", "category": None, "sink": sink, "call": callee[:60]}
            )
    if not followed and not any(x["sink"] == "third-party" for x in [*out["flows"], *out["open_calls"]]):
        if at := message_service_at(text):
            out["open_calls"].append({"line": at, "sink": "third-party", "call": "message service"})
    return out


# ---------------------------------------------------------------- Python (ast) flows to third parties and storage
def python_flows(source: str, classify) -> list[dict]:
    """Data flows from personal-data names to logs, network and storage in Python source."""
    import ast

    try:
        tree = parse_quietly(source)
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


# ---------------------------------------------------------------- shared rules for following data (stage A1, row 8)
SANITIZER_WORDS = {
    "mask", "masked", "redact", "redacted", "hash", "hashed", "encrypt", "encrypted", "anonymise", "anonymize",
    "anonymised", "anonymized", "pseudonymise", "pseudonymize", "pseudonymous", "pseudonym", "tokenise", "tokenize",
    "tokenised", "tokenized", "obfuscate", "scrub", "sanitize", "sanitise", "lastfour", "last4",
}  # fmt: skip
SECRET_WORDS = {
    "pw",
    "pwd",
    "pass",
    "passwd",
    "password",
    "passwords",
    "passphrase",
    "passcode",
    "pin",
    "otp",
    "secret",
}
# A whole record about a person, or a whole request body, reaching a log or another company (Needs Review)
PERSON_OBJECT = re.compile(
    r"^(user|users|customer|customers|member|members|patient|patients|student|students|employee|employees|profile|"
    r"account|person|people|applicant|applicants|subscriber|lead|candidate|borrower|guest|visitor|citizen|"
    r"beneficiary|guardian|current_user|currentuser|me)$",
    re.I,
)
WHOLE_REQUEST = re.compile(
    r"^(request|req|ctx\.request|self\.request|flask\.request)\.(json|data|form|POST|GET|body|args|values|query|params|"
    r"query_params)$"
)
WHOLE_CALL = {"to_dict", "dict", "model_dump", "as_dict", "asdict", "serialize", "get_json", "toJSON", "vars"}
SDK_GLOBAL = re.compile(
    r"^(clevertap|moengage|Moengage|webengage|mixpanel|amplitude|posthog|heap|analytics|gtag|fbq|ttq|snaptr|_hsq|"
    r"Intercom|FS|LogRocket|hj|braze|appboy|Sentry|dataLayer|branch|AppsFlyer|firebase)$"
)


def _words(name: str) -> set[str]:
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name or "")
    return {p for p in re.split(r"[^a-z0-9]+", s.lower()) if p}


def is_sanitizer(callee: str) -> bool:
    """A masking or hashing helper, by whole words of its name: mask_email, hashPhone; never rehash_table."""
    return bool(_words(callee.split(".")[-1]) & SANITIZER_WORDS)


def is_secret(name: str) -> bool:
    return bool(_words(name) & SECRET_WORDS)


def _sdk_names() -> list[str]:
    from .. import rulepack

    return [s["match"].lower().strip("@/") for s in rulepack.load()["sdks"]["sdks"]]


# ---------------------------------------------------------------- Python: imports, aliases and simple assignments
_PY_LOGGER_FACTORY = re.compile(r"(^|\.)(getLogger|get_logger|getChild)$")
_PY_HTTP_CLIENT = re.compile(
    r"^(requests\.(Session|session)|httpx\.(Client|AsyncClient)|aiohttp\.ClientSession|urllib3\.PoolManager)$"
)
_PY_THIRD_PARTY = re.compile(
    r"^(urllib\.request\.(urlopen|Request)|http\.client\.\w+|aiohttp\.\w+|urllib3\.\w+|httpx\.\w+)$"
)
_PY_WEAK = {
    "hashlib.md5",
    "hashlib.sha1",
    "Crypto.Hash.MD5.new",
    "Crypto.Hash.SHA1.new",
    "md5.new",
    "sha.new",
    "_md5.md5",
}
_PY_LOG_PLAIN = {"print", "pprint.pprint", "sys.stdout.write", "sys.stderr.write"}
PY_LOG_METHODS = {"debug", "info", "warning", "warn", "error", "exception", "critical", "fatal", "log"}
PY_LOGGER_NAME = re.compile(r"(^|_)(log|logger|logging|logs)$", re.I)


# The library of a company that sends SMS or e-mail, in any language, as it stands in an import line. A client that is kept
# in a class, or handed out by a function, cannot be followed: "could not confirm", never a pass.
_MESSAGE_LIBRARY = re.compile(
    r"\b(?i:twilio|sendgrid|plivo|vonage|nexmo|messagebird|mailgun|postmark|msg91|gupshup|textlocal|kaleyra|exotel)|"
    r"@aws-sdk/client-(?:sns|sesv2|ses|pinpoint)\b|\bservices[./](?:sns|sesv2|ses|simpleemail|pinpoint)\b|"
    r"\bservice/(?:sns|sesv2|ses|pinpoint)\b|\bAws\\(?:Sns|Ses|SesV2|Pinpoint)\b|"
    r"\bAmazon\.(?:SimpleNotificationService|SimpleEmail|Pinpoint)"
)
_IMPORT_LINE = re.compile(
    r"""^\s*(?:import|from|use|using)\b|\brequire(?:_once)?\b|^\s*(?:[\w.]+\s+)?"[\w.-]+/[\w./-]+"\s*$"""
)
_MESSAGE_CLIENT = re.compile(r"\bnew\s+AWS\.(?:SNS|SES|SESV2|Pinpoint)\(")  # aws-sdk of JavaScript, version 2


def message_service_at(source: str) -> int:
    """The line where a file takes the library of a message service, or 0."""
    if not _MESSAGE_LIBRARY.search(source) and not _MESSAGE_CLIENT.search(source):
        return 0
    for n, line in enumerate(source.splitlines(), 1):
        if len(line) <= 400 and (
            _MESSAGE_CLIENT.search(line) or (_MESSAGE_LIBRARY.search(line) and _IMPORT_LINE.search(line))
        ):
            return n
    return 0


_AWS_MESSAGES = re.compile(r"^boto3\.(client|resource):(sns|ses|sesv2|pinpoint|sms-voice)$")
# The receiver of a message, in the words of that library: clear under any name of the client
_MESSAGE_TO = {
    "PhoneNumber": (re.compile(r"publish"), "PHONE"),
    "DestinationPhoneNumber": (re.compile(r"send_\w+_message"), "PHONE"),
    "Destination": (re.compile(r"send_(bulk_|templated_)?(templated_)?email"), "EMAIL"),
    "Destinations": (re.compile(r"send_(raw|bulk_templated)_email"), "EMAIL"),
}


def _joined(node) -> list:
    """The parts of "a" + b + "c", and of "%s" % b."""
    import ast

    return [*_joined(node.left), *_joined(node.right)] if isinstance(node, ast.BinOp) else [node]


def _is_company_library(module: str) -> bool:
    """Is this module the library of another company (sdks.yaml), such as stripe or firebase_admin.messaging?"""
    first = module.lower().split(".")[0].replace("_", "-")
    return bool(re.match(r"firebase-admin", first)) or any(len(w) > 3 and first.startswith(w) for w in _sdk_names())


def python_analysis(source: str, classify, in_log=None) -> dict | None:
    """Logs, flows to other companies and storage, weak hashes and Sentry settings in Python source, following
    imports (`import requests as rq`, `from requests import post`), simple assignments (a logger, a session, a hash
    object, a payload or a renamed field built earlier) and whole objects. None when the file does not parse."""
    import ast

    from . import logfiles

    try:
        tree = parse_quietly(source)
    except (SyntaxError, ValueError):
        return None
    in_log = in_log or classify
    alias: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                alias[a.asname or a.name.split(".")[0]] = a.name if a.asname else a.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for a in node.names:
                alias[a.asname or a.name] = f"{node.module}.{a.name}"

    def dotted(fn) -> str:
        parts = []
        while True:
            if isinstance(fn, ast.Attribute):
                parts.append(fn.attr)
                fn = fn.value
            elif isinstance(fn, ast.Call):
                parts.append("()")
                fn = fn.func
            else:
                break
        if not isinstance(fn, ast.Name):
            return ""
        parts.append(alias.get(fn.id, fn.id))
        return ".".join(reversed(parts)).replace(".()", "()")

    loggers: set[str] = set()
    log_funcs: set[str] = set()
    clients: set[str] = set()
    company = {k for k, mod in alias.items() if _is_company_library(mod)}  # stripe, razorpay, messaging, sns below
    weak_objs: set[str] = set()
    consts: dict[str, str] = {}
    taint: dict[str, list[str]] = {}
    whole_taint: set[str] = set()

    def root(fn) -> str:
        """The first name of a call: razorpay in razorpay.Client(...), client in self.client.customer.create(...)."""
        last = ""
        while isinstance(fn, (ast.Attribute, ast.Call)):
            if isinstance(fn, ast.Attribute):
                last = fn.attr
            fn = fn.value if isinstance(fn, ast.Attribute) else fn.func
        name = fn.id if isinstance(fn, ast.Name) else ""
        return last if name in ("self", "cls") else name

    def names(node) -> list[str]:
        """Names whose values reach an expression; anything wrapped by a masking helper is left out."""
        if node is None:
            return []
        if isinstance(node, ast.Call):
            if is_sanitizer(dotted(node.func) or getattr(node.func, "attr", "")):
                return []
            got = [n for a in [*node.args, *[k.value for k in node.keywords]] for n in names(a)]
            return got + (names(node.func.value) if isinstance(node.func, ast.Attribute) else [])
        if isinstance(node, ast.Name):
            return [node.id, *taint.get(node.id, [])]
        if isinstance(node, ast.Attribute):
            return [node.attr]
        if isinstance(node, ast.Subscript):
            k = node.slice
            return names(node.value) + ([k.value] if isinstance(k, ast.Constant) and isinstance(k.value, str) else [])
        if isinstance(node, ast.JoinedStr):
            return [n for v in node.values if isinstance(v, ast.FormattedValue) for n in names(v.value)]
        if isinstance(node, ast.FormattedValue):
            return names(node.value)
        if isinstance(node, ast.Dict):
            keys = [k.value for k in node.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)]
            return keys + [n for v in node.values for n in names(v)]
        if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            return [n for e in node.elts for n in names(e)]
        if isinstance(node, ast.BinOp):
            return names(node.left) + names(node.right)
        if isinstance(node, ast.BoolOp):
            return [n for v in node.values for n in names(v)]
        if isinstance(node, ast.IfExp):
            return names(node.body) + names(node.orelse)
        if isinstance(node, (ast.Starred, ast.Await)):
            return names(node.value)
        return []

    def asked(node) -> list[str]:
        """Fields read by their name from a request or a record: request.form.get("aadhaar")."""
        if isinstance(node, ast.Call):
            if is_sanitizer(dotted(node.func) or getattr(node.func, "attr", "")):
                return []
            of = getattr(node.func, "value", None)
            name = of.id if isinstance(of, ast.Name) else getattr(of, "attr", "")
            first = node.args[0].value if node.args and isinstance(node.args[0], ast.Constant) else None
            if isinstance(first, str) and getattr(node.func, "attr", "") in ("get", "getlist", "getfirst", "pop"):
                if _ASKED.match(name) or PERSON_OBJECT.match(name):
                    return [first]
        return [f for ch in ast.iter_child_nodes(node) for f in asked(ch)]

    def wholes(node) -> list[str]:
        """Whole person records and whole request bodies that reach an expression."""
        if node is None:
            return []
        if isinstance(node, ast.Name):
            return [node.id] if PERSON_OBJECT.match(node.id) or node.id in whole_taint else []
        if isinstance(node, ast.Attribute):
            d = dotted(node)
            return [d] if WHOLE_REQUEST.match(d) or node.attr == "__dict__" else []
        if isinstance(node, ast.Call):
            d = dotted(node.func) or getattr(node.func, "attr", "")
            last = d.split(".")[-1]
            if is_sanitizer(d):
                return []
            if last in WHOLE_CALL:
                inner = (
                    node.args[0]
                    if (not isinstance(node.func, ast.Attribute) and node.args)
                    else getattr(node.func, "value", None)
                )
                if inner is not None and (
                    wholes(inner) or (isinstance(inner, ast.Name) and PERSON_OBJECT.match(inner.id))
                ):
                    return [f"{getattr(inner, 'id', 'record')}.{last}()"]
                if last == "get_json" and "request" in d:
                    return [d]
            return [w for a in [*node.args, *[k.value for k in node.keywords]] for w in wholes(a)]
        if isinstance(node, ast.Dict):
            return [w for v in node.values for w in wholes(v)]
        if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            return [w for e in node.elts for w in wholes(e)]
        if isinstance(node, ast.BoolOp):
            return [w for v in node.values for w in wholes(v)]
        if isinstance(node, ast.IfExp):
            return wholes(node.body) + wholes(node.orelse)
        if isinstance(node, ast.JoinedStr):
            return [w for v in node.values if isinstance(v, ast.FormattedValue) for w in wholes(v.value)]
        return []

    def is_weak_call(call) -> bool:
        d = dotted(call.func)
        if d in _PY_WEAK:
            return True
        first = call.args[0] if call.args else None
        alg = first.value if isinstance(first, ast.Constant) else consts.get(getattr(first, "id", ""), "")
        return d == "hashlib.new" and str(alg).lower().replace("-", "") in ("md5", "sha1")

    def log_target(fn) -> bool:
        if not isinstance(fn, ast.Attribute) or fn.attr not in PY_LOG_METHODS:
            return False
        v = fn.value
        if isinstance(v, ast.Name):
            return (
                v.id in loggers or bool(PY_LOGGER_NAME.search(v.id)) or alias.get(v.id) in ("logging", "loguru.logger")
            )
        if isinstance(v, ast.Attribute):
            return bool(PY_LOGGER_NAME.search(v.attr))
        if isinstance(v, ast.Call):
            return bool(_PY_LOGGER_FACTORY.search(dotted(v.func)))
        return False

    assigns = sorted(
        (n for n in ast.walk(tree) if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None),
        key=lambda n: (n.lineno, n.col_offset),
    )
    for _ in range(2):  # twice, so a name assigned from another assigned name is followed
        for n in assigns:
            targets = n.targets if isinstance(n, ast.Assign) else [n.target]
            tnames = [t.id for t in targets if isinstance(t, ast.Name)]
            tnames += [t.attr for t in targets if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name)]
            v = n.value
            for t in tnames:
                if isinstance(v, ast.Call) and _PY_LOGGER_FACTORY.search(dotted(v.func)):
                    loggers.add(t)
                elif isinstance(v, ast.Call) and _PY_HTTP_CLIENT.match(dotted(v.func)):
                    clients.add(t)
                elif isinstance(v, ast.Call) and (
                    _AWS_MESSAGES.match(dotted(v.func) + ":" + str(getattr((v.args or [None])[0], "value", "")))
                    or root(v.func) in company
                ):
                    company.add(t)
                elif isinstance(v, ast.Call) and is_weak_call(v):
                    weak_objs.add(t)
                elif isinstance(v, ast.Attribute) and log_target(v):
                    log_funcs.add(t)
                elif isinstance(v, ast.Constant) and isinstance(v.value, str):
                    consts[t] = v.value
                else:
                    got = [x for x in names(v) if x != t]
                    if got:
                        taint[t] = got[:20]
                    if wholes(v):
                        whole_taint.add(t)

    out: dict = {"logs": [], "flows": [], "hashes": [], "sentry": [], "protections": [], "functions": [], "schemas": []}
    out |= {
        "open_calls": [],
        "weak_helpers": [],
        "secret_calls": [],
        "log_helpers": [],
        "given": [],
        "log_wrappers": [],
    }
    out["defined"] = [n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))][:2000]
    writes = logfiles.python_writes(tree, dotted)
    senders, followed = [], False  # clients of a message service, and whether a call through one was read
    inside = {}  # call -> the function around it, to find helpers that hash what they are given
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            inside |= {id(c): fn for c in ast.walk(fn) if isinstance(c, ast.Call)}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        d = dotted(node.func)
        args = [*node.args, *[k.value for k in node.keywords]]
        line = node.lineno
        callee = d or getattr(node.func, "attr", "")
        if callee and (
            prot := protection_of(callee, sorted({c for a in args for n in names(a) if (c := classify(n))}))
        ):
            out["protections"].append({**prot, "line": line})
        if _AWS_MESSAGES.match(d + ":" + str(getattr((node.args or [None])[0], "value", ""))):
            senders.append(line)
        for k in node.keywords if isinstance(node.func, ast.Attribute) else ():
            method, kind_ = _MESSAGE_TO.get(k.arg or "", (None, ""))
            if method and method.fullmatch(node.func.attr) and not isinstance(k.value, ast.Constant):
                followed = True
                if root(node.func) in company and kind_ in {classify(n) for n in names(k.value)}:
                    continue  # read below, under the name that the project uses
                flow = {"line": line, "field": k.arg, "category": kind_, "sink": "third-party", "call": callee[:60]}
                out["flows"].append(flow)
        if d == "sentry_sdk.init":
            kw = {k.arg: k.value for k in node.keywords if k.arg}
            pii = kw.get("send_default_pii")
            out["sentry"].append(
                {
                    "line": line,
                    "send_default_pii": isinstance(pii, ast.Constant) and pii.value is True,
                    "data_collection": "data_collection" in kw,
                }
            )
            continue
        if len(out["secret_calls"]) < 200 and any(is_secret(n) for a in args for n in names(a)):
            out["secret_calls"].append([callee.split(".")[-1], line])
        weak = is_weak_call(node)
        if not weak and isinstance(node.func, ast.Attribute) and node.func.attr == "update":
            weak = isinstance(node.func.value, ast.Name) and node.func.value.id in weak_objs
        if weak:
            operands = [n for a in args for n in names(a)]
            fn = inside.get(id(node))
            if fn is not None and set(operands) & {a.arg for a in [*fn.args.args, *fn.args.kwonlyargs]}:
                out["weak_helpers"].append([fn.name, line])
            if operands:
                cats = sorted({c for n in operands if (c := classify(n))})
                out["hashes"].append(
                    {
                        "line": line,
                        "categories": cats,
                        "callee": d[:60] or "update",
                        "password": any(is_secret(n) for n in operands),
                        "direct": any(is_secret(n) for n in operands),
                    }
                )
            continue
        is_log = (
            d in _PY_LOG_PLAIN
            or (d.startswith("logging.") and d.split(".")[-1] in PY_LOG_METHODS)
            or (isinstance(node.func, ast.Name) and node.func.id in log_funcs)
            or log_target(node.func)
        )
        third = bool(THIRD_PARTY.search(d) or _PY_THIRD_PARTY.match(d)) or (
            isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id in clients
            and node.func.attr in ("post", "put", "patch", "get", "request", "send", "delete")
        )
        if isinstance(node.func, ast.Attribute) and root(node.func) in company:
            third = followed = True
        if not is_log:
            write = writes.get(id(node))
            data = write.data if write else args
            got = [n for a in data for n in [*names(a), *asked(a)]]
            cats = sorted({c for n in got if (c := in_log(n))})
            parts = [p for a in data for p in (_joined(a) if write else [a])]
            whole = [w for a in parts for w in wholes(a)]
            whole += _sign_in_keys(" ".join(str(a.value) for a in parts if isinstance(a, ast.Constant)), got)
            if write:
                around = inside.get(id(node))
                mine = [*around.args.args, *around.args.kwonlyargs] if around is not None else []
                known = [t for n in got for t in taint.get(n, [])]
                params = {a.arg: around.name for a in mine if a.arg not in ("self", "cls")}
                _to_file(out, write, line, d, cats, whole, got, known, params)
                for f in (
                    sorted({n for n in got if in_log(n)})[:4] if out["logs"] and out["logs"][-1]["line"] == line else ()
                ):
                    out["flows"].append(
                        {"line": line, "field": f, "category": in_log(f), "sink": "log", "call": d[:60]}
                    )
            elif whole and is_log_object(callee):
                out["logs"].append({"line": line, "categories": cats, "whole": sorted(set(whole))[:3]})
            elif (cats or whole) and len(out["given"]) < 300:
                out["given"].append([callee.split(".")[-1], line, cats])
        if is_log and (around := inside.get(id(node))) is not None:
            mine = {
                a.arg: around.name for a in [*around.args.args, *around.args.kwonlyargs] if a.arg not in ("self", "cls")
            }
            out["log_wrappers"] += [[n, line] for n in sorted(_handed_on([ast.unparse(a) for a in args], mine))]
        sink = "log" if is_log else ("third-party" if third else ("storage" if STORAGE.search(d) else None))
        if not sink:
            continue
        kind = in_log if sink == "log" else classify
        fields = [n for a in args for n in [*names(a), *(asked(a) if sink == "log" else [])]]
        cats = sorted({c for n in fields if (c := kind(n))})
        whole = sorted({w for a in args for w in wholes(a)}) if sink != "storage" else []
        if sink == "log":
            said = " ".join(str(a.value) for a in args if isinstance(a, ast.Constant))
            whole += _sign_in_keys(said, fields)
        if sink == "log" and (cats or whole):
            out["logs"].append({"line": line, "categories": cats, "whole": whole[:3]})
        plain = {a.id for a in args if isinstance(a, ast.Name)}
        if (
            not cats
            and not whole
            and sink != "storage"
            and any(UNKNOWN_BODY.match(n) and n not in taint for n in plain)
        ):
            out["open_calls"].append({"line": line, "sink": sink, "call": d[:60]})
        for f in sorted({n for n in fields if kind(n)})[:4]:
            out["flows"].append({"line": line, "field": f, "category": kind(f), "sink": sink, "call": d[:60]})
        for w in whole[:2]:
            out["flows"].append(
                {"line": line, "field": f"{w} (whole record)", "category": None, "sink": sink, "call": d[:60]}
            )
    if not followed and not senders and (at := message_service_at(source)):
        senders.append(at)
    if senders and not followed:  # a client that is kept in a class or handed out by a function: never a pass
        out["open_calls"] += [{"line": n, "sink": "third-party", "call": "message service"} for n in senders[:3]]
    _python_proofs(tree, source, classify, out)
    return out


_PY_ROUTE = re.compile(
    r"@(?=(?P<on>[\w.]+)\.)[\w.]+\.(?P<verb>get|post|put|patch|delete|route|api_route)\(\s*['\"](?P<path>[^'\"]*)['\"]",
    re.I,
)
_PY_PREFIX = re.compile(r"(\w+)\s*=\s*\w*(?:Router|Blueprint)\(([^)]*)\)")
_PY_VERB = re.compile(r"methods\s*=\s*[\[(]\s*['\"](\w+)['\"]\s*,?\s*[\])]")
_PY_MODEL_BASE = re.compile(r"Model|Base|SQLModel|Document|Entity|Table|DeclarativeBase", re.I)
# ModelViewSet, ModelSerializer, ModelForm and ModelAdmin show or change records; they are no table
_PY_NO_TABLE = re.compile(
    r"ViewSet|View\b|Serializer|Form\b|Admin|Filter|Manager|Mixin|Resource|TestCase|Factory|Command", re.I
)


def _python_proofs(tree, source: str, classify, out: dict) -> None:
    """Functions (what each one does, and the route it serves) and table classes (fields, encrypted fields, history)."""
    import ast

    lines = source.splitlines()
    adult = ("18", *(m.group(1) for m in ADULT_CONST.finditer(source)))
    prefixes = {}  # router = APIRouter(prefix="/me"), Blueprint("me", url_prefix="/me")
    for m in _PY_PREFIX.finditer(source):
        if p := re.search(r"prefix\s*=\s*['\"]([^'\"]+)", m.group(2)):
            prefixes[m.group(1)] = p.group(1)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            body = list(node.body)
            first = body[0] if body else None
            if (
                isinstance(first, ast.Expr)
                and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str)
            ):
                body = body[1:]  # a docstring says nothing about what the code does
            if body:
                start, end = body[0].lineno, max(getattr(b, "end_lineno", b.lineno) or b.lineno for b in body)
                text = "\n".join(lines[start - 1 : end])
                if start == node.lineno:  # one-line function: keep only what follows the colon
                    text = text.split(":", 1)[-1] if text.lstrip().startswith(("def ", "async def ")) else text
            else:
                text = ""
            head = "\n".join("@" + (ast.get_source_segment(source, d) or "") for d in node.decorator_list)
            until = max(node.lineno, node.body[0].lineno - 1) if node.body else node.lineno
            head += "\n" + "\n".join(
                lines[node.lineno - 1 : min(until, node.lineno + 30)]
            )  # a signature can take several lines
            facts = function_facts(node.name, node.lineno, head, _strip_comments(text, "python"), classify, adult)
            if m := _PY_ROUTE.search(head):
                verb = m.group("verb").upper()
                if verb.endswith("ROUTE") and (one := _PY_VERB.search(head)):
                    verb = one.group(1).upper()
                parts = (prefixes.get(m.group("on"), ""), m.group("path"))
                facts["route"] = {"method": verb, "path": "/" + "/".join(p.strip("/") for p in parts if p.strip("/"))}
            elif "frappe.whitelist" in head:
                facts["route"] = {"method": "POST", "path": "/" + node.name}
            out["functions"].append(facts)
        elif isinstance(node, ast.ClassDef):
            fields, encrypted, table, history = [], [], None, False
            for st in node.body:
                target = (
                    st.targets[0]
                    if isinstance(st, ast.Assign) and len(st.targets) == 1
                    else getattr(st, "target", None)
                )
                value = getattr(st, "value", None)
                if not isinstance(target, ast.Name):
                    continue
                if target.id == "__tablename__" and isinstance(value, ast.Constant):
                    table = str(value.value)
                    continue
                code = ast.unparse(value) if value is not None else ""
                if "HistoricalRecords(" in code:
                    history = True
                    continue
                fields.append(target.id)
                calls = [x for x in ast.walk(value) if isinstance(x, ast.Call)] if value is not None else []
                if any(
                    _words(ast.unparse(c.func).replace(".", "_")) & {"encrypted", "encrypt", "encryptedtype"}
                    or any(
                        k.arg == "encrypted" and isinstance(k.value, ast.Constant) and k.value.value is True
                        for k in c.keywords
                    )
                    for c in calls
                ):
                    encrypted.append(target.id)
            bases = " ".join(ast.unparse(b) for b in node.bases)
            if len(fields) >= 2 and (table or _PY_MODEL_BASE.search(bases)) and not _PY_NO_TABLE.search(bases):
                out["schemas"].append(
                    {
                        "name": node.name,
                        "table": table,
                        "fields": fields[:60],
                        "line": node.lineno,
                        "encrypted": encrypted,
                        "history": history,
                    }
                )


# ---------------------------------------------------------------- JavaScript: imports, instances and assignments
FUNCTION_NODES = {
    *("function_declaration", "method_declaration", "function_expression", "arrow_function", "method_definition"),
    *("func_literal", "constructor_declaration", "function_definition", "lambda_expression", "anonymous_function"),
    *("local_function_statement", "anonymous_function_creation_expression"),
}
# Calls that give back what they were given, in another form: json.Marshal(payload), new StringContent(json), to.trim()
_SAME_DATA = re.compile(
    r"(?i)(marshal|serialize|encode|stringify|tojson|asstring|stringcontent|jsoncontent|formurlencoded|newreader|newbuffer|"
    r"bytes|format|sprintf|concat|valueof|tostring|trim|strip|lower|upper|entity|multipart|collect|compact|merge|append|"
    r"join|copy|clone|map\.of|list\.of|aslist|await|array)"
)
_PUTS = re.compile(
    r"^(put|add|append|set|param|addParam|queryParam|addParameter|addQueryParameter|with|setRequestBody|data)$"
)
_PERSON_TYPE = re.compile(
    r"^(login|register|registration|sign_?(up|in)|user|customer|patient|member|employee|student|profile|account|person|"
    r"contact|kyc|applicant|candidate|onboard\w*|checkout|lead|guest|borrower|beneficiary|guardian|credentials?)\w*?"
    r"(request|req|dto|model|form|command|input|payload|entity|vo|data|info|details)?$",
    re.I,
)
# Names that say nothing about what they hold. When one goes to another company and it is not known what is in it, the scan
# does not say "passed"
UNKNOWN_BODY = re.compile(
    r"^(payload|body|data|json|params|request|req|dto|form|content|props|properties|attributes|traits|record|obj|object|"
    r"input|fields|values|args|kwargs|options|entity|model)$",
    re.I,
)


def _function_of(node) -> int:
    """The function around a node: a variable of one function says nothing about the same name in another."""
    while node is not None and node.type not in FUNCTION_NODES:
        node = node.parent
    return node.id if node is not None else 0


def _bindings(src: bytes, tree, lang: str) -> tuple[dict, set]:
    """({(function, name): names that reached it}, {(function, name) that hold a whole record}) for Java, Go, PHP and C#:
    simple assignments, entries put into a map or an array, and parameters whose type is a record of a person."""
    taint: dict = {}
    whole: set = set()

    def plain(node) -> str:
        return _text(src, node).lstrip("$").strip()

    def bind(target, value, at):
        if target is None or value is None:
            return
        while target.type in (
            "subscript_expression",
            "index_expression",
            "element_access_expression",
            "expression_list",
        ):
            if not target.named_children:  # $data['phone'] = ..., m["email"] = ...
                return
            target = target.named_children[0]
        if target.type not in ("identifier", "variable_name", "simple_identifier"):
            return
        key = (at, plain(target))
        got = [n for n in _names_from(src, value) if n != key[1]]
        got += [t for n in got for t in taint.get((at, n), [])]
        if got:
            taint[key] = [*dict.fromkeys([*taint.get(key, []), *got])][:40]
        given = value
        while (
            given.type in ("expression_list", "await_expression", "parenthesized_expression") and given.named_children
        ):
            given = given.named_children[0]
        back = given.type in CALLS and not _SAME_DATA.search(_callee(src, given).split(".")[-1])
        if not back and _wholes(src, value, {n for f, n in whole if f == at}):  # err := save(user) is no user
            whole.add(key)

    found = []
    stack = [tree.root_node]
    while stack:
        nd = stack.pop()
        stack.extend(nd.children)
        found.append(nd)
    found.sort(key=lambda n: n.start_byte)
    for _ in range(2):  # twice, so that a name built from another built name is followed
        for nd in found:
            at = _function_of(nd)
            if nd.type == "variable_declarator":
                name = nd.child_by_field_name("name")
                value = nd.child_by_field_name("value") or (
                    nd.named_children[-1] if len(nd.named_children) > 1 else None
                )
                bind(name, value, at)
            elif nd.type in ("assignment_expression", "short_var_declaration", "assignment_statement"):
                bind(nd.child_by_field_name("left"), nd.child_by_field_name("right"), at)
            elif nd.type == "var_spec":
                bind(nd.child_by_field_name("name"), nd.child_by_field_name("value"), at)
            elif nd.type in CALLS and "." in (callee := _callee(src, nd)):
                holder, _, last = callee.rpartition(".")
                if _PUTS.match(last[:1].lower() + last[1:]) and re.fullmatch(r"\w+", holder) and _args(nd) is not None:
                    got = _names(src, _args(nd), [])
                    got += [t for n in got for t in taint.get((at, n.lstrip("$")), [])]
                    if (at, holder) in taint or got:
                        taint[(at, holder)] = [*dict.fromkeys([*taint.get((at, holder), []), *got])][:40]
            elif nd.type in ("formal_parameter", "parameter", "simple_parameter", "parameter_declaration"):
                kind, name = nd.child_by_field_name("type"), nd.child_by_field_name("name")
                words = _text(src, kind).split(".")[-1].strip("*&?[]") if kind is not None else ""
                if name is not None and _PERSON_TYPE.match(words) and re.search(r"[a-z]", words):
                    whole.add((at, plain(name)))
    return taint, whole


def _names_from(src: bytes, value) -> list[str]:
    """The names whose content a value holds. What a call returns is not what it was given: the user that
    repository.save(new User(email)) gives back is a record, not the e-mail address."""
    if value is None:
        return []
    if value.type in ("await_expression", "expression_list", "parenthesized_expression", "cast_expression"):
        return [n for ch in value.named_children for n in _names_from(src, ch)]
    if value.type in CALLS and value.type not in ("object_creation_expression", "new_expression"):
        callee = _callee(src, value)
        args = _args(value)
        if args is not None and args.named_children and not _SAME_DATA.search(callee.split(".")[-1]):
            return []
        if args is None or not args.named_children:
            return [callee.split(".")[-1], *callee.split(".")[:-1]]  # user.getPhone()
    if value.type in ("object_creation_expression", "new_expression") and not _SAME_DATA.search(_callee(src, value)):
        kids = [
            c
            for c in value.named_children
            if c.type in ("initializer_expression", "anonymous_object_creation_expression")
        ]
        return [n for c in kids for n in _names(src, c, [])]
    return _names(src, value, [])


def _js_bindings(src: bytes, tree, lang: str):
    """(SDK objects, HTTP instances with another company's base address, string constants, names assigned from
    personal data, names assigned from whole records) for JavaScript and TypeScript."""
    sdk_objs: set[str] = set()
    http_objs: set[str] = set()
    consts: dict[str, str] = {}
    taint: dict[str, list[str]] = {}
    wtaint: set[str] = set()
    if lang not in ("javascript", "typescript", "tsx"):
        return sdk_objs, http_objs, consts, taint, wtaint
    words = _sdk_names()

    def sdk(mod: str) -> bool:
        mod = mod.lower()
        return bool(mod) and not mod.startswith(".") and any(w and w in mod for w in words)

    stack = [tree.root_node]
    while stack:
        nd = stack.pop()
        stack.extend(nd.children)
        if nd.type == "import_statement":
            source = nd.child_by_field_name("source")
            if source is not None and sdk(_text(src, source).strip("'\"`")):
                inner = [nd]
                while inner:
                    x = inner.pop()
                    inner.extend(x.children)
                    if x.type == "identifier":
                        sdk_objs.add(_text(src, x))
            continue
        if nd.type != "variable_declarator":
            continue
        name, val = nd.child_by_field_name("name"), nd.child_by_field_name("value")
        if name is None or val is None or name.type != "identifier":
            continue
        nm = _text(src, name)
        if val.type == "call_expression":
            c = _callee(src, val)
            if made := re.match(r"require\(['\"]([^'\"]+)['\"]\)", c):  # const stripe = require("stripe")(key)
                if sdk(made.group(1)):
                    sdk_objs.add(nm)
                continue
            if c == "require":
                if sdk(_first_string(src, _args(val)) or ""):
                    sdk_objs.add(nm)
                continue
            if c.endswith("axios.create") or c == "create" and "axios" in _text(src, val):
                if re.search(r"https?://", _text(src, _args(val)) if _args(val) is not None else ""):
                    http_objs.add(nm)
                continue
        if val.type == "string":
            consts[nm] = _text(src, val).strip("'\"`")
            continue
        got = [x for x in _names_from(src, val) if x != nm]
        if got:
            taint[nm] = got[:20]
        if _wholes(src, val, wtaint):
            wtaint.add(nm)
    return sdk_objs, http_objs, consts, taint, wtaint


def _wholes(src: bytes, node, wtaint=frozenset()) -> list[str]:
    """Whole person records and whole request bodies passed on (user, req.body, JSON.stringify(customer))."""
    if node is None:
        return []
    t = node.type
    if t in ("identifier", "shorthand_property_identifier", "variable_name"):
        n = _text(src, node).lstrip("$")
        return [n] if PERSON_OBJECT.match(n) or n in wtaint or n in ("_POST", "_REQUEST") else []
    if t in ("member_call_expression", "nullsafe_member_call_expression") and re.fullmatch(
        r"(?:\w+\.)?request\.(?:all|input|post|toArray|validated|except|json)", _callee(src, node)
    ):  # Laravel: $request->all()
        inner = _args(node)
        if inner is None or not inner.named_children or _callee(src, node).endswith("except"):
            return ["request." + _callee(src, node).split(".")[-1] + "()"]
    if t == "member_expression":
        txt = re.sub(r"\s+", "", _text(src, node))
        return [txt] if WHOLE_REQUEST.match(txt) else []
    if t in CALLS:
        c = _callee(src, node)
        if is_sanitizer(c):
            return []
        return _wholes(src, _args(node), wtaint)
    if t == "pair":
        return _wholes(src, node.child_by_field_name("value"), wtaint)
    if t in (
        "arguments",
        "object",
        "array",
        "spread_element",
        "parenthesized_expression",
        "template_string",
        "template_substitution",
        "ternary_expression",
        "binary_expression",
        "argument_list",
        "argument",
        "array_creation_expression",
        "array_element_initializer",
        "expression_list",
    ):
        return [w for ch in node.named_children for w in _wholes(src, ch, wtaint)]
    return []


# ---------------------------------------------------------------- proofs of controls (A1 follow-up)
# A control passes only when the code proves it. These read what one function does; repo.py joins them across files.
# A write to stored data: SQL, a database or ORM call, an instance saved or deleted, or a field set and then committed.
# Setting a field on a response, or updating a dictionary, is not a write.
_STORE = r"_?(?:db|dbcontext|context|session|repo|repository|cursor|cur|conn|connection|prisma|knex|em|entityManager|collection|manager|tx|trx)"
WRITE_CALL = re.compile(
    r"(?i:\b(INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM)\b)|"
    rf"(?i:\b{_STORE}\b)[\w.]{{0,120}}\.\s*(?i:save|update|update_one|updateOne|updateMany|delete|deleteOne|deleteMany|"
    r"delete_many|destroy|remove|insert|insertOne|insert_one|create|upsert|add|execute|executeUpdate|exec|commit|persist|"
    r"merge|flush)\s*\(|"
    r"\b[A-Z]\w*(?:\.objects)?\.(?:create|update|delete|destroy|insert|upsert|bulk_create|update_or_create|"
    r"get_or_create|remove|deleteMany|updateMany|updateOne|insertMany|save|deleteOne|replaceOne|"
    r"find(?:ById|One)And(?:Update|Delete|Remove|Replace))\s*\(|"
    r"->\s*(?:save|delete|destroy|forceDelete|update|fill)\s*\(|"
    r"\.\s*SaveChanges(?:Async)?\s*\(|"
    r"\b\w+(?:Repository|Repo)\.(?:save|saveAll|delete|deleteById|update|insert)\s*\(|"
    r"\.(?:save|delete|destroy)\(\s*\)"
)
_FIELD_SET = re.compile(
    r"\b(?!res\b|response\b|resp\b|reply\b|ctx\b|request\b|req\b|this\b|self\b)\w+(?:\.\w+)+\s*=(?!=)\s*\S"
)
_COMMIT = re.compile(r"\.(commit|save|flush|saveChanges|SaveChanges)\s*\(")
READ_CALL = re.compile(
    r"(?i:\bSELECT\b)|\bget_object_or_404\s*\(|"
    rf"(?i:\b{_STORE}\b)[\w.]{{0,120}}\.\s*(?i:get|filter|filter_by|find|findOne|find_one|findById|findUnique|findFirst|"
    r"findMany|query|select|execute|fetch|fetchall|fetchone)\s*\(|"
    r"\b[A-Z]\w*(?:\.objects|\.query)?\.(?:get|filter|filter_by|find|findOne|findById|findAll|findByPk|findUnique|"
    r"findFirst|findMany|all|first|where)\s*\(|\b(?:GetUserAsync|Find(?:ById)?Async|(?:First|Single)OrDefault(?:Async)?)\s*\(|\b\w+(?:Repository|Repo)\.find\w*\s*\("
)
RETURNS_PERSON = re.compile(
    r"(return|res\.json|res\.send|jsonify|JsonResponse|ResponseEntity\.ok)\s*+\(?+\s*+"
    r"(current_user|request\.user|req\.user|g\.user|currentUser)\b",
    re.I,
)
_DATE_WORD = re.compile(
    r"_at\b|date|time|login|seen|created|updated|closed|expir|cutoff|threshold|\bago\b|before|last_", re.I
)
_STRING_TEXT = re.compile(r"(\"\"\"|\'\'\'|\"|\'|`)(?:\\.|(?!\1)[^\\])*?\1", re.S)
STUB = re.compile(
    r"\b501\b|not[ _]?implemented|NotImplemented|HttpStatus\.NOT_IMPLEMENTED|unimplemented!\(|todo!\(", re.I
)
PERSON_REF = re.compile(
    r"current_user|currentUser|request\.user|req\.user|\bg\.user|get_current_user|getCurrentUser|AuthenticationPrincipal|"
    r"req\.auth|ctx\.state\.user|session\[\s*['\"]user|frappe\.session\.user|get_jwt_identity|Auth::user|"
    r"request\.auth|SecurityContextHolder|User\.Identity|authenticated_user|"
    r"auth\(\)\s*->\s*(user|id)\b|Auth::(user|id)\b|\$request\s*->\s*user\(\)|->\s*getUser\(\)|#\[CurrentUser\]|"
    r"get_current_user_id|wp_get_current_user|FindFirstValue\(|ClaimTypes\.NameIdentifier|User\.FindFirst|"
    r"HttpContext\.User|GetUserId\(|GetUserAsync\(\s*User",
    re.I,
)
_PERSON_NOUN = re.compile(
    r"^(user|customer|member|account|profile|patient|student|employee|applicant|candidate|lead|contact|subscriber|"
    r"people|person|client|guest|visitor|borrower|citizen|beneficiary|learner|pupil|child|parent|guardian|voter|"
    r"tenant|resident|passenger|driver|rider|donor|nominee|policyholder)s?$",
    re.I,
)
CONSENT_WORD = re.compile(r"consent|subscri|marketing|preference|opt[_-]?(out|in)\b|newsletter", re.I)
SELF_SCHEDULE = re.compile(
    r"@(periodic_task|scheduled_job|repeat_every|Scheduled|Cron|crontab|db_periodic_task|huey\.periodic_task|"
    r"\w+\.scheduled_job|\w+\.periodic_task|\w+\.cron)\b",
    re.I,
)
AUDIT_CALL = re.compile(
    r"\b([\w.]{0,80}(?:audit|access_?log|activity_?log)[\w.]{0,80}\.\s*(?:create|insert|insert_one|insertOne|save|log|record|"
    r"write|emit|info|track|objects\.create))\s*\(|\b(\w{0,80}(?:audit|log_access|record_access)\w{0,80})\s*\(|"
    r"\b(INSERT\s+INTO\s+\w{0,80}audit\w{0,80})",
    re.I,
)
PARENT_CONSENT = re.compile(
    r"(parent|parental|guardian)\w{0,40}?[_ ]?(consent|approval|permission|verif)|"
    r"(consent|approval|permission)\w{0,40}?[_ ]?(of[_ ]?)?(parent|guardian)",
    re.I,
)
# "age", "user_age", "ageInYears", "years_old"; not "page", "usage", "message" and not the age of an account or a file
AGE_NAME = r"(?<![a-z])(?:(?!account|file|cache|session|token|page|image)[a-z]+_)*(?:age|dob|birth\w*|years_?old)(?![a-z])(?:_\w+)?(?<!_days)(?<!_hours)"
ADULT_CONST = re.compile(r"\b(MIN_?AGE|ADULT_?AGE|AGE_?OF_?MAJORITY|MAJORITY_?AGE|LEGAL_?AGE)\s*=\s*18\b", re.I)
TIME_REF = re.compile(
    r"timedelta|interval|\bdays?\b|DATE_SUB|CURRENT_DATE|CURRENT_TIMESTAMP|datetime|Date\.now|\bago\b|"
    r"subtract|minus(Days|Months|Years)|relativedelta|dayjs|moment\(",
    re.I,
)
OLDER_THAN = re.compile(r"__lte?\s*=|\$lte?\b|\blte?\s*:|Op\.lte?\b|<=?|LessThan|isBefore|\bbefore\b", re.I)
DELETE_LINE = re.compile(
    r"DELETE\s+FROM|\.\s*(delete|destroy|deleteMany|delete_many|remove|anonymi[sz]e|purge|erase)\s*\(", re.I
)
DELETE_TARGET = (
    re.compile(r"DELETE\s+FROM\s+[`\"\[]?(\w+)", re.I),
    re.compile(r"\bprisma\.(\w+)\.(?:deleteMany|delete)\b"),
    re.compile(r"\bsession\.query\(\s*(\w+)"),
    re.compile(r"\bdelete\(\s*([A-Z]\w*)\s*\)"),
    re.compile(r"\b([A-Z]\w*)\.(?:objects|query|filter|where|delete|destroy|deleteMany|delete_many|remove)\b"),
    re.compile(r"\bdb\.(\w+)\.(?:deleteMany|delete_many|remove|delete)\b"),
)
_ON_WHAT = re.compile(
    r"(?<![\w.)\]])([\w.]+?)\s*(?:\(\s*\))?\s*\.\s*(?:delete|destroy|remove|anonymi[sz]e|purge|erase)\s*\(", re.I
)


def _delete_target(ln: str) -> str | None:
    """The table or record that a line deletes; "" when it is a database call that does not say; None when the line only
    takes an item out of a list, a cache or a map (handlers.remove(h))."""
    if found := next((m.group(1) for rx in DELETE_TARGET if (m := rx.search(ln))), ""):
        return found
    if re.search(r"DELETE\s+FROM|deleteMany|delete_many", ln, re.I) or re.search(rf"\b{_STORE}\b", ln, re.I):
        return ""
    on = _ON_WHAT.search(ln)
    last = on.group(1).split(".")[-1] if on else ""
    return last if last and _PERSON_NOUN.match(last) else None


ENCRYPT_WORDS = {
    "encrypt", "encrypted", "encryption", "seal", "tokenise", "tokenize", "tokenised", "tokenized",
    "pseudonymise", "pseudonymize", "hmac",  # not "mask": masking a log line or a screen leaves the stored value readable
}  # fmt: skip
PASSWORD_HASH_WORDS = {"bcrypt", "hashpw", "argon2", "scrypt", "pbkdf2", "make_password", "hashsync", "password_hash"}
PASSWORD_HASH_WORDS |= {"generate_password_hash", "set_password", "passlib"}
# the first thing it does is stop: whatever follows never runs
_ENDS_AT_ONCE = re.compile(
    r"\s*(?:abort\([^)]*\)|raise\b[^\n]*|return\b[^\n]*|res\.status\((?:40\d|501)\)[^\n]*)\n\s*\S"
)
_WITHDRAWS = re.compile(
    r"withdraw|revok|unsubscrib|opt(ed)?_?out|\bdelete\b|(?:consent|subscri|marketing|preference|opt)\w*\s*[=:]\s*(?:False|false|0|None|null)\b",
    re.I,
)
_GIVES = re.compile(r"(?:consent|subscribed|marketing|opt(?:ed)?_?in)\w*\s*=\s*(?:True|true|1)\b", re.I)
_COMPLAINT = re.compile(r"griev|complain|ticket|redress|dispute", re.I)
_NOMINEE = re.compile(r"nominee|nomination_?(?:for|person)|representative", re.I)
_AUDIT_VERB = re.compile(r"write|log|record|save|add|create|track|emit|store|insert|append|event|trail|entry", re.I)
_AUDIT_NOT = re.compile(
    r"(?:^|[._])(?:get|read|show|list|calc\w*|compute|fetch|export|render)|fee|strength|score|price", re.I
)
_NOOP = re.compile(r"^(pass|\.\.\.|return|returnNone|returnnull|return\w+|\{\}|\{return\w*\})*$")


def _strip_comments(text: str, lang: str) -> str:
    if lang == "python":
        return re.sub(r"(?m)(^|\s)#[^\n]*", r"\1", text)
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    return re.sub(r"(?m)(^|[^:'\"\\])//[^\n]*", r"\1", text)


def function_facts(name: str, line: int, head: str, body: str, classify, adult=("18",)) -> dict:
    """What one function does, for the control proofs: whether it reads, writes, returns, uses the signed-in person or
    consent, deletes old rows (and of which table), writes an audit record, checks an age against 18 together with a
    parent's consent, or does nothing at all. head: decorators and signature; body: the body without comments."""
    flat = re.sub(r"[\s;]+", "", body)
    code = _STRING_TEXT.sub('""', body)  # string text says nothing about what the code does (SQL is read from body)
    ages = "|".join(re.escape(a) for a in adult)
    snake = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", code)  # userAge and user_age read the same
    age = re.search(rf"\b{AGE_NAME}\s*(?:\)\s*)?(<|<=)\s*({ages})\b|\b({ages})\s*(>|>=)\s*{AGE_NAME}", snake, re.I)
    deletes = []
    for ln in body.splitlines():
        if not DELETE_LINE.search(ln):
            continue
        target = _delete_target(ln)
        if target is None:
            continue
        aged = bool(OLDER_THAN.search(ln)) and bool(_DATE_WORD.search(ln)) and bool(TIME_REF.search(body))
        deletes.append({"target": target, "aged": aged})
    audit = [next(g for g in m.groups() if g) for m in AUDIT_CALL.finditer(code)]
    audit += [m.group(3) for m in AUDIT_CALL.finditer(body) if m.group(3)]  # INSERT INTO audit_log ... (SQL text)
    audit = [
        a for a in audit if " " in a or (_AUDIT_VERB.search(a) and not _AUDIT_NOT.search(a))
    ]  # "calculate_audit_fee"
    words = {w for t in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", body) for w in [t]}
    return {
        "name": name,
        "line": line,
        "stub": bool(STUB.search(body)) or bool(_NOOP.match(flat)) or bool(_ENDS_AT_ONCE.match(code)),
        "noop": bool(_NOOP.match(flat)),
        "writes": bool(
            WRITE_CALL.search(code) or re.search(r"\b(INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM)\b", body, re.I)
        )
        or bool(_FIELD_SET.search(code) and _COMMIT.search(code)),
        "reads": bool(READ_CALL.search(code) or re.search(r"\bSELECT\b", body)) or bool(RETURNS_PERSON.search(code)),
        "person": bool(PERSON_REF.search(head + "\n" + code)),
        "consent": bool(CONSENT_WORD.search(code)),
        "withdraws": bool(_WITHDRAWS.search(body)) and not _GIVES.search(code),
        "complaint": bool(_COMPLAINT.search(code)),
        "nominee": bool(_NOMINEE.search(code)),
        "scheduled": bool(SELF_SCHEDULE.search(head)),
        "deletes": deletes[:5],
        "audit": [a.strip()[:60] for a in audit][:5],
        "pii": sorted({c for w in words if (c := classify(w))})[:8],
        "age": bool(age),
        "parent": bool(PARENT_CONSENT.search(code)),
        **more_facts(head, body, code, classify),
    }


# ---------------------------------------------------------------- stage B of feat/more-checks: three code checks
# A lookup of one record: get, find, filter or a SELECT. Its arguments say which record and whose.
LOOKUP_NAME = re.compile(
    r"^(get_object_or_404|get_or_404|first_or_404|find_by_id|get_by_id|getById|findById|findByPk|findOne|findOneBy|"
    r"findUnique|findFirst|findFirstOrThrow|findUniqueOrThrow|find|get|filter|filter_by|where|execute|raw|select|"
    r"retrieve|lookup|fetch\w*|load\w*|find\w*|get_\w+|get[A-Z]\w*|Get[A-Z]\w*|Find\w*|First|Take|"
    r"findOrFail|firstOrFail|FirstOrDefault\w*|SingleOrDefault\w*|Single\w*|First\w*|get_userdata|get_user_by|get_post)$"
)
_CALL = re.compile(r"(?<![\w$])([A-Za-z_$][\w.$]*+)\s*+\(([^;]*?)\)", re.S)
_TOKEN = re.compile(r"[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*")
ID_NAME = re.compile(r"^(id|pk|uuid|guid|_id|[a-z]\w*_(id|pk|uuid|no)|[a-z]\w*(Id|Pk|Uuid|No))$")
# The signed-in person bound to a name: user=Depends(get_current_user), me = req.user, @AuthenticationPrincipal User me
_BOUND_USER = re.compile(
    r"\b(\w++)\s*+(?::\s*+[\w\[\]., ]{1,120}+)?+\s*+=\s*(?:await\s+)?(?:Depends\(\s*)?(?:" + PERSON_REF.pattern + r")|"
    r"(?:AuthenticationPrincipal|CurrentUser)\s+\w+\s+(\w+)|\bPrincipal\s+(\w+)|"
    r"\b(\w++)\s*+(?::\s*+[\w\[\]., ]{1,120}+)?+\s*+=\s*(?:Depends|Security)\(\s*(?:get_)?current_\w+",
    re.I,
)
# Object permission or a role: whoever may open any record has been decided elsewhere, on purpose
AUTHZ = re.compile(
    r"check_object_permissions|has_object_permission|\bauthorize\w*\s*\(|\bcan\s*\(|\bcannot\s*\(|ability\.can|"
    r"ensure_?owner|assert_?owner|\bis_?owner|\bowns\s*\(|@PreAuthorize|@PostAuthorize|@Secured|@RolesAllowed|"
    r"permission_required|PermissionRequiredMixin|UserPassesTestMixin|admin_required|staff_member_required|"
    r"superuser_required|roles?_required|\bis_staff\b|\bis_superuser\b|\bis_admin\b|\bisAdmin\b|hasRole|has_role|"
    r"hasAuthority|requireRole|require_role|requireAdmin|\.role\s*(?:==|===|!=|!==)|"
    r"Gate::(allows|authorize|denies|check)|->\s*can\(|denyAccessUnlessGranted|#\[IsGranted|isGranted\(|"
    r"current_user_can\(|Authorize\(\s*(Policy|Roles)|AuthorizeAsync\(|IAuthorizationService",
)
_COMPARE = re.compile(r"==|!=|\bis not\b|\.equals\(|\.Equals\(")
REQUEST_INPUT = re.compile(
    r"\brequest\.(args|GET|POST|query_params|json|form|data|view_args)|\breq\.(params|query|body)|"
    r"@(PathVariable|RequestParam)|\bmux\.Vars\(|URLParam\(|\bc\.(Param|Query)\(|ctx\.params|params\[|"
    r"\$request\s*->\s*(input|query|route|get|all|get_param)\b|\$request\s*\[|\$_(GET|POST|REQUEST)\s*\[|"
    r"\[From(Route|Query|Body|Form)\]|Request\.(Query|Form|RouteValues)",
)
RECORD_NOUN = re.compile(
    r"^(order|invoice|booking|appointment|application|claim|policy|ticket|document|record|prescription|payment|"
    r"transaction|address|report|statement|loan|enrolment|enrollment|admission|consultation|visit|case|complaint|"
    r"message|chat|kyc|payslip|resume|cv|result|marksheet|certificate)s?$",
    re.I,
)
EXPORT = re.compile(
    r"\bcsv\.(writer|DictWriter)\b|\.to_csv\(|\.to_excel\(|\bopenpyxl\b|\bxlsxwriter\b|\bExcelJS\b|\bjson2csv\b|"
    r"Papa\.unparse|\bsend_file\(|\bsend_from_directory\(|\bFileResponse\(|\bStreamingResponse\(|\bres\.download\(|"
    r"\bres\.attachment\(|text/csv|application/pdf|spreadsheetml|vnd\.ms-excel|Content-Disposition|CONTENT_DISPOSITION|"
    r"\bwindow\.print\(|\bpdfkit\b|\bweasyprint\b|\breportlab\b|\bjsPDF\b|\bhtml2pdf\b|render_to_pdf|\bPdfWriter\b",
    re.I,
)
LOG_CALL = re.compile(
    r"\b\w*(?:log|logger|logging|LOG|Log)\w*\.(info|warn|warning|error|debug|log|notice|critical)\s*\("
)
SEND = re.compile(
    r"\b(send_mail|send_mass_mail|send_email|sendEmail|sendMail|send_sms|sendSms|sendSMS|send_whatsapp|sendWhatsApp|"
    r"sendWhatsapp|send_push|sendPush|send_notification|sendNotification|notify_user|EmailMessage|"
    r"EmailMultiAlternatives)\s*\(|"
    r"\b\w*(mail|smtp|sms|twilio|sendgrid|sgMail|mailgun|ses|sns|fcm|messaging|whatsapp|msg91|textlocal|kaleyra|"
    r"gupshup|exotel|interakt|transporter|resend|postmark|nodemailer|notifier)\w*\.(send\w*|publish)\s*\(|"
    r"\.messages\.create\s*\(|\b(Mail|Notification)::\w+|\bwp_mail\s*\(|->\s*notify\s*\(",
    re.I,
)
SESSION_LINK = re.compile(
    r"magic_?link|login_?link|session_?link|sign_?in_?link|resume_?link|continue_?link|generateSignInWithEmailLink|"
    r"getCurrentSessionURL|getSessionURL|sessionURL|session_url",
    re.I,
)
# A message the person asked for to prove who they are: never "before consent" in this sense
NOT_A_MESSAGE = re.compile(
    r"otp|one[-_ ]?time|verif|password|reset|forgot|login code|2fa|two[-_ ]?factor|security code", re.I
)
CONSENT_SAVE = re.compile(
    r"\b\w*consent\w*\s*\.\s*(?:objects\.)?(create|save|insert\w*|add|upsert|record|bulk_create)\s*\(|"
    r"\b(save|record|store|create|insert|upsert|log|add|give|grant)_?consent\w*\s*\(|"
    r"\bINSERT\s+INTO\s+\w*consent|\.\w*consent\w*\s*=\s*(True|true|1|now|new Date|datetime|timezone)|"
    r"\bconsented_at\s*=|\bconsent_given\s*=|new\s+\w*Consent\w*\s*\(|"
    r"\b\w*consent\w*\s*(::|->)\s*(create|save|insert|forceCreate|updateOrCreate)\s*\(",
    re.I,
)


def split_ident(tok: str) -> list[str]:
    """Lower-case words of an identifier (camelCase and snake_case), as scanners/repo.py splits them."""
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", tok)
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", s)
    return [p for p in s.lower().split("_") if p]


SQL_CALLS = {"execute", "query", "raw", "Query", "QueryRow", "QueryRowContext", "QueryContext", "queryForObject", "one"}
# Who did it, in a log line: the signed-in person, or a name such as requested_by, actor or operator
_REQUEST_VARS = {"request", "_get", "_post", "_request", "req", "params", "query"}
# The key a request is read by: $request['id'], $_GET['id'], $request->get_param('id'), Request.Query["id"]
_REQUEST_KEY = re.compile(
    r"\$?(?:request|_GET|_POST|_REQUEST|Request\.Query|Request\.Form)\s*(?:\[\s*['\"](\w+)['\"]\s*\]|"
    r"->\s*(?:get_param|input|query|route|get)\(\s*['\"](\w+)['\"])",
    re.I,
)
_ACTOR = re.compile(
    r"\b\w*_by\b|\b\w*By\b|\bactor\b|\boperator\b|\brequester\b|\binitiator\b|\buser(name|_?id)?\b", re.I
)
_CHECKS = re.compile(r"\bif\b|\?|&&|\bfilter\b|\breturn\b|\bunless\b|\bwhen\b")


_DECORATOR_VERB = {"Get", "Post", "Put", "Patch", "Delete", "All", "Head", "Options"}


def _java_annotations(src: bytes, node) -> dict:
    """{name: its text in brackets} of the annotations on a Java method or class."""
    out = {}
    for m in node.children if node is not None else ():
        for a in m.children if m.type == "modifiers" else ():
            if a.type in ("annotation", "marker_annotation"):
                args = a.child_by_field_name("arguments")
                out[_text(src, a.child_by_field_name("name"))] = _text(src, args) if args is not None else ""
    return out


def _java_route(src: bytes, node, method) -> tuple[str | None, str]:
    """(path, verb) of a Spring or JAX-RS route, with the prefix that its class sets."""
    name = _text(src, node.child_by_field_name("name"))
    args = node.child_by_field_name("arguments")
    text = _text(src, args) if args is not None else ""
    own = _java_annotations(src, method)
    if name == "Path" and any(v in own for v in ("GET", "POST", "PUT", "PATCH", "DELETE")):
        return None, ""
    cls = method.parent.parent if method is not None and method.parent is not None else None
    above = _java_annotations(src, cls)
    named = lambda t: next(iter(re.findall(r'(?:(?:value|path)\s*=\s*\{?\s*|[({]\s*)"([^"]*)"', t)), "")  # noqa: E731
    parts = [named(above.get("RequestMapping") or above.get("Path") or ""), named(text) or named(own.get("Path", ""))]
    verb = name.replace("Mapping", "").upper()
    if m := re.search(r"RequestMethod\.(\w+)", text):
        verb = m.group(1)
    elif verb in ("REQUEST", "PATH"):
        verb = "ANY"
    return "/" + "/".join(p.strip("/") for p in parts if p.strip("/")), verb


def _chained_path(src: bytes, node) -> str | None:
    """The address in router.route('/me').get(show).delete(remove)."""
    fn = node.child_by_field_name("function")
    while fn is not None and fn.type == "member_expression":
        call = fn.child_by_field_name("object")
        if call is None or call.type != "call_expression":
            return None
        fn = call.child_by_field_name("function")
        if fn is not None and re.fullmatch(r"(app|router|server|api|routes)\.route", _text(src, fn)):
            return _first_string(src, _args(call))
    return None


def _decorator_route(src: bytes, node, fn_facts: dict) -> dict | None:
    """@Get(':id') before a method (NestJS and similar), with the @Controller('tickets') prefix of its class."""
    call = next((c for c in node.named_children if c.type == "call_expression"), None)
    fn = call.child_by_field_name("function") if call is not None else None
    verb = _text(src, fn) if fn is not None else ""
    if verb not in _DECORATOR_VERB:
        return None
    method = node.next_named_sibling
    while method is not None and method.type == "decorator":
        method = method.next_named_sibling
    if method is None or method.type != "method_definition":
        return None
    own = _first_string(src, call.child_by_field_name("arguments")) or ""
    prefix, cls = "", method.parent
    while cls is not None and cls.type not in ("class_declaration", "class"):
        cls = cls.parent
    holders = [cls, cls.parent] if cls is not None else []
    for h in holders:
        for d in h.named_children if h is not None else []:
            c = (
                next((x for x in d.named_children if x.type == "call_expression"), None)
                if d.type == "decorator"
                else None
            )
            if c is not None and _text(src, c.child_by_field_name("function")) == "Controller":
                prefix = _first_string(src, c.child_by_field_name("arguments")) or ""
    path = "/" + "/".join(x.strip("/") for x in (prefix, own) if x.strip("/"))
    name = method.child_by_field_name("name")
    return {
        "text": f"{verb.upper()} {path} {_text(src, name) if name is not None else ''}",
        "method": verb.upper(),
        "path": path,
        "handler": fn_facts.get(method.id),
    }


def _ids(args: str, classify) -> set:
    """Names in a call's arguments that hold a record's number: order_id, pk, req.params.id; never a personal type."""
    out = set()
    for t in _TOKEN.findall(args):
        last = t.split(".")[-1].lstrip("$")
        numbered = re.search(r"(id|pk|uuid|Id|Pk|Uuid)$", last)
        if ID_NAME.match(last) and (numbered or not classify(last)):  # phone_no is a phone; payslip_id is a number
            out.add(last.lower())
    return out


# A check that somebody is signed in, in a handler, its decorators or its parameters. The person or a role counts as well
LOGIN_SIGN = re.compile(
    r"login_required|LoginRequired|jwt_required|token_required|auth_required|requires?_?auth|require_?(?:login|user|session)|"
    r"ensure_?(?:auth|login|logged)|is_?(?:authenticated|logged_?in|signed_?in)|(?:verify|validate|check|decode)_?(?:auth|token|jwt|session|login)|"
    r"\[Authorize|\bAuthorization\b|\bBearer\b|\breq(?:uest)?\.session|\bsession\s*[\[.(]|\$_SESSION|HTTP_AUTHORIZATION|"
    r"(?:Depends|Security)\(\s*[\w.]*(?:auth|user|token|login|admin|current|role|permission|scope)|api_?key|"
    r"passport\.authenticate|get(?:Server)?Session|\bauth\(\)|with_?Auth|permission_classes|is_user_logged_in|"
    r"check_(?:admin|ajax)_referer|\bjwt\.(?:verify|decode)|\(\s*\{[^)]*\b(?:user|session|auth)\b|\bcookies?\b|@login|@auth|@admin|@require",
    re.I,
)
_ANSWERS = re.compile(
    r"\b(?:res|response|reply|ctx|c)\s*\.\s*(?:status\([^)]*\)\s*\.\s*)?(?:json|send|render|jsonp|JSON|body)\b|\breturn\b|\bjsonify\(|"
    r"\bResponse\(|\becho\b|json_encode|wp_send_json|\bOk\(|\bjson\.NewEncoder|\bHttpResponse"
)
GUARD_NAME = re.compile(
    r"auth|login|logged|session|jwt|token|passport|protect|secur|guard|permi|role|admin|verif|requir|ensur|acl|rbac|signed|allow|only|check|"
    r"middleware|member|user|gate|policy|access",
    re.I,
)
_HARMLESS = re.compile(
    r"^(?:async|express|try|catch|wrap|validat|upload|multer|cache|limit|rate|pars|cors|json|compress|helmet|log|morgan|body)",
    re.I,
)
_USE = re.compile(r"\.\s*use\s*\(((?:[^()]|\([^()]*\)){0,300})\)")
_ROUTER_NAME = re.compile(r"(?:routes?|router|controller|handler)s?$", re.I)
_CENTRAL = re.compile(
    r"SecurityFilterChain|WebSecurityConfigurerAdapter|authorize(?:Http)?Requests|FallbackPolicy|APP_GUARD|useGlobalGuards|"
    r"DEFAULT_PERMISSION_CLASSES|LoginRequiredMiddleware|OncePerRequestFilter|HandlerInterceptor|RequireAuthorization|AuthorizeFilter|"
    r"\bbefore_request\b|\bdependencies\s*=\s*\[\s*(?:\w+\.)?(?:Depends|Security)\(|addHook\(\s*['\"](?:onRequest|preHandler|preValidation)|"
    r"[mM]iddleware\(\s*\[?\s*['\"](?:auth|sanctum|admin|role|can|jwt|verified)|@UseGuards|auth_basic|BasicAuthMiddleware|AuthenticationMiddleware"
)


def central_login(path: str, text: str) -> bool:
    """Something in this file may ask for a login before many routes: app.use(requireAuth), a security filter, a rule for
    the whole app. Which routes it covers cannot be read, so no route of the project is then called open."""
    if _CENTRAL.search(text):
        return True
    name = path.replace("\\", "/").rpartition("/")[2].lower()
    if name.startswith(("middleware.", "proxy.")) and re.search(r"auth|session|token|cookie", text, re.I):
        return True  # Next.js
    for m in _USE.finditer(text):
        code = re.sub(
            r"passport\.(?:initialize|session)|(?:express)?[sS]ession\s*\(|cookieParser|csrf\w*",
            " ",
            _STRING_TEXT.sub('""', m.group(1)),
        )
        if any(GUARD_NAME.search(w) and not _ROUTER_NAME.search(w) for w in re.findall(r"[A-Za-z_$][\w$]*", code)):
            return True
    return False


def route_guards(names) -> str:
    """What the functions between the address and the handler are: "login", "unknown" or ""."""
    if any(GUARD_NAME.search(n) and not _HARMLESS.match(n.split(".")[-1]) for n in names):
        return "login"
    return "unknown" if any(not _HARMLESS.match(n.split(".")[-1]) for n in names) else ""


def more_facts(head: str, body: str, code: str, classify) -> dict:
    """Lookups by a record's number and whether each is tied to the signed-in person; permission checks; exports and
    whether they are logged; messages and consent saves in the order they happen. Line numbers count from the start of
    the body. Names only, never values."""
    whole = head + "\n" + code
    bound = {g for m in _BOUND_USER.finditer(whole) for g in m.groups() if g} - {"self", "this"}
    mine = re.compile(PERSON_REF.pattern + (r"|\b(" + "|".join(map(re.escape, bound)) + r")\b" if bound else ""), re.I)
    lookups, passes = [], set()
    keys = {k.lower() for g in _REQUEST_KEY.findall(body) for k in g if k}
    for m in _CALL.finditer(code):
        callee, args = m.group(1), m.group(2)
        last = callee.split(".")[-1]
        ids = _ids(args, classify)
        sql = last in SQL_CALLS and (re.search(r"\bSELECT\b", args, re.I) or re.search(r"\bSELECT\b", body, re.I))
        if LOOKUP_NAME.match(last) or sql:
            names = {t.split(".")[-1].lstrip("$").lower() for t in _TOKEN.findall(args)}
            # a person's own detail (phone_no, pan) is not a record's number, unless the name ends in an id
            names = {n for n in names if not classify(n) or re.search(r"(id|pk|uuid)$", n)}
            if names & _REQUEST_VARS:
                ids |= keys  # $request['id'], $_GET['id']: the key names the number
            if ids or mine.search(args) or names - {"this", "self"}:
                words = [w for x in [callee, *_TOKEN.findall(args)[:1]] for w in split_ident(x.replace(".", "_"))]
                lookups.append(
                    {
                        "ids": sorted(ids),
                        "names": sorted(names - {"this", "self"})[:12],
                        "owned": bool(mine.search(args)),
                        "nouns": sorted(set(words))[:8],
                    }
                )
        elif ids:
            passes |= ids
    owner_cmp = any(mine.search(ln) and _COMPARE.search(ln) for ln in code.splitlines())
    words = {w for t in _TOKEN.findall(whole) for x in t.split(".") for w in split_ident(x)}
    nouns = sorted(w for w in words if RECORD_NOUN.match(w) or _PERSON_NOUN.match(w))[:8]
    lines = body.splitlines()
    sends, saves, calls, checks = [], [], [], []
    for i, ln in enumerate(lines):
        if (SEND.search(ln) or SESSION_LINK.search(ln)) and not NOT_A_MESSAGE.search(ln):
            sends.append(i)
        if CONSENT_SAVE.search(ln):
            saves.append(i)
        for dotted in re.findall(r"\b([A-Za-z_][\w.]*)\s*\(", _STRING_TEXT.sub('""', ln)):
            calls += [(n, i) for n in {dotted.split(".")[0], dotted.split(".")[-1]}]  # task.delay(), send()
        if CONSENT_WORD.search(ln) and _CHECKS.search(ln) and not CONSENT_SAVE.search(ln):
            checks.append(i)
    logged = bool(AUDIT_CALL.search(code)) or any(
        LOG_CALL.search(ln) and (mine.search(ln) or _ACTOR.search(_STRING_TEXT.sub('""', ln))) for ln in lines
    )
    return {
        "lookups": lookups[:8],
        "passes": sorted(passes)[:8],
        "owner_check": owner_cmp,
        "authz": bool(AUTHZ.search(head + "\n" + body)),
        "login": bool(LOGIN_SIGN.search(head + "\n" + body)),
        "answers": bool(_ANSWERS.search(code)),
        "request_input": bool(REQUEST_INPUT.search(head + "\n" + body)),
        "nouns": nouns,
        "exports": bool(EXPORT.search(body)),
        "logged": logged or bool(re.search(r"@\w*(audit|access_?log)\w*", head, re.I)),
        "sends": sends[:8],
        "consent_saves": saves[:8],
        "consent_checks": checks[:8],
        "consent_said": bool(CONSENT_WORD.search(body)),
        "calls": calls[:60],
        "not_a_message": bool(NOT_A_MESSAGE.search(head.split("(")[0])),
    }


def protection_of(callee: str, categories: list[str]) -> dict | None:
    """An encryption, tokenisation or masking call on personal data, or a password hash on a password."""
    words = _words(callee.replace(".", "_"))
    asks = callee.split(".")[-1].lower().startswith(("is_", "has_", "should_", "can_", "decrypt", "un"))
    if not categories or asks:
        return None
    if words & ENCRYPT_WORDS or (words & PASSWORD_HASH_WORDS and "CREDENTIAL" in categories):
        return {"callee": callee[:60], "categories": categories, "password_only": not (words & ENCRYPT_WORDS)}
    return None


FUNCTION_NODES = {
    *("function_definition", "anonymous_function", "lambda_expression", "local_function_statement"),  # PHP, C#
    "function_declaration",
    "generator_function_declaration",
    "function_expression",
    "arrow_function",
    "method_definition",
    "method_declaration",
    "constructor_declaration",
    "func_literal",
}


def _tree_functions(src: bytes, tree, lang: str, classify) -> dict:
    """{node id: facts} for every function in a JavaScript, TypeScript, Java or Go file."""
    text = src.decode("utf-8", "ignore")
    adult = ("18", *(m.group(1) for m in ADULT_CONST.finditer(text)))
    out = {}
    stack = [tree.root_node]
    while stack:
        nd = stack.pop()
        stack.extend(nd.children)
        if nd.type not in FUNCTION_NODES:
            continue
        name_node = nd.child_by_field_name("name")
        if name_node is None and nd.parent is not None and nd.parent.type == "variable_declarator":
            name_node = nd.parent.child_by_field_name("name")
        if name_node is None and nd.parent is not None and nd.parent.type == "pair":
            name_node = nd.parent.child_by_field_name("key")
        body = nd.child_by_field_name("body")
        if body is None:  # C#: int Total() => a + b;
            body = next((c for c in nd.children if c.type == "arrow_expression_clause"), None)
        body_text = _text(src, body) if body is not None else ""
        head = src[nd.start_byte : body.start_byte if body is not None else nd.end_byte].decode("utf-8", "ignore")
        if body is not None and body.type == "arrow_expression_clause":
            body_text = "return " + body_text.split("=>", 1)[-1]
        elif body is not None and body.type not in ("statement_block", "block", "compound_statement"):
            body_text = "return " + body_text  # an arrow function with an expression body returns it
        inner = body_text.strip()
        if inner.startswith("{") and inner.endswith("}"):
            inner = inner[1:-1]
        owner = nd.parent
        while owner is not None and owner.type not in ("class_declaration", "class"):
            owner = owner.parent
        if owner is not None and lang in ("php", "c_sharp", "java"):
            body_of = owner.child_by_field_name("body")
            stop = body_of.start_byte if body_of is not None else owner.start_byte
            head = src[owner.start_byte : stop].decode("utf-8", "ignore") + "\n" + head  # class-level attributes
        out[nd.id] = function_facts(
            _text(src, name_node) if name_node is not None else "<anonymous>",
            nd.start_point[0] + 1,
            head,
            _strip_comments(inner, lang),
            classify,
            adult,
        )
        cls = _class_of(src, nd)
        if cls:
            out[nd.id]["cls"] = cls
    return out


def _class_of(src: bytes, node) -> str | None:
    """The name of the class a method belongs to (PHP, C#, Java, TypeScript), for routes declared in another file."""
    p = node.parent
    while p is not None and p.type not in ("class_declaration", "class"):
        p = p.parent
    name = p.child_by_field_name("name") if p is not None else None
    return _text(src, name) if name is not None else None


def _attributes(node) -> list:
    """The attribute nodes written on a PHP or C# method or class."""
    out = []
    for al in node.children:
        if al.type != "attribute_list":
            continue
        for a in al.children:
            if a.type == "attribute":
                out.append(a)
            elif a.type == "attribute_group":
                out += [x for x in a.children if x.type == "attribute"]
    return out


def _attr_name_args(src: bytes, a) -> tuple[str, object]:
    name = a.child_by_field_name("name") or next(
        (c for c in a.named_children if c.type in ("name", "identifier", "qualified_name")), None
    )
    args = a.child_by_field_name("parameters") or next(
        (c for c in a.named_children if c.type in ("arguments", "attribute_argument_list")), None
    )
    return (_text(src, name).split("\\")[-1] if name is not None else ""), args


def _attribute_routes(src: bytes, method, fn_facts: dict, lang: str) -> list[dict]:
    """Routes written as attributes: Symfony #[Route('/{id}')] and ASP.NET Core [HttpGet("{id}")], under the class's
    own route prefix ([Route("api/[controller]")])."""
    own = []
    for a in _attributes(method):
        name, args = _attr_name_args(src, a)
        if ROUTE_ATTR.match(name) or (lang == "php" and name == "Route"):
            verb = name[4:].upper() if name.startswith("Http") else ""
            text = _text(src, args) if args is not None else ""
            if not verb:
                m = re.search(r"methods\s*:\s*\[\s*['\"](\w+)", text)
                verb = m.group(1).upper() if m else "ANY"
            own.append((verb, _first_string(src, args) or "", name))
    if lang == "c_sharp" and any(n.startswith("Http") for _, _, n in own):
        own = [x for x in own if x[2].startswith("Http")] or own
    if not own:
        return []
    cls = method.parent
    while cls is not None and cls.type != "class_declaration":
        cls = cls.parent
    prefix, cname = "", ""
    if cls is not None:
        cname = _text(src, cls.child_by_field_name("name")) if cls.child_by_field_name("name") is not None else ""
        for a in _attributes(cls):
            name, args = _attr_name_args(src, a)
            if name == "Route":
                prefix = _first_string(src, args) or ""
    mname = method.child_by_field_name("name")
    out = []
    for verb, template, _ in own:
        absolute = template.startswith(("/", "~/")) and lang == "c_sharp"
        parts = [template.lstrip("~")] if absolute else [prefix, template]
        path = "/" + "/".join(x.strip("/") for x in parts if x.strip("/"))
        path = path.replace("[controller]", cname.removesuffix("Controller")).replace(
            "[action]", _text(src, mname) if mname else ""
        )
        out.append(
            {
                "line": method.start_point[0] + 1,
                "text": f"{verb} {path} {_text(src, mname) if mname else ''}",
                "method": verb,
                "path": path,
                "handler": fn_facts.get(method.id),
            }
        )
    return out


_PHP_ARRAY_HANDLER = re.compile(r"\[\s*\\?([\w\\]+)::class\s*,\s*['\"](\w+)['\"]\s*\]|['\"](\w+)@(\w+)['\"]")
_WP_CALLBACK = re.compile(r"['\"]callback['\"]\s*=>\s*(?:['\"](\w+)['\"]|\[\s*\$this\s*,\s*['\"](\w+)['\"]\s*\])")
_WP_PERMISSION = re.compile(r"['\"]permission_callback['\"]\s*=>\s*['\"]?([\w:\\]+)")


def _call_route(src: bytes, node, callee: str, args, lang: str, handler_of, by_name: dict) -> dict | None:
    """Routes declared by a call: Laravel Route::get, WordPress register_rest_route and wp_ajax_ actions, ASP.NET Core
    app.MapGet. A handler in another file is named (ref) and found by the repository scan."""
    text = _text(src, args) if args is not None else ""
    if lang == "php" and (ROUTE_PHP.match(callee) or callee in ("Route.resource", "Route.apiResource")):
        path = _first_string(src, args) or ""
        if callee.startswith("Route.resource") or callee == "Route.apiResource":
            single = path.strip("/").split("/")[-1].removesuffix("s")
            path, verb = f"/{path.strip('/')}/{{{single}}}", "GET"
            m = re.search(r"\\?([\w\\]+)::class", text)
            return {
                "text": f"GET {path}",
                "method": verb,
                "path": path,
                "handler": None,
                "ref": {"cls": m.group(1).split("\\")[-1], "method": "show"} if m else None,
            }
        h = handler_of(args)
        m = _PHP_ARRAY_HANDLER.search(text)
        ref = None
        chain, up = "", node  # ->middleware('can:view,order') or ->can('view', 'order') decides who may open it
        while up.parent is not None and up.parent.type == "member_call_expression":
            up = up.parent
            chain += " " + _text(src, up.child_by_field_name("name") or up)
            chain += _text(src, up.child_by_field_name("arguments") or up)
        authz = bool(re.search(r"\bcan\s*\(|['\"](can|role|permission|ability|abilities):", chain))
        if not h and m:
            ref = {"cls": (m.group(1) or m.group(3) or "").split("\\")[-1], "method": m.group(2) or m.group(4)}
        return {
            "text": f"{callee.split('.')[-1].upper()} {path}",
            "method": callee.split(".")[-1].upper(),
            "path": path if path.startswith("/") else "/" + path,
            "handler": h,
            "ref": ref,
            "authz": authz,
        }
    if lang == "php" and callee == "register_rest_route":
        strings = [c for c in (args.named_children if args is not None else []) if c.type == "argument"]
        ns = _text(src, strings[0]).strip("'\"") if strings else ""
        route = _text(src, strings[1]).strip("'\"") if len(strings) > 1 else ""
        path = "/wp-json/" + "/".join(x.strip("/") for x in (ns, route) if x.strip("/"))
        cb = _WP_CALLBACK.search(text)
        name = (cb.group(1) or cb.group(2)) if cb else None
        perm = _WP_PERMISSION.search(text)
        authz = bool(perm) and perm.group(1) not in ("__return_true",)
        return {
            "text": f"ANY {path}",
            "method": "ANY",
            "path": path,
            "handler": by_name.get(name or ""),
            "ref": {"method": name} if name and name not in by_name else None,
            "authz": authz,
        }
    if lang == "php" and callee == "add_action":
        first = _first_string(src, args) or ""
        if first.startswith(("wp_ajax_", "wp_ajax_nopriv_")):
            action = first.split("wp_ajax_", 1)[-1].removeprefix("nopriv_")
            cb = re.findall(r"['\"](\w+)['\"]", text)
            name = cb[1] if len(cb) > 1 else None
            path = f"/wp-admin/admin-ajax.php?action={action}"
            return {
                "text": f"POST {path}",
                "method": "POST",
                "path": path,
                "handler": by_name.get(name or ""),
                "ref": {"method": name} if name and name not in by_name else None,
            }
    if lang == "c_sharp" and ROUTE_CS.search(callee):
        path = _first_string(src, args) or ""
        verb = callee.split(".")[-1].removeprefix("Map").upper()
        return {"text": f"{verb} {path}", "method": verb, "path": path, "handler": handler_of(args)}
    return None


def _dynamic_call(src: bytes, node, callee: str, lang: str) -> bool:
    """A call whose target is a name built while the program runs: call_user_func, $this->$method(), $fn(),
    reflection's Invoke and CreateInstance."""
    if lang == "php":
        if DYNAMIC_PHP.match(callee):
            return True
        part = (
            node.child_by_field_name("name")
            if node.type != "function_call_expression"
            else node.child_by_field_name("function")
        )
        return part is not None and part.type == "variable_name"
    return bool(DYNAMIC_CS.search(callee)) and (
        "GetMethod" in _text(src, node) or "Activator" in callee or callee.endswith("Invoke")
    )
