"""Website scan V1 evaluation (spec WS-06 to WS-09). Pure functions: observations in, rule outcomes out.

No browser, network or AI here, so every decision can be tested offline with fixtures.
Each rule produces one or more *instances* that follow the evidence contract (WS-08). One summary per rule
is derived with the precedence Failed > Error > Not Tested > Needs Review > Passed over required, applicable
instances. An empty result is never Passed.
"""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlsplit

from .. import rulepack
from ..points import digest
from . import notice_language as said

OUTCOMES = ["Passed", "Failed", "Needs Review", "Not Applicable", "Not Tested", "Error", "Informational"]
PRECEDENCE = ["Failed", "Error", "Not Tested", "Needs Review", "Passed"]
REQUIRED_FIELDS = (
    "rule_id",
    "rule_version",
    "page",
    "component",
    "journey",
    "applicability",
    "expected",
    "observed",
    "evidence",
    "outcome",
    "reason",
    "confidence",
    "severity",
)
QUIET = "nothing to ask"  # a check that only asks a person, and saw nothing to ask about
PROPOSED = ("WEB-INV-002", "WEB-CHD-001", "WEB-GRV-002", "WEB-NOT-015", "WEB-SEC-003")
WEB_RULES = [
    "WEB-SEC-001",
    "WEB-SEC-002",
    "WEB-NOT-001",
    "WEB-NOT-002",
    "WEB-NOT-003",
    "WEB-NOT-004",
    "WEB-NOT-005",
    "WEB-NOT-006",
    "WEB-NOT-007",
    "WEB-NOT-008",
    "WEB-NOT-009",
    "WEB-NOT-010",
    "WEB-NOT-011",
    "WEB-NOT-012",
    "WEB-CON-001",
    "WEB-CON-002",
    "WEB-CON-003",
    "WEB-CON-004",
    "WEB-CON-005",
    "WEB-CON-006",
    "WEB-DPO-001",
    "WEB-GRV-001",
    "WEB-DPR-004",
    "WEB-INV-001",
    "WEB-CON-007",
    "WEB-CON-008",
    "WEB-NOT-013",
    "WEB-NOT-014",
    "WEB-CON-009",
    "WEB-CON-010",
]
EXCERPT = 160


def _cfg():
    return rulepack.load()["website_v1"]


def _rule_sev(rid):
    return rulepack.load()["rules"][rid]["severity"]


def excerpt(text: str, n: int = EXCERPT) -> str:
    """Return match metadata only. Even a masked sentence can contain a name or a token."""
    if not text:
        return ""
    return f"Text match ({len(text)} characters)"


def validate(inst: dict) -> dict:
    """Write-time validation of the evidence contract. A Passed result without evidence is refused."""
    missing = [f for f in REQUIRED_FIELDS if f not in inst]
    if missing:
        raise ValueError(f"{inst.get('rule_id')}: missing {missing}")
    if inst["outcome"] not in OUTCOMES:
        raise ValueError(f"{inst['rule_id']}: unknown outcome {inst['outcome']}")
    if inst["outcome"] in ("Passed", "Failed") and (not any(inst["evidence"]) or inst["confidence"] != "High"):
        raise ValueError(f"{inst['rule_id']}: A decisive outcome needs high-confidence evidence")
    if inst["outcome"] == "Not Applicable" and not inst["reason"]:
        raise ValueError(f"{inst['rule_id']}: Not Applicable needs a reason")
    return inst


