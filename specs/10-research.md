# 10 · Market research for DPDP Guard v2

> **Status:** Implemented · **Created:** 2026-12-20 · **Last updated:** 2026-12-20  
> Research input to 11-plan.md; findings were applied in product v2.  
> Written before v3: where it mentions a score, grade or the Overview page, see 12-v5.md for what is shown today.

Status: research for `09-product-v2-brief.md` §2–§3, December 2026. The sources are public product pages,
documentation and independent write-ups, listed at the end. Most comparison material comes from the vendors
themselves, so treat each claim as "the vendor says". Wherever no price is published, the pricing column says so.
Nothing here was copied into the product: no third-party rules, lists or text.

## 1. What each tool does

### 1.1 India / DPDP-specific

| Tool | Detects / does | How it scores | Evidence | UX strength | Pricing model |
|---|---|---|---|---|---|
| **Privy (IDfy)** | Consent governance (CMP), rights requests, breach workflow, data discovery with 200+ connectors and lineage, DPIA, vendor risk, audit evidence | Readiness and assessment progress; no published scoring model | Audit evidence repository, consent logs | One suite covering consent, rights, discovery and breach; India-first; presents itself as a winner of the MeitY "Code for Consent" challenge | Quote-based; one third-party estimate is about ₹2–5 lakh a year |
| **Redacto** | Consent, data lifecycle "collection to deletion", governance for BFSI and health; partnered with AuthBridge (2026) | Not published | Consent records | Sector packaging | Quote-based |
| **Consentin (Leegality)**, **Digio**, **Concur** | Consent capture and consent-manager style flows, built on e-sign and KYC roots | None | Signed consent artefacts | Strong signing and identity flows | Per-transaction or quote |
| **Tsaaro**, **Arrka** | Consulting-led assessments, with tooling around gap assessments and DPIAs | Assessment questionnaires | Documents | Advisory relationship | Per project (one estimate is ₹3–10 lakh) |
| **Securiti (DPDP)** | Sensitive-data discovery and classification across clouds and SaaS, DSR automation, consent preferences, breach management; tracks revoked consent to stop further processing | Risk scores per data asset | Asset-level metadata | Very broad connector catalogue | Enterprise quote |
| **OneTrust (DPDPA)** | DPDP templates, consent across channels, DSAR (including grievance), data mapping automation; Deloitte India alliance | Assessment-based maturity | Assessments, records of processing | Governance depth and templates | Enterprise quote, modular |
| **Seqrite, Perfios DPDP suite, Complynz, Protecto** | Discovery plus consent bundles (Protecto: masking and tokenisation) | Varies | Varies | Local support | Quote |
| **Government guidance** | The Rules were notified on 13–14 Nov 2025. The Board applied immediately; consent managers from 13 Nov 2026; most duties from 13 May 2027. Rule 7: a detailed breach report within 72 hours. DSCI publishes FAQs; MeitY publishes an explanatory note | — | — | — | Free |

**Finding:** the Indian tools are workflow systems (consent, rights requests, assessments). None of them **observes**
a live website's consent behaviour, reads source code, or samples a database against the DPDP Rules with
clause-level citations.

### 1.2 Privacy and data discovery

| Tool | Detects | Scoring | Evidence | UX | Pricing |
|---|---|---|---|---|---|
| **OneTrust** | Data mapping, assessments, cookie scanning, DSAR | Maturity and risk | Inventory records | Breadth of templates | Modular enterprise |
| **Securiti** | Discovery and classification (structured and unstructured), DSR, consent | Asset risk | Metadata, lineage | Data graph | Enterprise |
| **BigID** | ML classification, "smart sampling" and metadata-only pre-scans, identity correlation | Risk per asset | Classified columns | Correlation finds the person behind the data | Enterprise |
| **Transcend / DataGrail / Ketch** | DSR automation, consent, data mapping (DataGrail survey-based mapping; Transcend through API integrations) | None or simple | Request audit logs | Integrations marketplace | Subscription |
| **Osano / TrustArc** | Cookie consent (Osano); assessments and website discovery (TrustArc) | Assessment scores | Assessments | Lightweight setup | Subscription |
| **Collibra Privacy, Microsoft Purview** | Catalogue plus classifiers; Purview strongest in Microsoft estates | Sensitivity labels | Labels | Built into the catalogue | Per asset or consumption |
| **Google Cloud SDP, AWS Macie** | Managed classifiers, profiling BigQuery, Cloud Storage or S3 | Sensitivity score | Findings with sample offsets | Built into the cloud | Per GB profiled (secondary source: $0.03/GB) |

**Finding:** discovery tools classify data, but they do not judge it against the law. They report *where*
personal data is, not *which DPDP duty it breaks*, and they do not use the Rules 2025 vocabulary. Sampling is
their accepted design: BigID offers metadata-only scans and smart sampling, which matches our four passes.

### 1.3 Website and cookie scanning

| Tool | Detects | Scoring | Evidence | UX | Pricing |
|---|---|---|---|---|---|
| **Cookiebot** | Monthly crawl; sorts cookies into necessary, preferences, statistics and marketing from a library of 13,000+ known items; unclassified items flagged | None (inventory) | Cookie declaration | Auto-generated cookie policy | Per domain, by page count |
| **CookieYes** | Cookie scan, banner, Consent Mode v2 | None | Cookie list | Easy setup | By monthly page views; free tier up to 5,000 |
| **Usercentrics** | CMP plus scanner, Consent Mode, TCF | None | Cookie list | Enterprise CMP | Tiered, with a sales-led top tier |
| **Blacklight (The Markup)** | Headless browser visit: third-party cookies, ad trackers, Facebook pixel, Google Analytics remarketing, session recording, key logging, canvas fingerprinting | Counts compared with "the average site" | Plain-language findings with the observed domains | Instant, understandable result | Free (journalism) |
| **webXray** | Research crawler that attributes third-party requests to companies | None | Domain ownership | Research | Open source |

**Finding:** consent tools sell a banner and catalogue cookies, but none of them **tests whether the banner works**.
They do not check whether trackers fire before a choice, or after reject or withdrawal. Blacklight shows that
behaviour-based checks are understood and trusted by non-experts. Tracker lists such as DuckDuckGo Tracker Radar
and Disconnect are licensed **non-commercially** (CC BY-NC-SA / NC-ND). We must not bundle them, so we maintain our
own tracker database from first-hand observation.

### 1.4 Code scanning

| Tool | Detects | Scoring | Evidence | UX | Pricing |
|---|---|---|---|---|---|
| **SonarQube** | Bugs, vulnerabilities, code smells, hotspots | A–E ratings: the security rating is the worst open vulnerability (A none, B Minor, C Major, D Critical, E Blocker); a quality gate on **new code** ("clean as you code") | Issue at file:line, with rule docs | Gate first, then drill-down; the new-code focus stops legacy debt blocking teams | Free community edition; paid editions per lines of code |
| **Snyk** | Dependencies, SAST, secrets (with PR checks) | Priority score | Inline PR comments | Developer-first fix advice | Per developer |
| **GitGuardian** | Secrets (500+ detectors), validity checks by HTTP call, history | Incident severity | Incident with commit | Blocking PR check runs | Per developer; free for small teams |
| **Semgrep** | Pattern-based SAST, secrets | Severity | file:line | Rule authoring | Registry rules have a licence restricting commercial SaaS use, **so we will not use them** |
| **Bearer** (Cycode since 2024) | Privacy SAST: data types and data flows to sinks, privacy report | Severity | Data-flow report | Privacy report for DPOs | The open-source CLI remains |
| **Privado** | Personal fields by regex, plus data flows from sources to sinks (logs, third parties, storage); Play Store data-safety report | None (flows) | Data-flow graph | Data map built from code | Open source (copyleft); free for open-source projects |
| **HoundDog.ai** | Deterministic Rust engine: PII inventory with sensitivity, data flows into logs, third parties and AI prompts | Severity | file:line, flows | Pre-commit and CI blocking | Free tier; paid plans reported from about $200 a month |