class _Eval:
    def __init__(self, obs: dict):
        self.obs, self.c = obs, _cfg()
        self.version = rulepack.load()["version"]
        self.owner = urlsplit(obs.get("start", {}).get("url", "")).hostname or ""
        self.out: dict[str, list] = {r: [] for r in WEB_RULES}
        for rid in PROPOSED:  # proposed checks: on once the reviewer adds them to rules.yaml (feat/more-checks)
            if rid in rulepack.load()["rules"]:
                self.out[rid] = []

    def add(
        self,
        rid,
        outcome,
        reason,
        expected,
        observed,
        *,
        page="",
        component="site",
        journey="none",
        evidence=(),
        confidence="High",
        severity=None,
        limitation="",
        applicability="applies",
    ):
        page = page or self.obs.get("start", {}).get("url", "")
        if outcome in ("Passed", "Failed") and (confidence != "High" or not any(evidence)):
            outcome = "Needs Review"  # WS-09: only high-confidence decisions fail automatically
        inst = {
            "rule_id": rid,
            "rule_version": self.version,
            "page": page,
            "component": component,
            "journey": journey,
            "applicability": applicability,
            "expected": expected,
            "observed": observed,
            "evidence": [e for e in evidence if e],
            "outcome": outcome,
            "reason": reason,
            "confidence": confidence,
            "severity": severity or _rule_sev(rid),
            "limitation": limitation,
        }
        inst["instance_id"] = digest([self.version, rid, page, component, journey, reason, len(self.out[rid])])
        self.out[rid].append(validate(inst))

    # ---------- text helpers ----------
    @staticmethod
    def _has(phr, text):
        return re.search(r"(?<![\w])" + re.escape(phr) + r"(?![\w])", text) is not None

    def find(self, phrases, text, regex=False):
        """First sentence containing a phrase (word boundaries), else None. What the sentence says about it is not judged."""
        return next((s for s in said.sentences(text) if said.match(s, phrases, regex)), None)

    def find_all(self, phrases, text, regex=False):
        """Every sentence that gives what the phrase names, in order. A refusal or "coming soon" is left out."""
        return [s for s, given in said.statements(text, phrases, regex) if given]

    def with_route(self, sentences, text, url=""):
        """(sentence, route): the first statement with a usable route near it, else the first statement and None.
        A heading that names the right or the role comes before the sentence that says how to use it."""
        for s in sentences:
            route = self.route_near(s, text, url)
            if route:
                return s, route
        return (sentences[0], None) if sentences else (None, None)

    def right_sentences(self, right, text):
        """Sentences that give the person this right, by the listed phrases or by an entitlement, an action and their
        own data in one sentence. A sentence that denies the right is never counted."""
        c = self.c
        about = lambda s: (
            re.search(c["rights_object"], s.lower()) or re.search(r"\bright (?:to|of)\b|[^\x00-\x7f]", s, re.I)
        )  # noqa: E731
        out = [s for s in self.find_all(c["rights"][right], text) if about(s)]  # not "a copy of your invoice"
        out += self.find_all(c["rights_heading"].get(right, []), text)
        for s in said.sentences(text):
            low = s.lower()
            action = re.search(c["rights_action"][right], low)
            if action and re.search(c["rights_entitlement"], low) and re.search(c["rights_object"], low):
                if not said.refused(s, action.start(), action.end()):
                    out.append(s)
        words = [*c["rights"][right], *c["rights_heading"].get(right, [])]
        theirs = lambda s: (
            (m := said.match(s, words) or re.search(c["rights_action"][right], s.lower()))
            and (said.by_someone_else(s, m.start()))
        )
        return [
            s
            for s in dict.fromkeys(out)
            if not theirs(s) and not said.for_others(s) and not re.search(c["rights_denied"], s.lower())
        ]

    def request_contact(self, text, url=""):
        """A contact the notice gives for any request about personal data: an address, page or number in a sentence that is
        about personal data and invites the person to write."""
        for s in said.sentences(text):
            about = re.search(self.c["request_contact"], s, re.I)
            if (
                about
                and re.search(self.c["request_intent"], s, re.I)
                and not said.refused(s, about.start(), about.end())
            ):
                if route := said.way_to_act(s, self.owner, said.links_of(url, self.pages())):
                    return route
        return None

    def route_near(self, sentence, text, url=""):
        """A real way to act in the sentence or the one after it."""
        return (
            said.way_to_act(said.around(sentence, text), self.owner, said.links_of(url, self.pages()))
            if sentence
            else None
        )

    # ---------- inputs ----------
    def notices(self, empty=False):
        """The notices of this organisation that were read. Another company's policy, linked from a form, is not one, and
        neither is a page that says "Coming soon" (empty: that one too)."""
        return [
            n
            for n in self.obs.get("notice_docs", [])
            if n.get("inspected")
            and (n.get("text") or "").strip()
            and (empty or not said.is_empty_page(n["text"]))
            and (not self.owner or said.is_own(urlsplit(n.get("url", "")).hostname or "", self.owner))
        ]

    def full_notice(self):
        """A linked notice page that was fully read in a language we can analyse: absence there is meaningful."""
        for n in self.notices():
            lang = (n.get("lang") or "").split("-")[0]
            text = n.get("text") or ""
            ascii_ratio = sum(ch.isascii() for ch in text[:2000]) / max(1, len(text[:2000]))
            if n["kind"] == "linked" and (lang in ("", "en") and ascii_ratio > 0.9):
                return n
        return None

    def notice_text_rule(
        self,
        rid,
        phrases,
        generic,
        *,
        need_route=True,
        regex=False,
        fail=True,
        expected="",
        label="",
        max_days=0,
        easy=False,
        within="",
    ):
        """Shared logic for notice statements: explicit statement + route passes; generic wording needs review;
        a phrase search cannot prove absence. A refusal anywhere in the notice outweighs a promise elsewhere.

        max_days: the longest reply time the notice may state. easy: acting must not need a visit or a notary."""
        docs = self.notices()
        hard = (lambda s: said.hard_to_do(s)) if easy else (lambda s: False)
        if not docs:
            cand = [n for n in self.obs.get("notice_docs", []) if not n.get("inspected")]
            if cand:
                self.add(
                    rid,
                    "Not Tested",
                    "notice_uninspected",
                    expected,
                    f"Notice candidate could not be read: {cand[0].get('reason', '')}",
                    page=cand[0]["url"],
                    component="notice",
                    limitation="Notice not inspectable",
                    confidence="Low",
                )
            else:
                self.add(
                    rid,
                    "Not Tested",
                    "no_notice",
                    expected,
                    "No privacy notice was found to inspect",
                    page=self.obs.get("start", {}).get("url", ""),
                    component="notice",
                    confidence="Low",
                    limitation="Depends on WEB-NOT-001",
                )
            return
        for n in docs:
            against = [s for s, given in said.statements(n["text"], phrases, regex) if not given or hard(s)]
            if against:
                refused = not hard(against[0])
                self.add(
                    rid,
                    "Needs Review",
                    "denied_or_unavailable" if refused else "harder_than_consent",
                    expected,
                    f"{label}: the notice refuses it, limits it or says it comes later"
                    if refused
                    else f"{label}: it takes a visit or paper, while consent takes a click (Rule 3(c)(i))",
                    page=n["url"],
                    component=f"notice:{n['kind']}",
                    confidence="Medium",
                    evidence=[excerpt(against[0])],
                )
                return
        for n in docs:
            found = [x for x in self.find_all(phrases, n["text"], regex) if not said.for_others(x)]
            if within:
                found = [
                    x for x in found if re.search(within, x, re.I) and not re.search(self.c["not_about_data"], x, re.I)
                ]
            s, route = self.with_route(found, n["text"], n["url"])
            if s:
                if max_days:
                    days = said.reply_days(n["text"], phrases)
                    if not days or max(days) > max_days or min(days) <= 0:
                        self.add(
                            rid,
                            "Needs Review",
                            "reply_time_too_long" if days else "no_reply_time",
                            expected,
                            f"The notice gives a reply time of {max(days):g} days; the longest allowed is {max_days}"
                            if days
                            else f"The notice does not say how fast a grievance is answered (at most {max_days} days, Rule 14(3))",
                            page=n["url"],
                            component=f"notice:{n['kind']}",
                            evidence=[excerpt(s)],
                            confidence="Medium",
                        )
                        return
                route = route if need_route else "n/a"
                if route:
                    self.add(
                        rid,
                        "Passed",
                        "statement_and_route" if need_route else "statement_found",
                        expected,
                        f"{label} found" + (" with a route" if need_route else ""),
                        page=n["url"],
                        component=f"notice:{n['kind']}",
                        evidence=[excerpt(s)] + ([f"route: {excerpt(route, 60)}"] if need_route else []),
                    )
                else:
                    self.add(
                        rid,
                        "Needs Review",
                        "statement_without_route",
                        expected,
                        f"{label} found but no e-mail, link, form or other route near it",
                        page=n["url"],
                        component=f"notice:{n['kind']}",
                        evidence=[excerpt(s)],
                        confidence="Medium",
                    )
                return
        for n in docs:
            g = self.find(generic, n["text"]) if generic else None
            if g:
                self.add(
                    rid,
                    "Needs Review",
                    "generic_wording_only",
                    expected,
                    f"Only generic wording found; it does not establish the {label.lower()}",
                    page=n["url"],
                    component=f"notice:{n['kind']}",
                    evidence=[excerpt(g)],
                    confidence="Low",
                )
                return
        full = self.full_notice()
        if full and fail:
            self.add(
                rid,
                "Needs Review",
                "no_phrase_match",
                expected,
                f"No matching wording for {label.lower()} in the inspected notice ({len(full['text'])} characters)",
                page=full["url"],
                component="notice:linked",
                evidence=[f"searched {len(phrases)} phrases"],
                confidence="Low",
            )
        else:
            self.add(
                rid,
                "Needs Review",
                "limited_notice_evidence",
                expected,
                f"No {label.lower()} found, but only a partial or non-English notice was available",
                page=docs[0]["url"],
                component=f"notice:{docs[0]['kind']}",
                confidence="Low",
                limitation="Partial notice evidence",
            )

    # ---------- rules ----------
    def run(self):
        st = self.obs.get("start", {})
        if not st.get("ok") or not self.pages():
            for rid in self.out:
                self.add(
                    rid,
                    "Error",
                    f"start_{st.get('error_kind') or 'failed'}",
                    "Start page opened",
                    f"The start page could not be inspected: {st.get('error') or 'unknown error'}",
                    page=st.get("url", ""),
                    confidence="High",
                    limitation="No usable website evidence",
                )
            return self.out
        self.sec001()
        self.sec002()
        self.not001()
        self.not002()
        self.notices_rules()
        self.not006()
        self.not012()
        self.con001()
        self.con002()
        self.con003()
        self.con_journey("WEB-CON-004", "reject")
        self.con_revisit()
        self.con_withdraw()
        self.con005()
        self.con006()
        self.con007()
        self.con008()
        self.not013()
        self.not014()
        self.inv001()
        self.stage_c()
        self.terms(
            "WEB-CON-009",
            said.consent_by_use,
            "Consent needs a clear action of its own (s.6(1))",
            "The site takes a visit or use as consent to the use of personal data",
            reads=("en", "hi"),
        )
        self.terms(
            "WEB-CON-010",
            said.right_given_up,
            "No term takes away a right under the Act (s.6(2))",
            "A term seems to make people give up a right under the Act; such a term has no effect",
        )
        return self.out

    def terms(self, rid, look, exp, found, reads=("en",)):
        """A sentence on any page that was read. Always for a person to judge: the words can stand in a quotation.
        reads: the languages this look understands. A sentence in another one is never a pass."""
        read = [(p["url"], p.get("text") or "") for p in self.pages()]
        read += [(n["url"], n["text"]) for n in self.notices()]
        banner = self.obs.get("banner") or {}
        read += [((self.obs.get("start") or {}).get("url") or "", banner.get("text") or "")]
        hits = {url: s for url, text in reversed(read) if (s := look(text))}
        for url, s in list(hits.items())[:5]:
            self.add(
                rid,
                "Needs Review",
                "sentence_found",
                exp,
                found,
                page=url,
                component="page text",
                confidence="Medium",
                evidence=[excerpt(s)],
            )
        if hits:
            return
        strange = [(url, lang) for url, text in read if (lang := said.unread_language(text, reads))]
        if strange:
            langs = ", ".join(sorted({lang for _, lang in strange}))
            self.add(
                rid,
                "Not Tested",
                "language_not_read",
                exp,
                f"No such sentence was found, but some text is in {langs}, which this check cannot read",
                page=strange[0][0],
                component="page text",
                confidence="Low",
                limitation="Ask somebody who reads the language to look for such a sentence",
            )
            return
        scope = self.obs.get("scope") or {}
        n, whole = len(self.pages()), not (scope.get("omitted") or scope.get("failed") or scope.get("beyond_depth"))
        if whole and any(text for _, text in read):
            text = f"No such sentence on the {n} page(s) of this site"
            self.add(rid, "Passed", "all_pages_read", exp, text, component="page text", evidence=[f"{n} page(s) read"])
        else:
            self.add(
                rid,
                "Not Tested",
                "part_of_site_read",
                exp,
                f"No such sentence on the {n} page(s) that were read; other pages were not",
                component="page text",
                confidence="Low",
            )

    def pages(self):
        return [p for p in self.obs.get("pages", []) if p.get("ok")]

    def _cookies_seen(self) -> bool:
        journeys = self.obs.get("journeys") or {}
        return any(j.get("cookies") for j in journeys.values() if isinstance(j, dict))

    def sec001(self):
        st, rid = self.obs["start"], "WEB-SEC-001"
        exp = "Landing page and personal-data form destinations use valid HTTPS"
        if not isinstance(st.get("https"), bool):
            self.add(rid, "Not Tested", "missing_transport", exp, "Transport was not recorded", confidence="Low")
        elif st.get("https"):
            self.add(
                rid,
                "Passed",
                "https_valid",
                exp,
                "Landing page loaded over HTTPS with a certificate the browser accepted",
                page=st["url"],
                component="transport",
                evidence=[f"final URL {st['url']}"],
            )
        elif not any(f.get("fields") for p in self.pages() for f in p.get("forms") or ()) and not self._cookies_seen():
            self.add(  # Rule 6 protects personal data, and none was seen to travel here
                rid,
                "Needs Review",
                "landing_http_no_data",
                exp,
                "Landing page served over plain HTTP. No form for personal data and no cookie was seen on the pages read",
                page=st["url"],
                component="transport",
                evidence=[f"final URL {st['url']}"],
            )
        else:
            self.add(
                rid,
                "Failed",
                "landing_http",
                exp,
                "Landing page served over plain HTTP",
                page=st["url"],
                component="transport",
                evidence=[f"final URL {st['url']}"],
                severity="MAJOR",
            )
        for p in self.pages():
            for f in p.get("forms", []):
                if f.get("fields") and f.get("action_scheme") not in ("http", "https"):
                    self.add(
                        rid,
                        "Needs Review",
                        "unknown_destination",
                        exp,
                        "Form destination could not be verified",
                        page=p["url"],
                        component=f"form:{f['id']}",
                        confidence="Low",
                    )
                if f.get("fields") and f.get("action_scheme") == "https":
                    self.add(
                        rid,
                        "Passed",
                        "form_action_https",
                        exp,
                        "The form is configured to submit over HTTPS",
                        page=p["url"],
                        component=f"form:{f['id']}",
                        evidence=["Configured action scheme HTTPS"],
                    )
                if f.get("fields") and f.get("action_scheme") == "http":
                    self.add(
                        rid,
                        "Failed",
                        "form_action_http",
                        exp,
                        f"A form collecting {', '.join(sorted({x['category'] for x in f['fields']}))} is configured to submit over "
                        f"plain HTTP to {f.get('action_host')} (configured, not submitted)",
                        page=p["url"],
                        component=f"form:{f['id']}",
                        evidence=[f"action scheme http, host {f.get('action_host')}"],
                        severity="CRITICAL",
                    )

    def sec002(self):
        rid, base = "WEB-SEC-002", self.c["security_headers"]
        for p in self.pages():
            if not isinstance(p.get("headers"), dict):
                return self.add(
                    rid,
                    "Not Tested",
                    "headers_unavailable",
                    "Inspect response headers",
                    "Headers were not captured",
                    page=p["url"],
                    confidence="Low",
                )
            h = p["headers"]
            missing = []
            for name, equivalents in base.items():
                ok = name in h or any(
                    e.split(":")[0] in h and e.split(":")[1] in (h.get(e.split(":")[0]) or "") for e in equivalents
                )
                if not ok:
                    missing.append(name)
            exp = "Configured baseline headers present: " + ", ".join(base)
            if missing:
                self.add(
                    rid,
                    "Failed",
                    "headers_missing",
                    exp,
                    "Missing: " + ", ".join(missing),
                    page=p["url"],
                    component="response",
                    evidence=[
                        "present: " + ", ".join(sorted(k for k in h if k in base or k == "content-security-policy"))
                        or "none"
                    ],
                )
            else:
                self.add(
                    rid,
                    "Passed",
                    "headers_present",
                    exp,
                    "All baseline headers present (presence only, not effectiveness)",
                    page=p["url"],
                    component="response",
                    evidence=["present: " + ", ".join(sorted(base))],
                )
            break  # V1 evaluates the landing response; other responses are recorded in inventory only

    def not001(self):
        rid, exp = "WEB-NOT-001", "A reachable notice or a visible inline disclosure"
        good = lambda n: (said.reads_as_notice if n["kind"] == "linked" else said.says_what_and_why)(n["text"])  # noqa: E731
        docs = [n for n in self.notices() if good(n)]
        all_docs = self.obs.get("notice_docs", [])
        if docs:
            for n in docs[:3]:
                self.add(
                    rid,
                    "Passed",
                    f"notice_{n['kind']}",
                    exp,
                    f"{'Linked notice page' if n['kind'] == 'linked' else 'Inline disclosure'} found (discovery only)",
                    page=n["url"],
                    component=f"notice:{n['kind']}",
                    evidence=[excerpt(n["text"], 100)],
                )
            return
        if all_docs:
            n = all_docs[0]
            empty = said.is_empty_page(n.get("text") or "")
            self.add(
                rid,
                "Needs Review",
                "notice_uninspected",
                exp,
                "The page that is linked as the privacy notice holds no notice (not found, or not written yet)."
                if empty
                else "A notice candidate was found, but a substantive disclosure from this site could not be verified.",
                page=n["url"],
                component=f"notice:{n['kind']}",
                evidence=[n["url"]],
                confidence="Medium",
                limitation="Unreadable notice is not treated as absent",
            )
            return
        if elsewhere := self.obs.get("notice_elsewhere"):
            self.add(
                rid,
                "Needs Review",
                "notice_elsewhere",
                exp,
                f"The link to the privacy notice leads to another website ({elsewhere[0]}), which was not opened",
                page=self.obs["start"]["url"],
                component="site",
                evidence=[elsewhere[0]],
                confidence="Medium",
                limitation="Only the website you gave is read. A person must check that this notice covers it",
            )
            return
        collection = [p for p in self.pages() if any(f.get("fields") for f in p.get("forms", []))]
        sc = self.obs.get("scope", {})
        limited = (
            sc.get("omitted")
            or sc.get("failed")
            or self.obs.get("blocked")
            or any(v.get("reason") == "excluded by source settings" for v in self.obs.get("excluded", []))
        )
        if collection and not limited:
            self.add(
                rid,
                "Failed",
                "no_notice_route",
                exp,
                f"No notice link or inline disclosure on {len(self.pages())} inspected page(s), "
                f"including a page that collects personal data",
                page=collection[0]["url"],
                component="site",
                evidence=[
                    f"inspected {len(self.pages())} of {sc.get('discovered', len(self.pages()))} discovered pages"
                ],
            )
        else:
            self.add(
                rid,
                "Needs Review",
                "limited_discovery",
                exp,
                "No notice found in the pages inspected; discovery was limited",
                page=self.obs["start"]["url"],
                component="site",
                confidence="Low",
                limitation=f"{len(sc.get('omitted', []))} page(s) omitted, {sc.get('failed', 0)} failed",
            )

    def not002(self):
        """Category + purpose in one sentence; plus per-form reconciliation (WS-07)."""
        rid, c = "WEB-NOT-002", self.c
        exp = "Each data category stated with its purpose in the notice"
        docs = self.notices()
        cat_terms = [t for ts in c["category_terms"].values() for t in ts]
        if docs:
            found = None
            for n in docs:
                for s in said.sentences(n["text"]):
                    low = said.without_lookalikes(s).lower()
                    if (
                        said.says_what_and_why(s)
                        and any(self._has(t, low) for t in cat_terms)
                        and any(self._has(p, low) for p in c["purpose_connectors"])
                    ):
                        found = (n, s)
                        break
                if found:
                    break
            if found:
                self.add(
                    rid,
                    "Passed",
                    "category_with_purpose",
                    exp,
                    "A data category is stated together with its purpose",
                    page=found[0]["url"],
                    component=f"notice:{found[0]['kind']}",
                    evidence=[excerpt(found[1])],
                )
            else:
                g = next(
                    (
                        (n, self.find(c["generic_purpose_words"], n["text"]))
                        for n in docs
                        if self.find(c["generic_purpose_words"], n["text"])
                    ),
                    None,
                )
                full = self.full_notice()
                if g:
                    self.add(
                        rid,
                        "Needs Review",
                        "generic_purpose_only",
                        exp,
                        "The word 'purpose' appears, but no data category is linked to a purpose",
                        page=g[0]["url"],
                        component=f"notice:{g[0]['kind']}",
                        evidence=[excerpt(g[1])],
                        confidence="Low",
                    )
                elif full:
                    self.add(
                        rid,
                        "Needs Review",
                        "no_phrase_match",
                        exp,
                        "No category and purpose match in the inspected text",
                        page=full["url"],
                        component="notice:linked",
                        evidence=["searched category and purpose terms"],
                        confidence="Low",
                    )
                else:
                    self.add(
                        rid,
                        "Needs Review",
                        "limited_notice_evidence",
                        exp,
                        "Only partial notice evidence",
                        page=docs[0]["url"],
                        component=f"notice:{docs[0]['kind']}",
                        confidence="Low",
                    )
        else:
            self.add(
                rid,
                "Not Tested",
                "no_notice",
                exp,
                "No notice was available to inspect",
                page=self.obs["start"]["url"],
                component="notice",
                confidence="Low",
                limitation="Depends on WEB-NOT-001",
            )
        for n in docs:
            s = self.find(c["open_ended_data"], n["text"], regex=True)
            if s:
                self.add(
                    rid,
                    "Needs Review",
                    "data_listed_as_examples",
                    "An itemised description of the personal data collected",
                    "The notice describes the personal data as examples or an open-ended list",
                    page=n["url"],
                    component=f"notice:{n['kind']}:list",
                    evidence=[excerpt(s)],
                    confidence="Medium",
                    limitation="A complete list may follow elsewhere in the notice",
                )
                break
        self.reconcile()

    def reconcile(self):
        """WS-07: each form field category against its nearest notice. Explicit match only; never copied across forms."""
        rid, c = "WEB-NOT-002", self.c
        for p in self.pages():
            for f in p.get("forms", []):
                cats = sorted({x["category"] for x in f.get("fields", []) if x["category"] != "authentication"})
                if not cats:
                    continue
                own = [
                    n
                    for n in self.notices()
                    if n["kind"] == "inline" and n.get("page") == p["url"] and n.get("form") == f["id"]
                ]
                docs = own + [
                    n for n in self.notices() if n["kind"] == "linked"
                ]  # the inline text plus the full notice it points to
                for cat in cats:
                    exp = f"The notice names '{cat}' collected by this form"
                    comp = f"form:{f['id']}:{cat}"
                    if not docs:
                        self.add(
                            rid,
                            "Needs Review",
                            "notice_unavailable",
                            exp,
                            "No notice available to compare with this form",
                            page=p["url"],
                            component=comp,
                            journey="form-notice",
                            confidence="Low",
                        )
                        continue
                    hit = gen = None
                    for n in docs:
                        hit = hit or said.names(n["text"], c["category_terms"].get(cat, []))
                        gen = gen or self.find(c["generic_category_terms"], n["text"])
                    if hit:
                        self.add(
                            rid,
                            "Passed",
                            "explicit_category_match",
                            exp,
                            f"The notice names {cat}",
                            page=p["url"],
                            component=comp,
                            journey="form-notice",
                            evidence=[f"'{cat}' is named in the notice"],
                        )
                    elif gen:
                        self.add(
                            rid,
                            "Needs Review",
                            "generic_category_only",
                            exp,
                            f"The form asks for {cat}; the notice uses only generic wording. Confirm it covers {cat}.",
                            page=p["url"],
                            component=comp,
                            journey="form-notice",
                            evidence=[excerpt(gen)],
                            confidence="Low",
                        )
                    else:
                        self.add(
                            rid,
                            "Needs Review",
                            "no_match_in_inspected_text",
                            exp,
                            f"The form asks for {cat}; no matching wording in the inspected notice text. A missing word does not prove unlawful collection.",
                            page=p["url"],
                            component=comp,
                            journey="form-notice",
                            confidence="Low",
                        )

    def notices_rules(self):
        c = self.c
        self.notice_text_rule(
            "WEB-NOT-003",
            c["withdrawal"],
            c["withdrawal_generic"],
            expected="A withdrawal instruction with an identifiable route",
            label="Withdrawal instruction",
            easy=True,
        )
        self.rights()
        self.board()
        self.contact()
        self.notice_text_rule(
            "WEB-GRV-001",
            c["grievance"],
            c["grievance_generic"],
            expected="Grievance instructions with a contact or submission route, and a reply within 90 days",
            label="Grievance route",
            max_days=90,
        )
        self.notice_text_rule(
            "WEB-DPR-004",
            c["nomination"],
            c["nomination_generic"],
            expected="Nomination guidance with an exercise route",
            label="Nomination guidance",
            within=c["nomination_about"],
        )
        for rid, key, label in [
            ("WEB-NOT-007", "sharing", "Sharing disclosure"),
            ("WEB-NOT-009", "safeguards", "Safeguards description"),
            ("WEB-NOT-010", "transfers", "Transfer statement"),
            ("WEB-NOT-011", "children", "Children-related statement"),
        ]:
            self.advisory(rid, c[key], label)
        self.advisory(
            "WEB-NOT-008",
            c["retention_specific"],
            "Retention period or criterion",
            regex=True,
            generic=c["retention_generic"],
        )
        self.cookie_lifetime()

    def contact(self):
        """Section 8(9): the Data Protection Officer, or a person who answers questions about personal data. Somebody for
        complaints alone is a question: whether that is enough is for a lawyer."""
        rid, c = "WEB-DPO-001", self.c
        exp, label = "Published contact of somebody who answers questions about personal data", "Privacy contact"
        docs = self.notices()
        named = [s for n in docs for s, _ in said.statements(n["text"], c["dpo_role"]) if not said.for_others(s)]
        officer = any(
            self.with_route([s for s in self.find_all(c["dpo_role"], n["text"]) if s in named], n["text"], n["url"])[1]
            for n in docs
        )
        refused = any(not given for n in docs for _, given in said.statements(n["text"], c["dpo_role"]))
        for n in docs if not officer and not refused else ():
            links = said.links_of(n["url"], self.pages())
            if hit := said.answers_questions(n["text"], self.owner, links, c["complaint_role"]):
                return self.add(
                    rid,
                    "Passed",
                    "questions_and_route",
                    exp,
                    "The notice says where questions about personal data go",
                    page=n["url"],
                    component=f"notice:{n['kind']}",
                    evidence=[excerpt(hit[0]), f"route: {excerpt(hit[1], 60)}"],
                )
        for n in docs if not named else ():
            if only := self.find_all(c["complaint_role"], n["text"]):
                return self.add(
                    rid,
                    "Needs Review",
                    "complaints_only",
                    exp,
                    COMPLAINTS_ONLY,
                    page=n["url"],
                    component=f"notice:{n['kind']}",
                    evidence=[excerpt(only[0])],
                    confidence="Medium",
                )
        self.notice_text_rule(rid, c["dpo_role"], c["contact_generic"], expected=exp, label=label)

    def cookie_lifetime(self):
        """Good practice only: the Act and Rules do not ask a notice to say how long cookies last."""
        docs = [
            n
            for n in self.notices()
            if self._has("cookies", n["text"].lower()) or self._has("cookie", n["text"].lower())
        ]
        if not docs:
            return
        s = next((x for n in docs if (x := self.find([self.c["cookie_lifetime"]], n["text"], regex=True))), None)
        self.add(
            "WEB-NOT-008",
            "Informational",
            "cookie_lifetime_stated" if s else "cookie_lifetime_not_located",
            "Locate: how long cookies last",
            "The notice says how long cookies last" if s else "The notice mentions cookies but not how long they last",
            page=docs[0]["url"],
            component="notice:cookies",
            evidence=[excerpt(s)] if s else [],
            applicability="advisory",
            limitation="Good practice; not required in the notice by the Act or the Rules",
        )

    def advisory(self, rid, phrases, label, regex=False, generic=None):
        docs = self.notices()
        for n in docs:
            s = self.find(phrases, n["text"], regex)
            if s:
                self.add(
                    rid,
                    "Informational",
                    "located",
                    f"Locate: {label.lower()}",
                    f"{label} located",
                    page=n["url"],
                    component=f"notice:{n['kind']}",
                    evidence=[excerpt(s)],
                    applicability="advisory",
                )
                return
        for n in docs if generic else []:
            g = self.find(generic, n["text"])
            if g:
                self.add(
                    rid,
                    "Informational",
                    "generic_wording_only",
                    f"Locate: {label.lower()}",
                    "Only generic wording found; no period or criterion",
                    page=n["url"],
                    component=f"notice:{n['kind']}",
                    evidence=[excerpt(g)],
                    confidence="Low",
                    applicability="advisory",
                )
                return
        self.add(
            rid,
            "Informational",
            "not_located" if docs else "no_notice",
            f"Locate: {label.lower()}",
            f"{label} not located in the inspected notice text" if docs else "No notice was available",
            page=docs[0]["url"] if docs else self.obs["start"]["url"],
            component="notice",
            applicability="advisory",
            limitation="Advisory pending applicability",
        )

    def rights(self):
        rid, c = "WEB-NOT-004", self.c
        docs = self.notices()
        exp = "Each right (access, correction, erasure) identified with a route to exercise it"
        if not docs:
            return self.notice_text_rule(rid, [], [], expected=exp, label="Rights statement")
        any_found = False
        for right, phrases in c["rights"].items():
            hits = [(n, *self.with_route(self.right_sentences(right, n["text"]), n["text"], n["url"])) for n in docs]
            hit = next((h for h in hits if h[2]), None) or next((h for h in hits if h[1]), None)
            if hit:
                any_found = True
                route = hit[2] or self.request_contact(hit[0]["text"], hit[0]["url"])
                if route:
                    self.add(
                        rid,
                        "Passed",
                        "right_and_route",
                        f"Right to {right} with a route",
                        f"Right to {right} stated with a route",
                        page=hit[0]["url"],
                        component=f"right:{right}",
                        evidence=[excerpt(hit[1]), f"route: {excerpt(route, 60)}"],
                    )
                else:
                    self.add(
                        rid,
                        "Needs Review",
                        "right_without_route",
                        f"Right to {right} with a route",
                        f"Right to {right} stated, no route near it",
                        page=hit[0]["url"],
                        component=f"right:{right}",
                        evidence=[excerpt(hit[1])],
                        confidence="Medium",
                    )
            else:
                full = self.full_notice()
                self.add(
                    rid,
                    "Needs Review",
                    "right_not_matched" if full else "limited_notice_evidence",
                    f"Right to {right} with a route",
                    f"Right to {right} not matched in the inspected text",
                    page=(full or docs[0])["url"],
                    component=f"right:{right}",
                    evidence=[f"searched {len(phrases)} phrases"],
                    confidence="Low",
                )
        if not any_found:
            g = next(
                (
                    (n, self.find(c["rights_generic"], n["text"]))
                    for n in docs
                    if self.find(c["rights_generic"], n["text"])
                ),
                None,
            )
            if g:
                self.add(
                    rid,
                    "Needs Review",
                    "generic_wording_only",
                    exp,
                    "Only generic rights wording found",
                    page=g[0]["url"],
                    component="right:any",
                    evidence=[excerpt(g[1])],
                    confidence="Low",
                )

    def board(self):
        rid, c = "WEB-NOT-005", self.c
        exp = "Instructions to complain to the Data Protection Board with a usable route"
        docs = self.notices()
        hit = named = None
        for n in docs:
            for s, given in said.statements(n["text"], c["board"]):
                named = named or (n, s)
                if given and re.search(c["board_complaint"], s, re.I) and said.board_link(said.around(s, n["text"])):
                    hit = hit or (n, s)
        if hit:
            self.add(
                rid,
                "Passed",
                "board_and_route",
                exp,
                "Board complaint instructions found",
                page=hit[0]["url"],
                component=f"notice:{hit[0]['kind']}",
                evidence=[excerpt(hit[1])],
            )
        elif named:
            self.add(
                rid,
                "Needs Review",
                "board_named_only",
                exp,
                "The Board is named, but there is no link where people can complain (Rule 3(c)(iii))",
                page=named[0]["url"],
                component=f"notice:{named[0]['kind']}",
                evidence=[excerpt(named[1])],
                confidence="Low",
            )
        else:
            self.notice_text_rule(rid, c["board"], [], expected=exp, label="Board complaint instruction")

    def not006(self):
        rid = "WEB-NOT-006"
        langs = set(rulepack.load()["website"]["indian_langs"])
        exp = "A supported language indicator and inspectable notice text"
        docs = self.notices(empty=True)
        if not docs:
            return self.add(
                rid,
                "Not Tested",
                "no_notice",
                exp,
                "No notice was available",
                page=self.obs["start"]["url"],
                component="notice",
                confidence="Low",
                limitation="Depends on WEB-NOT-001",
            )
        docs = [n for n in docs if said.says_what_and_why(n["text"])] or docs[:1]
        if not said.says_what_and_why(docs[0]["text"]):
            return self.add(
                rid,
                "Needs Review",
                "no_real_notice",
                exp,
                "The text found does not say which data is used and why, so there is no notice whose language can be judged",
                page=docs[0]["url"],
                component=f"notice:{docs[0]['kind']}",
                confidence="Medium",
                evidence=[excerpt(docs[0]["text"])],
                limitation="Depends on WEB-NOT-001",
            )
        n = docs[0]
        lang = (n.get("lang") or "").lower()
        if not lang and self.reads_as_english(n["text"]) and said.is_written_in(n["text"], "en"):
            return self.add(
                rid,
                "Passed",
                "language_read_as_english",
                exp,
                "The page declares no language; its text was read and is in English",
                page=n["url"],
                component=f"notice:{n['kind']}",
                evidence=[f"English text ({len(n['text'])} characters)"],
                limitation="Add lang to the page so assistive tools read it correctly",
            )
        if lang and lang.split("-")[0] in langs and said.is_written_in(n["text"], lang):
            self.add(
                rid,
                "Passed",
                "language_supported",
                exp,
                f"Notice declares language '{lang}' and its text was read",
                page=n["url"],
                component=f"notice:{n['kind']}",
                evidence=[f"lang={lang}"],
            )
        else:
            self.add(
                rid,
                "Needs Review",
                "language_missing" if not lang else "language_unsupported",
                exp,
                "No language declared on the notice"
                if not lang
                else f"The page says its language is '{lang}', but the notice text does not read like it",
                page=n["url"],
                component=f"notice:{n['kind']}",
                evidence=[f"lang={lang or 'none'}"],
                confidence="Low",
            )

    def reads_as_english(self, text):
        """True for a text of 80 words or more in which one word in eight is a common English word."""
        words = re.findall(r"[^\W\d_]+", (text or "").lower())
        common = set(self.c["english_words"])
        plain = sum(ch.isascii() for ch in text or "") > 0.95 * len(text or "")
        return len(words) >= 80 and plain and sum(w in common for w in words) * 8 >= len(words)

    def not012(self):
        rid = "WEB-NOT-012"
        variants = sorted({v for p in self.pages() for v in p.get("language_variants", [])})
        if variants:
            self.add(
                rid,
                "Informational",
                "variants_found",
                "Reachable language variants",
                "Language variants found: " + ", ".join(variants[:8]),
                page=self.obs["start"]["url"],
                component="site",
                evidence=variants[:8],
                applicability="advisory",
            )
        else:
            self.add(
                rid,
                "Informational",
                "no_variants",
                "Reachable language variants",
                "No language switch or variant found in inspected pages",
                page=self.obs["start"]["url"],
                component="site",
                applicability="advisory",
                limitation="A language name or tag alone is only a hint",
            )

    # ---------- consent ----------
    def journey(self, name):
        return (self.obs.get("journeys") or {}).get(name) or {"state": "not_run", "reason": "Journey not run"}

    def services(self, j, phases=None):
        return [s for s in j.get("services", []) if phases is None or s.get("phase") in phases]

    def tracking_uncertain(self, j):
        """Presence is a clue, not proof of transmission or purpose."""
        return bool(
            j.get("third_party_hosts")
            or any(c.get("category") in ("known_tracker", "third_party") for c in j.get("cookies", []))
            or any(s.get("category") not in self.c["optional_categories"] for s in self.services(j))
        )

    def cookie_review(self, rid, j, journey, exp):
        """Something that may track people is there, and the scan cannot tell what it does."""
        count = sum(c.get("category") in ("known_tracker", "third_party") for c in j.get("cookies") or [])
        hosts = len({*(j.get("third_party_hosts") or []), *(x.get("host") for x in self.services(j))})
        self.add(
            rid,
            "Needs Review",
            "tracking_unresolved",
            exp,
            "; ".join(
                part
                for part in (
                    f"{count} tracker or third-party cookies are set" if count else "",
                    f"requests go to {hosts} other compan{'y' if hosts == 1 else 'ies'}" if hosts else "",
                )
                if part
            )
            + ". The scan cannot tell what they are used for",
            component="network",
            journey=journey,
            confidence="Medium",
            evidence=[f"{count} relevant cookies, {j.get('requests', 0)} requests observed"],
        )

    def con001(self):
        rid, j = "WEB-CON-001", self.journey("before_choice")
        exp = "No optional (analytics or advertising) service before any consent choice"
        if j["state"] != "completed":
            return self.add(
                rid,
                "Error" if j["state"] == "error" else "Not Tested",
                f"journey_{j['state']}",
                exp,
                j.get("reason") or "Before-choice observation incomplete",
                page=self.obs["start"]["url"],
                journey="before_choice",
                component="network",
                confidence="Low",
                limitation="Incomplete observation window",
            )
        if not j.get("pages") or not j.get("requests") or not isinstance(j.get("services"), list):
            return self.add(rid, "Not Tested", "missing_network", exp, "No usable request capture", confidence="Low")
        opt = set(self.c["optional_categories"])
        flagged = [s for s in self.services(j) if s.get("category") in opt]
        unclear = [s for s in self.services(j) if s.get("category") not in opt]
        for s in _dedupe(flagged):
            self.add(
                rid,
                "Failed",
                "optional_before_choice",
                exp,
                f"{s['name']} ({s['category']}) {'loaded' if s.get('completed') else 'was requested'} before any choice",
                page=s.get("page") or self.obs["start"]["url"],
                component=f"service:{s['name']}",
                journey="before_choice",
                evidence=[f"host {s['host']}", f"request {'completed' if s.get('completed') else 'attempted'}"],
            )
        for s in _dedupe(unclear):
            self.add(
                rid,
                "Needs Review",
                "unclassified_service",
                exp,
                f"{s['name']} was requested before any choice; its purpose is not classified",
                page=s.get("page") or self.obs["start"]["url"],
                component=f"service:{s['name']}",
                journey="before_choice",
                evidence=[f"host {s['host']}"],
                confidence="Medium",
            )
        # A page-discovery fetch (sitemap, robots) that was kept out of scope is not a service the page loaded.
        blocked = [b for b in self.obs.get("blocked") or [] if b.get("journey") != "discovery"]
        if not flagged and not unclear and self.tracking_uncertain(j):
            return self.cookie_review(rid, j, "before_choice", exp)
        if not flagged and not unclear and (j.get("third_party_hosts") or blocked):
            return self.add(
                rid,
                "Needs Review",
                "incomplete_classification",
                exp,
                "Unclassified or blocked requests need review",
                page=self.obs["start"]["url"],
                component="network",
                journey="before_choice",
                confidence="Medium",
            )
        if not flagged and not unclear:
            self.add(
                rid,
                "Passed",
                "none_observed",
                exp,
                f"0 known optional services across {j.get('pages', 0)} page(s) in a complete observation window",
                page=self.obs["start"]["url"],
                component="network",
                journey="before_choice",
                evidence=[
                    f"{j.get('requests', 0)} requests observed",
                    f"{len(j.get('third_party_hosts', []))} other third-party hosts recorded",
                ],
            )

    def con002(self):
        rid, j = "WEB-CON-002", self.journey("before_choice")
        b = self.obs.get("banner")
        exp = "A recognised choice interface when optional services are present (approved policy)"
        opt = [s for s in self.services(j) if s.get("category") in self.c["optional_categories"]]
        if b and b.get("found") and not any(x != "other control" for x in b.get("buttons", [])):
            self.add(
                rid, "Needs Review", "no_controls", exp, "Banner text without recognised controls", confidence="Low"
            )
        elif b and b.get("found"):
            self.add(
                rid,
                "Passed",
                "interface_found",
                exp,
                "A consent interface was recognised",
                page=self.obs["start"]["url"],
                component=f"banner:{b.get('location', 'main')}",
                evidence=["buttons: " + ", ".join(b.get("buttons", [])[:6])],
            )
        elif j["state"] != "completed":
            self.add(
                rid,
                "Not Tested",
                "journey_incomplete",
                exp,
                "Before-choice observation incomplete",
                page=self.obs["start"]["url"],
                component="banner",
                confidence="Low",
            )
        elif not isinstance(b, dict) or "found" not in b or not j.get("requests") or "services" not in j:
            self.add(
                rid, "Not Tested", "missing_capture", exp, "Banner or network observation unavailable", confidence="Low"
            )
        elif not opt and self.tracking_uncertain(j):
            return self.cookie_review(rid, j, "before_choice", exp)
        elif not opt:
            self.add(
                rid,
                "Not Applicable",
                "no_optional_services",
                exp,
                "No optional services observed, so the policy does not require an interface",
                page=self.obs["start"]["url"],
                component="banner",
                applicability="not_applicable",
            )
        elif b.get("tool"):
            self.add(
                rid,
                "Needs Review",
                "consent_tool_without_banner",
                exp,
                f"{b['tool']} was loaded, a tool that asks for consent, but its banner was not seen",
                page=self.obs["start"]["url"],
                component="banner",
                evidence=[str(b["tool"])[:40]],
                confidence="Medium",
                limitation="The banner may be shown only to some visitors, or in a way that the scan cannot read",
            )
        else:
            self.add(
                rid,
                "Failed",
                "interface_missing",
                exp,
                f"{len(_dedupe(opt))} optional service(s) observed and no consent interface found on any inspected page",
                page=self.obs["start"]["url"],
                component="banner",
                evidence=[s["name"] for s in _dedupe(opt)][:5],
            )

    def con003(self):
        rid, c = "WEB-CON-003", self.c
        exp = "Optional consent choices start unselected"
        boxes = [(p, f, b) for p in self.pages() for f in p.get("forms", []) for b in f.get("checkboxes", [])]
        consent = [
            (p, f, b)
            for p, f, b in boxes
            if not re.search(
                r"\b(?:opt[ -]?out|unsubscribe|decline|refuse|do not|don['’]t|no)\b|नहीं|ಇಲ್ಲ|இல்லை", b["label"], re.I
            )
            and self.find(c["consent_purpose_words"], b["label"].lower())
            and not self.find(c["unrelated_checkbox_words"], b["label"].lower())
        ]
        if not consent:
            return self.add(
                rid,
                "Not Applicable",
                "no_consent_checkbox",
                exp,
                f"No consent checkbox on inspected forms ({len(boxes)} other checkbox(es) excluded)",
                page=self.obs["start"]["url"],
                component="forms",
                applicability="not_applicable",
            )
        for p, f, b in consent:
            if not isinstance(b.get("checked"), bool):
                self.add(
                    rid,
                    "Not Tested",
                    "missing_checkbox_state",
                    exp,
                    "Checkbox state unavailable",
                    page=p["url"],
                    component=f"form:{f['id']}:checkbox",
                    confidence="Low",
                )
            elif b.get("checked"):
                self.add(
                    rid,
                    "Failed",
                    "preselected_consent",
                    exp,
                    "A consent option is selected before the visitor acts",
                    page=p["url"],
                    component=f"form:{f['id']}:checkbox",
                    evidence=[excerpt(b["label"], 100)],
                )
            else:
                self.add(
                    rid,
                    "Passed",
                    "not_preselected",
                    exp,
                    "Consent option starts unselected",
                    page=p["url"],
                    component=f"form:{f['id']}:checkbox",
                    evidence=[excerpt(b["label"], 100)],
                )

    def con_journey(self, rid, name):
        j = self.journey(name)
        exp = "No optional service after confirmed rejection or reload"
        if j["state"] != "completed":
            return self.add(
                rid,
                "Error" if j["state"] == "error" else "Not Tested",
                f"journey_{j['state']}",
                exp,
                j.get("reason") or "Reject journey not run",
                page=self.obs["start"]["url"],
                component="banner",
                journey=name,
                confidence="Low",
                limitation="An untested or unconfirmed Reject proves nothing",
            )
        if j.get("confirmed") is not True or not j.get("control"):
            return self.add(
                rid,
                "Needs Review",
                "reject_unconfirmed",
                exp,
                "The observation does not confirm that the visitor's refusal took effect",
                page=self.obs["start"]["url"],
                component="banner",
                journey=name,
                evidence=[f"control '{j.get('control')}'"],
                confidence="Low",
                limitation="An unconfirmed Reject proves nothing",
            )
        opt = set(self.c["optional_categories"])
        bad = [s for s in self.services(j, ("immediate", "reload")) if s.get("category") in opt]
        unclear = [s for s in self.services(j, ("immediate", "reload")) if s.get("category") not in opt]
        for s in _dedupe(bad):
            self.add(
                rid,
                "Failed",
                "optional_after_reject",
                exp,
                f"{s['name']} requested after Reject ({s['phase']})",
                page=s.get("page") or self.obs["start"]["url"],
                component=f"service:{s['name']}",
                journey=name,
                evidence=[f"host {s['host']}", f"control '{j.get('control')}'"],
            )
        for s in _dedupe(unclear):
            self.add(
                rid,
                "Needs Review",
                "unclassified_after_reject",
                exp,
                f"{s['name']} requested after Reject; purpose not classified",
                page=s.get("page") or self.obs["start"]["url"],
                component=f"service:{s['name']}",
                journey=name,
                evidence=[f"host {s['host']}"],
                confidence="Medium",
            )
        if not bad and not unclear and self.tracking_uncertain(j):
            return self.cookie_review(rid, j, name, exp)
        if not bad and not unclear and (not j.get("requests") or not isinstance(j.get("services"), list)):
            return self.add(
                rid,
                "Not Tested",
                "missing_network",
                exp,
                "Missing post-choice request capture",
                page=self.obs["start"]["url"],
                journey=name,
                confidence="Low",
            )
        if (
            not bad
            and not unclear
            and (
                j.get("persisted") is not True
                or j.get("third_party_hosts")
                or any(x.get("journey") == name for x in self.obs.get("blocked", []))
            )
        ):
            return self.add(
                rid,
                "Needs Review",
                "reload_uncertain",
                exp,
                "Verify the saved choice and unclassified requests after reload",
                page=self.obs["start"]["url"],
                journey=name,
                confidence="Medium",
            )
        if not bad and not unclear:
            self.add(
                rid,
                "Passed",
                "none_after_reject",
                exp,
                "Reject confirmed; 0 known optional services immediately and after reload",
                page=self.obs["start"]["url"],
                component="banner",
                journey=name,
                evidence=[f"control '{j.get('control')}'", f"{j.get('requests', 0)} requests observed"],
            )

    def con_revisit(self):
        """Revisit after a saved Reject (same browser profile, new tab). Adds evidence only when the visit ran."""
        rid, j = "WEB-CON-004", (self.obs.get("journeys") or {}).get("revisit")
        if not j or j.get("state") == "not_run":
            return
        exp = "No optional service when the visitor returns after rejecting"
        page = self.obs["start"]["url"]
        if j.get("state") != "completed":
            return self.add(
                rid,
                "Needs Review",
                "revisit_unverified",
                exp,
                j.get("reason") or "The revisit could not be completed",
                page=page,
                component="banner",
                journey="revisit",
                confidence="Low",
                limitation="An incomplete revisit proves nothing",
            )
        opt = set(self.c["optional_categories"])
        bad = [x for x in _dedupe(j.get("services") or []) if x.get("category") in opt]
        for x in bad:
            self.add(
                rid,
                "Failed",
                "optional_on_revisit",
                exp,
                f"{x['name']} requested when the visitor returned after Reject",
                page=x.get("page") or page,
                component=f"service:{x['name']}",
                journey="revisit",
                evidence=[f"host {x['host']}", "choice saved in the same browser profile"],
            )
        if not bad and self.tracking_uncertain(j):
            return self.cookie_review(rid, j, "revisit", exp)
        if not bad and j.get("banner_reappeared"):
            self.add(
                rid,
                "Needs Review",
                "choice_not_remembered",
                exp,
                "The consent banner appeared again on return; check that the refusal is remembered",
                page=page,
                component="banner",
                journey="revisit",
                confidence="Medium",
            )
        elif not bad and j.get("requests"):
            self.add(
                rid,
                "Passed",
                "none_on_revisit",
                exp,
                "No known optional service when the visitor returned after Reject",
                page=page,
                component="banner",
                journey="revisit",
                evidence=[f"{j.get('requests')} requests observed"],
            )

    def con_withdraw(self):
        """Withdrawal after an approved Accept (s.6(4), s.6(6)). Runs only with the Accept opt-in; never a pass by default."""
        rid, j = "WEB-CON-004", (self.obs.get("journeys") or {}).get("withdraw")
        if not j or j.get("state") == "not_run":
            return
        exp = "After withdrawing consent, no optional service immediately or after reload"
        page = self.obs["start"]["url"]
        if j.get("state") != "completed" or j.get("confirmed") is not True:
            return self.add(
                rid,
                "Needs Review",
                "withdrawal_unverified",
                exp,
                j.get("reason") or "The withdrawal could not be confirmed",
                page=page,
                component="banner",
                journey="withdraw",
                evidence=[f"route '{j['route']}'"] if j.get("route") else [],
                confidence="Low",
                limitation="A withdrawal that could not be completed or confirmed is not a failure",
            )
        opt = set(self.c["optional_categories"])
        bad = [x for x in _dedupe(j.get("services") or []) if x.get("category") in opt]
        for x in bad:
            self.add(
                rid,
                "Failed",
                "optional_after_withdrawal",
                exp,
                f"{x['name']} requested after consent was withdrawn ({x['phase']})",
                page=x.get("page") or page,
                component=f"service:{x['name']}",
                journey="withdraw",
                evidence=[f"host {x['host']}", f"route '{j.get('route')}'", f"control '{j.get('control')}'"],
            )
        if not bad and self.tracking_uncertain(j):
            return self.cookie_review(rid, j, "withdraw", exp)
        if not bad and j.get("requests"):
            self.add(
                rid,
                "Passed",
                "none_after_withdrawal",
                exp,
                f"Consent withdrawn in {j.get('steps')} steps; no known optional service afterwards",
                page=page,
                component="banner",
                journey="withdraw",
                evidence=[f"route '{j.get('route')}'", f"control '{j.get('control')}'"],
            )

    def con005(self):
        rid, b = "WEB-CON-005", self.obs.get("banner")
        exp = "A reachable refusal route in the consent interface"
        if not (b and b.get("found")):
            return self.add(
                rid,
                "Not Applicable",
                "no_banner",
                exp,
                "No consent interface was found",
                page=self.obs["start"]["url"],
                component="banner",
                applicability="not_applicable",
            )
        rej = self.journey("reject")
        if rej.get("control") and rej.get("state") == "completed" and rej.get("confirmed") is True:
            two = rej.get("steps") == 2
            return self.add(
                rid,
                "Passed",
                "reject_in_two_steps" if two else "reject_in_first_layer",
                exp,
                f"Refusal control '{rej['control']}' in the first layer"
                + (f", then '{rej.get('save_control')}': refusing takes 2 clicks" if two else ""),
                page=self.obs["start"]["url"],
                component="banner:layer1",
                evidence=[f"control '{rej['control']}'"],
            )
        if rej.get("control") and rej.get("state") == "stopped":
            return self.add(
                rid,
                "Needs Review",
                "refusal_not_confirmed",
                exp,
                f"The banner offers '{rej['control']}', but the scan could not confirm that it works",
                page=self.obs["start"]["url"],
                component="banner:layer1",
                evidence=[f"control '{rej['control']}'"],
                confidence="Medium",
                limitation=rej.get("reason") or "",
            )
        pref = self.journey("preferences")
        if any(c.get("initial") and not c.get("necessary") for c in pref.get("categories", [])):
            return self.add(
                rid,
                "Needs Review",
                "optional_defaults",
                exp,
                "Optional purposes were already enabled. Verify that refusal is effective.",
                journey="preferences",
                confidence="Medium",
                evidence=["Optional default on"],
            )
        if pref["state"] == "completed":
            if (
                pref.get("saved")
                and pref.get("persisted")
                and any(not c.get("necessary") for c in pref.get("categories", []))
            ):
                return self.add(
                    rid,
                    "Passed",
                    "refusal_in_preferences",
                    exp,
                    "Optional categories could be switched off and saved",
                    page=self.obs["start"]["url"],
                    component="banner:preferences",
                    journey="preferences",
                    evidence=[", ".join(c["label"] for c in pref["categories"][:5])],
                )
            if not pref.get("categories") or not pref.get("saved") or not pref.get("persisted"):
                return self.add(
                    rid,
                    "Needs Review",
                    "preferences_uncertain",
                    exp,
                    "Could not verify a saved refusal",
                    confidence="Low",
                )
            return self.add(
                rid,
                "Failed",
                "no_refusal_route",
                exp,
                "No refusal control in the first layer or the preferences panel",
                page=self.obs["start"]["url"],
                component="banner",
                evidence=["buttons: " + ", ".join(b.get("buttons", [])[:6])],
            )
        self.add(
            rid,
            "Needs Review",
            "layers_not_inspected",
            exp,
            "No refusal control in the first layer; the preferences layer could not be inspected",
            page=self.obs["start"]["url"],
            component="banner",
            evidence=["buttons: " + ", ".join(b.get("buttons", [])[:6])],
            confidence="Medium",
            limitation=pref.get("reason", ""),
        )

    def con006(self):
        rid, pref = "WEB-CON-006", self.journey("preferences")
        exp = "Selectable purposes with a saved preference state"
        b = self.obs.get("banner")
        if not (b and b.get("found")):
            return self.add(
                rid,
                "Not Applicable",
                "no_banner",
                exp,
                "No consent interface was found",
                page=self.obs["start"]["url"],
                component="banner",
                applicability="not_applicable",
            )
        on = [c for c in pref.get("categories", []) if c.get("initial") and not c.get("necessary")]
        if pref["state"] == "completed" and on:
            return self.add(
                rid,
                "Failed",
                "optional_preenabled",
                "Optional purposes are off until the user turns them on",
                f"{len(on)} optional purpose(s) already switched on when the panel opened",
                page=self.obs["start"]["url"],
                component="banner:preferences",
                journey="preferences",
                evidence=[", ".join(c["label"] for c in on[:6])],
            )
        if (
            pref["state"] == "completed"
            and pref.get("saved")
            and pref.get("persisted")
            and any(c.get("necessary") is False and c.get("initial") is False for c in pref.get("categories", []))
        ):
            return self.add(
                rid,
                "Passed",
                "purposes_saved",
                exp,
                f"{len(pref['categories'])} purpose(s) selectable; choice saved and kept after reload",
                page=self.obs["start"]["url"],
                component="banner:preferences",
                journey="preferences",
                evidence=[", ".join(c["label"] for c in pref["categories"][:6])],
            )
        if pref["state"] in ("not_run", "error"):
            return self.add(
                rid,
                "Error" if pref["state"] == "error" else "Not Tested",
                "preferences_unavailable",
                exp,
                "Preferences were not tested",
                page=self.obs["start"]["url"],
                confidence="Low",
            )
        if pref.get("control"):
            return self.add(
                rid,
                "Needs Review",
                "settings_label_only",
                exp,
                f"A '{pref['control']}' control exists; purposes or saving could not be verified",
                page=self.obs["start"]["url"],
                component="banner:preferences",
                journey="preferences",
                evidence=[f"control '{pref['control']}'"],
                confidence="Low",
                limitation=pref.get("reason", ""),
            )
        self.add(
            rid,
            "Informational",
            "no_preferences",
            exp,
            "No preferences control in the consent interface (advisory unless policy requires it)",
            page=self.obs["start"]["url"],
            component="banner",
            applicability="advisory",
        )

    # ---------- v2 checks (brief §7) ----------
    def con007(self):
        """Rule 3(c)(i): withdrawing consent is comparable in ease to giving it. Observed by the withdraw journey."""
        rid, j = "WEB-CON-007", (self.obs.get("journeys") or {}).get("withdraw")
        exp = "After accepting, a visible control lets the visitor withdraw in a few steps from the page"
        page = self.obs["start"]["url"]
        limit = int(self.c.get("withdraw_max_steps", 3))
        if not j or j.get("state") == "not_run":
            return self.add(
                rid,
                "Not Tested",
                "withdraw_not_run",
                exp,
                (j or {}).get("reason") or "Withdrawal is tested only with the approved Accept journey",
                page=page,
                journey="withdraw",
                component="banner",
                confidence="Low",
                limitation="Approve the Accept journey on the source to test withdrawal",
            )
        if j.get("state") == "completed" and j.get("confirmed") is True:
            if j.get("services") or self.tracking_uncertain(j) or not j.get("requests"):
                return self.add(
                    rid,
                    "Needs Review",
                    "withdraw_effect_unverified",
                    exp,
                    "The control closed but the scan could not confirm that tracking stopped.",
                    journey="withdraw",
                    confidence="Medium",
                    evidence=[f"{len(j.get('services', []))} service requests after withdrawal"],
                )
            steps = int(j.get("steps") or 0)
            if steps and steps <= limit:
                return self.add(
                    rid,
                    "Passed",
                    "withdraw_easy",
                    exp,
                    f"Consent withdrawn in {steps} step{'s' if steps != 1 else ''} with '{j.get('control')}'",
                    page=page,
                    journey="withdraw",
                    component="banner",
                    evidence=[f"control '{j.get('control')}'", f"route '{j.get('route')}'"],
                )
            return self.add(
                rid,
                "Needs Review",
                "withdraw_many_steps",
                exp,
                f"Withdrawal took {steps} steps, more than the {limit} it takes to accept and change",
                page=page,
                journey="withdraw",
                component="banner",
                confidence="Medium",
                evidence=[f"control '{j.get('control')}'"],
            )
        return self.add(
            rid,
            "Needs Review",
            "withdraw_control_missing",
            exp,
            j.get("reason") or "No way to withdraw was confirmed",
            page=page,
            journey="withdraw",
            component="banner",
            confidence="Low",
            limitation="The control may exist outside the inspected pages, for example in an account page",
        )

    def con008(self):
        """Session-recording or keystroke-capturing services on a site that collects personal data in forms."""
        rid = "WEB-CON-008"
        exp = "No session-recording service runs on pages where people type personal data"
        forms = [p for p in self.pages() if any(f.get("fields") for f in p.get("forms", []))]
        if not forms:
            return self.add(
                rid,
                "Not Applicable",
                "no_forms",
                exp,
                "No personal-data form was found",
                component="forms",
                applicability="not_applicable",
            )
        rec = set(self.c.get("session_recording") or [])
        seen = {}
        for name, j in (self.obs.get("journeys") or {}).items():
            for x in j.get("services") or []:
                if x.get("name") in rec:
                    seen.setdefault(x["name"], (name, x))
        for svc, (jname, x) in seen.items():
            self.add(
                rid,
                "Needs Review",
                "session_recording",
                exp,
                f"{svc} records sessions and may capture what people type into the forms on this site",
                page=x.get("page") or forms[0]["url"],
                component=f"service:{svc}",
                journey=jname,
                evidence=[f"host {x.get('host')}", f"{len(forms)} page(s) with personal-data forms"],
                confidence="Medium",
                limitation="The scan never types into forms, so it cannot show which fields are recorded",
            )
        if not seen and (
            any(
                j.get("third_party_hosts") or any(x.get("category") == "unclassified" for x in j.get("services", []))
                for j in self.obs.get("journeys", {}).values()
            )
            or any(x.get("journey") != "discovery" for x in self.obs.get("blocked", []))
        ):
            return self.add(
                rid,
                "Needs Review",
                "recorder_unknown",
                exp,
                "An unclassified or blocked request prevented the scan from ruling out session recording.",
                component="network",
                confidence="Medium",
                evidence=["Unknown service on a site with forms"],
            )
        if not seen:
            ran = [n for n, j in (self.obs.get("journeys") or {}).items() if j.get("state") == "completed"]
            self.add(
                rid,
                "Passed" if ran else "Not Tested",
                "no_session_recording",
                exp,
                f"No session-recording service was requested in {len(ran)} observed journey(s)",
                component="network",
                evidence=[f"journeys: {', '.join(ran)}"] if ran else [],
                limitation="Only the observed journeys were watched",
            )

    def is_own_page(self, page, link):
        """True when a link on a page stays with this organisation."""
        target = urlsplit(urljoin(page["url"], str(link.get("href") or "")))
        return said.is_own(target.hostname or "", self.owner)

    def covers(self, form, texts):
        """True when a text beside the form says why it is needed, for every kind of data the form asks for."""
        good = [x for x in texts if said.says_what_and_why(x)]
        kinds = {f["category"] for f in form["fields"]}
        return bool(good) and all(any(said.names(x, self.c["category_terms"].get(k, [])) for x in good) for k in kinds)

    def not013(self):
        """s.5(1): the notice accompanies or precedes a request for personal data, on every form page."""
        rid = "WEB-NOT-013"
        exp = "Every page that collects personal data links to the privacy notice or shows it next to the form"
        terms = [t.lower() for t in self.c.get("notice_link") or []]
        forms = [p for p in self.pages() if any(f.get("fields") for f in p.get("forms", []))]
        if not forms:
            return self.add(
                rid,
                "Not Applicable",
                "no_forms",
                exp,
                "No personal-data form was found",
                component="forms",
                applicability="not_applicable",
            )
        for p in forms:
            links = (
                [
                    l
                    for l in p.get("links") or []
                    if any(t in (str(l.get("text") or "") + " " + str(l.get("href") or "")).lower() for t in terms)
                ]
                if isinstance(p.get("links"), list)
                else []
            )
            docs = [n for n in self.notices() if said.says_what_and_why(n["text"])]
            docs = [n for n in docs if n["kind"] != "linked" or said.reads_as_notice(n["text"])]
            links = [l for l in links if self.is_own_page(p, l)] if any(n["kind"] == "linked" for n in docs) else []
            shown = p.get("inline_notices") or []
            inline = all(self.covers(f, [f.get("notice") or "", *shown]) for f in p["forms"] if f.get("fields"))
            if links or inline:
                self.add(
                    rid,
                    "Passed",
                    "notice_at_collection",
                    exp,
                    "Notice " + ("linked from" if links else "shown on") + " the form page",
                    page=p["url"],
                    component="forms",
                    evidence=["inspected notice link" if links else "inline notice"],
                )
            else:
                self.add(
                    rid,
                    "Needs Review",
                    "no_notice_at_collection",
                    exp,
                    "The link to the privacy notice on this form page leads to another website, or to a page without a notice"
                    if p.get("links")
                    else "No link to the privacy notice and no notice wording on this form page",
                    page=p["url"],
                    component="forms",
                    confidence="Medium",
                    evidence=[f"{len(p.get('forms', []))} form(s)"],
                )

    def not014(self):
        """Consent managers (s.6(7)-(9), Rule 4): informational, the notice says whether one can be used."""
        rid = "WEB-NOT-014"
        exp = "Notice says whether a registered consent manager can be used"
        docs = self.notices()
        if not docs:
            return self.add(
                rid, "Not Tested", "no_notice", exp, "No notice text could be read", applicability="inventory"
            )
        terms = [t.lower() for t in self.c.get("consent_manager_terms") or []]
        hit = next((d for d in docs if any(t in (d.get("text") or "").lower() for t in terms)), None)
        self.add(
            rid,
            "Informational",
            "consent_manager_mention" if hit else "no_consent_manager_mention",
            exp,
            "The notice mentions a consent manager" if hit else "The notice does not mention consent managers",
            page=(hit or docs[0]).get("url", ""),
            component="notice",
            applicability="inventory",
        )

    def stage_c(self):
        """Stage C of feat/more-checks: please check, or could not confirm; never Failed, never Passed."""
        for rid, fn in (
            ("WEB-CHD-001", self._optional_age),
            ("WEB-GRV-002", self._one_inbox),
            ("WEB-NOT-015", self._needs_scripts),
            ("WEB-SEC-003", self._browser_reports),
        ):
            if rid in self.out:
                fn(rid)

    def _optional_age(self, rid):
        exp = "A form that asks for age or date of birth makes the answer required"
        asked = 0
        for p in self.pages():
            for f in p.get("forms", []):
                a = f.get("age") or {}
                if not a.get("asked"):
                    continue
                asked += 1
                if not a.get("required"):
                    self.add(
                        rid,
                        "Needs Review",
                        "age_can_be_skipped",
                        exp,
                        f"This form asks for {a.get('how') or 'age'} but lets it be left empty. If children may use "
                        "the service, please check how you find out a user's age before you use their data (s.9).",
                        page=p["url"],
                        component=f"form:{f['id']}",
                        journey="form",
                        confidence="Low",
                    )
        if not self.out[rid]:
            said = (
                f"Every form that asks for age makes it required ({asked} form{'s' if asked != 1 else ''}). "
                "Whether the age is checked is for a person."
                if asked
                else f"No form on {len(self.pages())} inspected page(s) asks for age or date of birth."
            )
            self.add(
                rid,
                "Not Tested",
                "no_age_left_optional",
                exp,
                said,
                component="forms",
                confidence="Low",
                applicability=QUIET,
            )

    def _one_inbox(self, rid):
        exp = "Privacy questions and grievances have their own inbox, not the general support one"
        support = {
            m.group(0).lower()
            for p in self.pages()
            if p.get("text") and _SUPPORT_PAGE.search(p["url"] + " " + (p.get("title") or ""))
            for m in _EMAIL.finditer(p["text"])
        }
        found: dict = {}
        for n in self.notices():
            if n["kind"] != "linked" or not n.get("text"):
                continue
            t = n["text"]
            for m in _EMAIL.finditer(t):
                if _PRIVACY_NEAR.search(t[max(0, m.start() - 250) : m.end() + 100]):
                    found.setdefault(m.group(0).lower(), n["url"])
        if not found:
            self.add(
                rid,
                "Not Tested",
                "no_privacy_address",
                exp,
                "No e-mail address for privacy questions was found in the notice. A form or a phone number cannot be "
                "compared: a person confirms where privacy questions go.",
                component="notice",
                confidence="Low",
            )
            return
        for addr, url in found.items():
            local = addr.split("@")[0]
            if _PRIVACY_INBOX.search(local):
                continue  # its own inbox
            generic = re.sub(r"[._+-]", "", local) in _GENERIC_INBOX
            if not generic and addr not in support:
                continue  # an address of its own (a person's address is never shown)
            said = (
                f"The notice sends privacy questions to a general inbox ({local}@…)"
                if generic
                else "The notice sends privacy questions to the address the contact page gives for other questions"
            )
            self.add(
                rid,
                "Needs Review",
                "privacy_in_general_inbox",
                exp,
                said + ". Please check that privacy requests and grievances reach the person who must answer them, "
                "within the time the Rules set, and are not lost among orders and support tickets.",
                page=url,
                component="notice",
                journey="notice",
                confidence="Low",
            )
        if not self.out[rid]:
            self.add(
                rid,
                "Not Tested",
                "privacy_has_own_inbox",
                exp,
                "Privacy questions have an address of their own. Whether it is answered is for a person.",
                component="notice",
                confidence="Low",
                applicability=QUIET,
            )

    def _needs_scripts(self, rid):
        exp = "The privacy notice can be read without scripts"
        docs = [n for n in self.notices() if n["kind"] == "linked" and len(n.get("text") or "") >= 100]
        unread = 0
        for n in docs:
            k, full = n.get("scriptless_chars"), len(n["text"])
            if k is None:
                unread += 1
            elif k < max(min(200, full // 2), full // 4):  # most of it, or for a short notice half of it
                self.add(
                    rid,
                    "Needs Review",
                    "notice_needs_scripts",
                    exp,
                    f"Without scripts the notice page shows {k} characters of text, against {full} with them. People "
                    "and tools that do not run scripts cannot read it. Please check that the notice text is in the "
                    "page itself.",
                    page=n["url"],
                    component="notice",
                    journey="notice",
                    confidence="Low",
                )
        if not self.out[rid]:
            said = (
                f"Whether {unread} notice page{'s' if unread != 1 else ''} can be read without scripts could not be "
                "checked."
                if unread
                else "The notice could be read without scripts. A person confirms it says the same."
                if docs
                else "No notice page was found to read without scripts."
            )
            self.add(
                rid,
                "Not Tested",
                "notice_without_scripts",
                exp,
                said,
                component="notice",
                confidence="Low",
                applicability=QUIET if docs and not unread else "applies",
            )

    def _browser_reports(self, rid):
        exp = "Error reports and session replays from the browser keep personal data out"
        tools: dict = {}
        for p in self.pages():
            for t in p.get("error_reporting") or ():
                tools.setdefault(t.get("tool", "?"), (t, p["url"]))
        hosts = [
            h
            for h in (self.obs.get("journeys", {}).get("before_choice", {}).get("third_party_hosts") or ())
            if _ERROR_HOSTS.search(h)
        ]
        unread = []
        for name, (t, url) in tools.items():
            label = f"{name} {t['version']}" if t.get("version") else name
            why = None
            if not t.get("read"):
                unread.append(name)
            elif name == "Sentry" and t.get("send_default_pii"):
                why = "sends default personal data (IP address, cookies, user details) with each report"
            elif name == "Sentry" and t.get("replay_unmasked"):
                why = "records session replays with text, inputs or media unmasked"
            elif name == "Datadog RUM" and t.get("privacy") == "allow":
                why = "records everything on screen in session replays (privacy level 'allow')"
            if why:
                self.add(
                    rid,
                    "Needs Review",
                    "browser_reports_carry_personal_data",
                    exp,
                    f"{label} on this site {why}. Please check what it sends and to which country, and mask it "
                    "before it leaves the browser.",
                    page=url,
                    component="scripts",
                    journey="before_choice",
                    confidence="Low",
                )
        if self.out[rid]:
            return
        if unread or (hosts and not tools):
            what = (
                ", ".join(unread)
                if unread
                else "an error-reporting service (" + ", ".join(sorted(set(hosts))[:3]) + ")"
            )
            said = f"The settings of {what} could not be read on the page, so what it sends could not be checked."
        elif tools:
            said = ", ".join(tools) + " keeps personal data out by its settings. A person confirms what it sends."
        else:
            said = "No error reporting from the browser was seen."
        quiet = QUIET if not unread and (tools or not hosts) else "applies"
        self.add(
            rid,
            "Not Tested",
            "browser_reports",
            exp,
            said,
            component="scripts",
            confidence="Low",
            applicability=quiet,
        )

    def inv001(self):
        rid = "WEB-INV-001"
        care = _care_types()
        forms = [
            (p, f)
            for p in self.pages()
            for f in p.get("forms", [])
            if f.get("fields") or care.keys() & set(f.get("types") or ())
        ]
        for p, f in forms:
            extra = [care[t] for t in sorted(care.keys() & set(f.get("types") or ()))]
            self.add(
                rid,
                "Informational",
                "form_inventory",
                "Inventory of forms and field categories",
                "Form asks for: " + ", ".join([*sorted({x["category"] for x in f.get("fields", [])}), *extra]),
                page=p["url"],
                component=f"form:{f['id']}",
                evidence=[f"{len(f['fields'])} field(s); no values stored"],
                applicability="inventory",
            )
        if "WEB-INV-002" in self.out:  # proposed check: on once the reviewer adds it to rules.yaml
            for p, f in forms:
                asked = [care[t] for t in sorted(care.keys() & set(f.get("types") or ()))]
                if asked:
                    self.add(
                        "WEB-INV-002",
                        "Needs Review",
                        "asks_for_data_that_needs_care",
                        "A form asks only for what it needs",
                        "This form asks for "
                        + ", ".join(a.lower() for a in asked)
                        + ". Please check that you need it, "
                        "that the notice next to the form says why, and that answering is optional where it can be.",
                        page=p["url"],
                        component=f"form:{f['id']}",
                        journey="form-notice",
                        confidence="Low",
                    )
            if not self.out["WEB-INV-002"]:
                self.add(
                    "WEB-INV-002",
                    "Not Tested",
                    "asks_for_nothing_that_needs_care",
                    "A form asks only for what it needs",
                    f"No form on {len(self.pages())} inspected page(s) asks for caste, religion, income, pregnancy or "
                    "mental health.",
                    component="forms",
                    confidence="Low",
                    applicability=QUIET,
                )
        if not forms:
            self.add(
                rid,
                "Informational",
                "no_forms",
                "Inventory of forms and field categories",
                f"No personal-data form on {len(self.pages())} inspected page(s)",
                page=self.obs["start"]["url"],
                component="forms",
                applicability="inventory",
            )


_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# A shared inbox: the same words are used for orders, support and everything else
_GENERIC_INBOX = {
    *("support", "help", "helpdesk", "care", "customercare", "customerservice", "customersupport", "cs", "info"),
    *("contact", "contactus", "hello", "service", "services", "feedback", "admin", "enquiry", "enquiries", "query"),
    *("queries", "sales", "team", "mail", "office", "connect", "wecare", "hi"),
}
_PRIVACY_NEAR = re.compile(
    r"privacy|grievance|data protection|\bdpo\b|data principal|personal data|शिकायत|गोपनीयता", re.I
)
_PRIVACY_INBOX = re.compile(r"privacy|dpo|grievance|data.?protection|legal|compliance|nodal|rights", re.I)
_SUPPORT_PAGE = re.compile(r"contact|support|help|faq|customer|care", re.I)
COMPLAINTS_ONLY = (
    "The notice names somebody for complaints. Section 8(9) asks for the Data Protection Officer, if you have one, or a "
    "person who answers questions about personal data"
)
_ERROR_HOSTS = re.compile(r"sentry\.io|sentry-cdn|datadoghq|browser-intake|lr-ingest|logrocket|bugsnag|rollbar", re.I)


def _care_types() -> dict:
    """{type: label} of the types that need extra care (caste, religion, income, pregnancy, mental health)."""
    return {k: v["label"] for k, v in rulepack.load()["pii"]["categories"].items() if v.get("review")}


def passages(text: str) -> dict[str, str]:
    """The sentences of a notice that the checks are about, for a picture of each: {rights, contact, withdraw, data}."""
    e = _Eval({})
    c = e.c
    first = lambda xs: next((x for x in xs if len(x) > 3), "")
    rights = [x for k in ("access", "correction", "erasure") for x in e.right_sentences(k, text)]
    rights += e.find_all(["your rights"], text)
    contact = [e.with_route(e.find_all(c[k], text), text) for k in ("grievance", "dpo_role")]
    write = [
        x
        for x in re.split(r"(?<=[.!?।])\s+|\n+", text or "")
        if re.search(c["request_contact"], x, re.I) and re.search(c["request_intent"], x, re.I) and e.route_near(x, x)
    ]
    out = {
        "data": e.find(c["open_ended_data"], text, regex=True)
        or first(e.find_all(["data we collect", "information we collect", "we collect"], text)),
        "rights": first(rights),
        "withdraw": e.with_route(e.find_all(c["withdrawal"], text), text)[0],
        "contact": first(write) or next((x for x, route in contact if route), ""),
    }
    return {k: v.strip() for k, v in out.items() if v}


def _dedupe(services):
    seen, out = set(), []
    for s in services:
        k = (s["name"], s.get("page"), s.get("phase"))
        if k not in seen:
            seen.add(k)
            out.append(s)
    return out


def summarise(instances: list) -> dict:
    """One summary per rule (WS-08). Informational and Not Applicable never make a pass."""
    req = [i for i in instances if i["outcome"] in PRECEDENCE]
    counts = {
        o: sum(i["outcome"] == o for i in instances) for o in OUTCOMES if any(i["outcome"] == o for i in instances)
    }
    if req:
        outcome = next(o for o in PRECEDENCE if any(i["outcome"] == o for i in req))
    elif any(i["outcome"] == "Excluded" for i in instances):
        outcome = "Excluded"
    elif any(i["outcome"] == "Not Applicable" for i in instances):
        outcome = "Not Applicable"
    elif instances:
        outcome = "Informational"
    else:
        outcome = "Not Tested"
    top = None
    if outcome == "Failed":
        order = ["CRITICAL", "MAJOR", "MINOR", "INFO"]
        top = min((i["severity"] for i in req if i["outcome"] == "Failed"), key=order.index)
    return {"outcome": outcome, "counts": counts, "severity": top}


def evaluate(obs: dict) -> dict:
    """Observations -> {rules: {rid: {summary, instances}}, reviews, counts, run_state}."""
    inst = _Eval(obs).run()
    rules = {rid: {"summary": summarise(xs), "instances": xs} for rid, xs in inst.items()}
    reviews = [i for xs in inst.values() for i in xs if i["outcome"] == "Needs Review"]
    counts = {o: sum(r["summary"]["outcome"] == o for r in rules.values()) for o in OUTCOMES}
    return {"rules": rules, "reviews": reviews, "rule_counts": counts}


def to_engine(result: dict, obs: dict) -> tuple[list, set]:
    """Signals for the DPDP engine: only high-confidence Failed instances. Rules that did not reach Passed or
    Failed are reported as skipped, so the engine never counts them as checked."""
    signals, skipped = [], set()
    for rid, r in result["rules"].items():
        if r["summary"]["outcome"] not in ("Passed", "Failed"):
            skipped.add(rid)
        for i in r["instances"]:
            if i["outcome"] == "Failed":
                signals.append(
                    {
                        "rule_id": rid,
                        "severity": i["severity"],
                        "instance_id": i["instance_id"],
                        "evidence": {
                            "url": i["page"],
                            "component": i["component"],
                            "journey": i["journey"],
                            "snippet": i["observed"][:200],
                            "reason": i["reason"],
                        },
                    }
                )
    return signals, skipped