**Finding:** privacy SAST tools find flows, but they map them to GDPR/CCPA data-safety reports, not to DPDP sections
and Rules. None of them validates Indian identifiers (Verhoeff for Aadhaar, PAN structure).

## 2. Feature matrix (ours against theirs)

✔ = present · ◐ = partial · ✘ = absent. The DPDP Guard column shows v2 after this build. Items marked † were
present on `feat/criteria-report` before it.

| Capability | DPDP Guard | Privy | OneTrust | Securiti | BigID | Cookiebot | Blacklight | SonarQube | Privado / HoundDog |
|---|---|---|---|---|---|---|---|---|---|
| Live consent journeys (before, reject, accept, withdraw, revisit) | ✔† | ✘ | ◐ (scan only) | ◐ | ✘ | ◐ (scan only) | ◐ (one visit) | ✘ | ✘ |
| Tracker classification | ✔ own list | ◐ | ✔ | ✔ | ✘ | ✔ | ✔ | ✘ | ◐ (SDKs) |
| Notice analysis against Rule 3 | ✔† | ◐ templates | ◐ templates | ◐ | ✘ | ✘ | ✘ | ✘ | ✘ |
| Code: personal fields, logs, secrets | ✔† | ✘ | ✘ | ◐ | ✘ | ✘ | ✘ | ◐ | ✔ |
| Code: data flows to sinks | ◐ (Python AST) | ✘ | ✘ | ✘ | ✘ | ✘ | ✘ | ◐ (taint) | ✔ |
| Database sampling with Indian validators | ✔† | ◐ | ◐ | ✔ | ✔ | ✘ | ✘ | ✘ | ✘ |
| Use after consent withdrawn (DB) | ✔ new | ✘ | ✘ | ◐ (blocks flows) | ✘ | ✘ | ✘ | ✘ | ✘ |
| Retention breach vs declared period | ✔ new | ◐ | ◐ | ◐ | ◐ | ✘ | ✘ | ✘ | ✘ |
| Citations to Act section **and** Rule, with Gazette page | ✔† | ◐ | ◐ | ◐ | ✘ | ✘ | ✘ | ✘ | ✘ |
| Declared vs found (register reconciliation) | ✔† + policy | ◐ | ◐ | ◐ | ◐ | ✘ | ✘ | ✘ | ✘ |
| Release gate in CI | ✔† | ✘ | ✘ | ✘ | ✘ | ✘ | ✘ | ✔ | ✔ |
| PR / new-code mode | ✔ new | ✘ | ✘ | ✘ | ✘ | ✘ | ✘ | ✔ | ✔ |
| Published accuracy per rule | ✔ new | ✘ | ✘ | ✘ | ✘ | ✘ | ✘ | ✘ | ✘ |
| Consent / DSR workflow | ✘ (out of scope) | ✔ | ✔ | ✔ | ◐ | ✔ banner | ✘ | ✘ | ✘ |
| Connectors (SaaS, cloud) | ◐ (PG, MySQL, SQLite) | ✔ 200+ | ✔ | ✔ | ✔ | ✘ | ✘ | ✘ | ✘ |
| Runs inside the customer's network, values never leave | ✔ | ◐ | ◐ | ◐ | ◐ | ✘ SaaS | ✘ | ✔ | ✔ |

## 3. Top 15 gaps (before this build)

1. No "use after consent withdrawn" check, which is the missed Academy case (Securiti markets this).
2. No retention-breach check against declared retention periods (Rule 8).
3. No identifier-column check for `employee_code` or enrolment IDs (Rule 14(5) wording).
4. No policy profile for processors, retention schedule, contacts, breach plan or SDF status. Competitors' records
   of processing cover these.
5. No CSV/Excel import of a record of processing, the first thing an OneTrust or Privy migrant asks for.
6. No organisation or product readiness roll-up across website, repo and database (Vanta and Drata show per-framework readiness %).
7. No per-criterion score and trend.
8. No effective-date countdown per obligation.
9. No glossary, and labels were inconsistent ("Gap", "To fix", "pts").
10. A bare "0/100" could appear and looked broken. SonarQube's letter grade never looks like an error.
11. No scheduled rescans or diff since the last scan (Cookiebot rescans monthly; Drata and Vanta test continuously).
12. No owner per source to route findings to.
13. No PR/new-code mode (SonarQube, GitGuardian, Snyk).
14. No public accuracy report per rule.
15. No ready-made demo organisation. Every competitor sells with a seeded demo tenant.

## 4. Five things only DPDP Guard does for DPDP

1. **Tests consent behaviour against the Rules.** It runs real browser journeys (before choice, reject, accept, withdraw, revisit) and
   judges them against s.6(4) and Rule 3(c)(i): withdrawal as easy as giving.
2. **Cites the exact clause.** Every result links to the Act section **and** the Rules 2025 clause, with the verbatim
   quote and the Gazette page, in a versioned, signed rule pack.
3. **Validates Indian identifiers.** Aadhaar Verhoeff, PAN structure, Indian mobile rules and Luhn, used across code and
   database values, with masked evidence only.
4. **Reconciles three sides at once.** What the organisation declares (register and policy), what its website says (the notice), and what
   its code and databases actually hold, including use after withdrawal and retention overruns.
5. **Measures itself in public.** A labelled corpus with precision and recall per rule, shown in the app,
   and a CI release gate built on the same deterministic engine.

## 5. Why not "just ask an LLM" (brief §3)

| Need | LLM chat | DPDP Guard |
|---|---|---|
| See what trackers fire after "Reject" | Cannot run a browser; only reads pasted HTML | Real Chromium journeys, network observed |
| Cover every file and table, the same every run | Samples what fits in context; varies between runs | Deterministic, every in-scope file and table, fingerprinted findings |
| Tell a real Aadhaar from a 12-digit number | Guesses | Verhoeff checksum, PAN structure, Luhn, phone rules |
| Keep values private | Values must be pasted into a prompt | Values never leave the network; masked evidence only |
| Cite the law exactly | Paraphrases, sometimes wrongly | Section, Rule, quote and Gazette page from a versioned pack |
| Compare declared with actual | Has only one side | Register and policy against scan observations |
| History and accountability | None | Trend, diff, reviewer audit trail, CI gate |
| Measured accuracy | Unknown | Published per-rule precision and recall |

An LLM may later draft explanations or notice text. It never decides a result and never receives raw values (§3).

## 6. Design decisions taken from this research

- **Scoring presentation:** keep the 0–100 Compliance score, and add a SonarQube-style letter **grade** derived
  from the same snapshot (A ≥ 90, B ≥ 75, C ≥ 60, D ≥ 40, E < 40). Severe failures cap the grade and the cap is
  always explained ("Capped at C: a critical failure is open"). A director reads the letter; the analyst reads the
  number and the "How this score works" drawer. There is never a bare 0: a 0 is shown as "E · 0 of N points" with its
  reason.
- **Readiness view:** a Drata/Vanta-style readiness percentage per product and per organisation, built from criterion
  status. It is not a new score: it counts criteria Met out of criteria assessed.
- **Trackers:** our own database (`rulepack/dictionaries/trackers.yaml`), with categories (analytics, advertising,
  session recording, social, tag manager, consent, necessary, CDN). Entries are written from first-hand observation
  and vendor documentation. No NC-licensed lists.
- **PR mode:** SonarQube's "new code" idea. `--changed-since <git ref>` limits the scan to changed files, and the gate
  then fails only on new failures.
- **Sampling:** keep the four passes. BigID's metadata-only pre-scan matches our Quick mode.

## Sources

- [Privy by IDfy: DPDP compliance platform comparison](https://www.privybyidfy.com/resources/dpdp-guides/dpdp-compliance-platform-comparison), [Privy solutions](https://www.privybyidfy.com/solutions)
- [Best DPDP compliance platforms 2026 (Progressive)](https://www.progressive.in/best-dpdp-compliance-platform), [ConsentOS buyer's guide](https://consentos.in/learn/dpdp-compliance-software/), [Redacto tools list](https://redacto.ai/blogs/dpdpa-compliance-tools), [Seqrite list](https://www.seqrite.com/blog/top-dpdpa-compliance-platforms-india-2026/)
- [CXOToday: DPDP consent managers](https://cxotoday.com/media-coverage/top-7-dpdp-consent-managers-built-for-indias-privacy-first-enterprise-era/), [AuthBridge and Redacto](https://www.tribuneindia.com/news/business/authbridge-partners-with-redacto-to-solve-consent-governance-for-indias-dpdp-era/)
- [OneTrust India DPDPA](https://www.onetrust.com/solutions/india-dpdpa-compliance/), [Securiti India DPDP](https://securiti.ai/solutions/india-pdpb), [Deloitte India and OneTrust](https://www.deloitte.com/in/en/about/press-room/deloitte-india-and-onetrust-collaborate-to-simplify-privacy-compliance.html)
- [BigID vs Purview](https://home.bigid.com/bigid-vs-purview), [Data discovery tools 2026](https://resources.rework.com/tools/it-management/best-data-discovery-and-classification-tools-2026)
- [Ketch: best data privacy software](https://ketch.com/blog/posts/best-data-privacy-software), [TrustArc vs Transcend](https://trustarc.com/alternative/trustarc-vs-transcend/), [G2 DataGrail vs Transcend](https://www.g2.com/compare/datagrail-vs-transcend)
- [Cookiebot features](https://www.cookiebot.com/en/cookiebot-cmp-features), [CookieYes vs Cookiebot](https://www.cookieyes.com/blog/cookieyes-vs-cookiebot.md), [CookieYes pricing](https://www.cookieyes.com/lp/plans/pricing-gdprcc/)
- [The Markup: how we built Blacklight](https://themarkup.org/blacklight/2020/09/22/how-we-built-a-real-time-privacy-inspector)
- [DuckDuckGo Tracker Radar categories](https://github.com/duckduckgo/tracker-radar/blob/main/docs/CATEGORIES.md), [Disconnect licence](https://disconnect.me/lists/basicfilter)
- [SonarQube clean as you code](https://docs.sonarsource.com/sonarqube-server/10.6/user-guide/clean-as-you-code), [SonarQube quality gates](https://docs.sonarsource.com/sonarqube/latest/user-guide/quality-gates), [Sonar severity and ratings discussion](https://community.sonarsource.com/t/sonarqube-severity-categories/115287)
- [Snyk secrets PR checks](https://docs.snyk.io/scan-fix-and-prevent/prevent/pull-request-checks/secrets-pull-request-checks), [GitGuardian real-time GitHub checks](https://docs.gitguardian.com/internal-monitoring/prevent/detect-secrets-in-real-time-in-github)
- [Privado open source](https://github.com/privado-inc/privado), [Privado docs](https://docs.privado.ai/), [Cycode acquires Bearer](https://cycode.com/blog/cycode-acquires-bearer/), [HoundDog.ai (TechCrunch)](https://techcrunch.com/2024/05/22/hounddog-ai-helps-developers-prevent-personal-information-from-leaking)
- [Drata dashboard overview](https://help.drata.com/en/articles/13259515-dashboard-overview), [Vanta vs Drata](https://www.vanta.com/compare/drata)
- [PIB: DPDP Rules notification](https://static.pib.gov.in/WriteReadData/specificdocs/documents/2025/nov/doc20251117695301.pdf), [Baker Botts: final rules](https://ourtake.bakerbotts.com/post/102lund/india-notifies-final-rules-for-digital-data-protection-act), [DSCI FAQ on the Board](https://www.dsci.in/files/content/documents/2026/faq-on-data-protection-board.pdf), [MeitY explanatory note](https://www.digitalindia.gov.in/announcements/explanatory-note-to-digital-personal-data-protection-rules-2025/)
