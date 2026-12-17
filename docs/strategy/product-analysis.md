# DPDP Guard: product analysis and context pack

Purpose: use this file to decide what DPDP Guard becomes. It is also the brief for anyone, human or AI agent, who joins the work. Status: **draft for discussion**. Nothing in it is built yet unless it says so.

---

## 1. Context: what exists today (v1.3)

| Area | State |
|---|---|
| Law base | DPDP Act 2023 and DPDP Rules 2025 (G.S.R. 846(E), 13 Nov 2025). Both PDFs are in `rulepack/legal/`. Commencement dates: Rule 4 (Consent Managers) from 13 Nov 2026; most duties from 13 May 2027. |
| Obligation register | 52 duties in `rulepack/obligations.yaml`, each with the gazette quote and its section or rule. **25 can be checked automatically; 27 need manual evidence.** No lawyer has reviewed the breakdown yet. |
| Rules | 41 rules in `rulepack/rules.yaml`. Each rule links to duties, has a severity, a reason and a fix. Keyword lists are in `dictionaries/*.yaml`. |
| Website scan | Playwright crawls up to 10 pages. It checks the consent banner (accept and reject), trackers that load before consent, the privacy notice contents, grievance and DPO contact details, and the notice language. |
| Code scan | It clones the repo and finds personal data by field name and by validated value (Aadhaar checksum, PAN, card numbers, Indian mobile numbers). It runs Gitleaks for secrets and checks code patterns for logging, retention, encryption and children's data. |
| Output | Score, risk band, a tabbed report per persona, a page per duty with the law quote and code links, PDF/JSON/SARIF exports, a CLI with `--fail-on`, and a GitHub Action. |
| Missing | Database scanning (planned as a core feature), AI, policy and document review, evidence collection for the 27 manual duties, workflows such as rights requests and breach handling, and hosting. |
| Personas | DPO, engineering lead, developer, website owner. |

**Honest assessment:** today it is a good *technical checker*. It is not yet something a customer can rely on to say "we are covered". Of the 52 duties, 27 are left to manual evidence and the product gives no help with them. That is the gap this document addresses.

---

## 2. What the buyer is really paying for: assurance

A compliance buyer (DPO, CFO, founder) is not buying scans. They are buying the ability to **say with confidence, and prove to the Data Protection Board, an auditor or a client, that every duty is handled**.

Assurance needs five things. A scanner alone gives only the first two.

1. **Coverage:** every one of the 52 duties is addressed. None is silently skipped.
2. **Evidence:** each "compliant" has proof attached (a scan result, a document, a log, a screenshot) and a date.
3. **Traceability:** the chain runs law clause → duty → check → evidence → owner.
4. **Currency:** it stays true over time through continuous re-scans and alerts when something changes. A one-off audit does not do this.
5. **Accountability:** the method is reviewed by a qualified lawyer, and each claim says who signed it off.

> **USP proposal:** *"Every DPDP duty is covered, proved and kept current, with the law quoted next to each item."* A DPO should be able to hand our report to the Board or to a client's audit team as is.

---

## 3. "Why not just ask ChatGPT or Claude whether I am DPDP compliant?"

This is the most important question. A general AI agent today can:
- explain the law, draft a privacy notice, fill in a questionnaire, and read a policy you paste in.

It **cannot** do the following, and this is where we win:

| Gap in "just ask an AI" | What DPDP Guard does instead |
|---|---|
| It only knows what you tell it. A questionnaire answers "yes we have consent" even when a tracker fires first. | **Looks at reality:** it scans the live website, the code and the database. The answer comes from evidence, not self-declaration. |
| Answers are not repeatable. Ask twice and you get two different answers. | **Deterministic rules** give the same input the same result, which can be audited. AI is used only where judgement is needed, and its output is quoted and checked. |
| It can invent or misquote sections of the law. | Every finding cites the **gazette text** we hold locally, with a page link. |
| It cannot connect safely to your database or private repo. | Runs **read-only, inside the customer's network**. Personal data never leaves. |
| It produces a chat, not a record. | Produces a **signed, dated evidence pack**, history, a diff against the last scan and owner sign-off. |
| No one stands behind the answer. | **A lawyer reviews the method.** The report states its limits. |
| It does nothing about change. | **Continuous monitoring**: re-scans run in CI or on a schedule and alert on regressions. |

So the line is: **an AI chat gives an opinion; DPDP Guard gives evidence.** We use AI inside the product, under control. We do not replace the product with a chat.

---

## 4. The ClearTax lesson

What ClearTax got right, and how it maps to DPDP:

| ClearTax pattern | DPDP Guard equivalent |
|---|---|
| Pulls your data automatically (Form 16, AIS, bank statements), so you don't type it | Auto-discovery: connect the website, repo, database and cloud, and the product finds the personal data, trackers and forms itself |
| Asks only the few questions it cannot infer, in plain language | A **guided interview** for the 27 manual duties, shortened by what the scans already found ("We found Aadhaar in `users.aadhaar_no`. Why do you collect it?") |
| Shows a running "refund / tax due" figure | A running **coverage meter**: "41 of 52 duties proved, 6 need a document, 5 failing" |
| Drafts the filing for you | **Drafts the missing artefacts**: notice text in the 22 scheduled languages, retention schedule, breach-response plan, DPA clauses, record of processing, all from the scan facts |
| An expert reviews it before filing (assisted plans) | An optional **expert review** by a DPO or lawyer as a paid tier: human assurance on top of automation |
| One click to file | One click to produce the **evidence pack** for the Board, an auditor or a client questionnaire |
| Reminders every year | **Deadline and drift alerts**: commencement dates, retention expiry, re-consent and scan regressions |

People pay because it turns a scary legal task into **a guided path that ends in a finished, defensible output**. That is the experience to copy.

---

## 5. Competitor approaches (December 2026)

| Group | Examples | Approach | Weakness we can exploit |
|---|---|---|---|
| Indian DPDP platforms | Privy (IDfy), Seqrite, Perfios, Sprinto, Redacto, Concur, Consently, KavachOne, Datadefend, Digital Anumati, ComplyDP | Consent manager, data discovery, rights requests, records of processing; mostly workflow and questionnaire | Little proof against the *live* site and code; findings rarely tie to clause text; enterprise sales and pricing |
| **Name clash** | **BharatLaw AI "DPDPGuard.ai"** (launched 2026) | AI legal-assist platform | **Our name "DPDP Guard" collides. We must rename before launch.** |
| AI gap-assessment tools | DPDP Compass (questionnaire → Claude-generated gap report), VISHWAAS AI (Cross Identity), ComplyDP | Questionnaire plus LLM report | Self-declared input; not repeatable; no scanning |
| Global privacy platforms | BigID, Securiti, OneTrust | Deep database discovery, DPIAs, workflows | Expensive (₹15 lakh+ a year), heavy to set up, generic rather than India-first |
| Global GRC (SOC 2 style) | Vanta, Drata | Continuous control monitoring through integrations, AI questionnaires | **No native DPDP framework** found in our search; that market is open |
| Website scanners | ztrust DPDP scanner, Consently, ComplyZero | External site scan plus score | Website only |
| Code and data open source | Privado (code data flow), piicatcher (databases), Presidio (text PII), Fides (data labels) | Building blocks | None is DPDP-mapped or end-to-end |

**Market gap:** nobody combines **real evidence from code, website, database and cloud**, **all 52 duties with clause text**, **AI-guided closure of the manual duties**, and **continuous monitoring** at a price Indian SMEs and mid-market companies can pay. Vanta did this for SOC 2. Nobody has done it for DPDP.

---

## 6. Covering all 52 duties end to end

Today: 25 automatic and 27 manual. Target: **no duty left as "manual, no help"**. Each duty gets one or more of these methods:

| Method | What it covers | Examples |
|---|---|---|
| **Scan (deterministic)** | Facts visible in systems | Trackers before consent, notice contents, personal data in code and logs, encryption, retention code |
| **Database scan** *(core, new)* | What data is actually held | Aadhaar or PAN columns (validated), unencrypted sensitive columns, rows past the retention period, children's records without guardian consent, over-collection |
| **Integration** | Settings in SaaS and cloud | Cloud encryption and access logs (AWS/GCP/Azure), identity provider MFA, backup retention |
| **AI document review** | Policies, contracts, notices | Is the processor contract compliant with s.8(2)? Does the notice cover every item in Rule 3? The AI must **quote the sentence it relied on** |
| **Guided interview plus generated artefact** | Purely organisational duties | Breach plan, DPO appointment, grievance SLA, Significant Data Fiduciary DPIA and audit |
| **Workflow (operate)** | Ongoing duties | Rights requests (access, correction, erasure, nomination), the 90-day grievance clock, 72-hour breach report, erasure after the purpose ends |
| **Attestation** | Whatever cannot be proved by a system | A named owner signs, with a date and a re-confirmation reminder |

Status per duty becomes: **Proved (system) · Proved (document) · Attested · Failing · Not applicable (with reason)**. A duty is never just "manual".

---

## 7. Database scanning (core feature): first design thoughts

- **Connect:** Postgres and MySQL first, then SQL Server, Oracle and MongoDB, then warehouses (BigQuery, Snowflake). Use a read-only user. Credentials stay in the customer's vault and are never stored by us.
- **Find:** read the schema (table and column names, types and comments). **Sample** N rows per column (configurable, default 100), validate the values with our Indian validators, and add Presidio NER for names and addresses in free text.
- **Judge against duties** (this is what sets us apart from BigID and the like):
  - Sensitive identifiers stored in clear text fail S1 (reasonable security safeguards).
  - Full Aadhaar where the last 4 digits would do fails the purpose-limitation and minimisation duties.
  - Data older than the declared retention period, or dormant users past Rule 8's limit, fail the erasure duty.
  - Records of under-18s without a guardian-consent link fail the children's duty (s.9).
  - Personal data with no matching consent or purpose record fails the lawful-basis duty.
- **Link:** match each column to the code fields that write it and to the website forms that collect it. This builds an automatic **data map / record of processing**.
- **Privacy:** output only counts and masked examples; raw values are never stored. Run as an agent inside the customer's network.
- Reuse: piicatcher (column scanning), Presidio (NER), our validators. Check licences first.

---

## 8. Where AI goes (and where it must not)

| Use AI for | Do not use AI for |
|---|---|
| Reading policies and contracts and pointing to the clause | The pass/fail decision on scanned facts (keep it deterministic) |
| Writing the guided interview questions from scan facts | Inventing law. Every legal reference comes from our gazette store |
| Drafting notices, plans and contract clauses | Sending customer personal data to an external model (redact, or use an on-premises model) |
| Explaining a finding in plain words per persona | Final sign-off. A human always owns that |
| A chat assistant **grounded on this customer's own evidence** ("Why is S1 failing?") | |
| Classifying unclear columns and free text | |

AI rules: always show the source text it used, give a confidence level, have a human accept each result, and log every prompt and response for audit.

---

## 9. Proposed product shape

1. **Connect:** website, repos, databases, cloud, documents.
2. **Discover:** automatic scans build the data map.
3. **Assess:** 52 duties, each with a status and proof.
4. **Close gaps:** AI-guided interview, generated artefacts, fix suggestions in pull requests.
5. **Operate:** rights requests, grievances, breach clock, consent records (or integrate with a registered Consent Manager).
6. **Prove:** evidence pack, Board-ready report, client questionnaire answers.
7. **Monitor:** CI and scheduled re-scans, drift alerts, deadline reminders.

Possible tiers: Free (website scan), Team (code + website + database in CI), Business (all duties + AI + workflows), Assured (+ expert review sign-off).

---

## 10. Risks

- **Liability:** never claim "you are compliant". Say "evidence shows X of 52 duties met", with a disclaimer and a lawyer-reviewed method.
- **Name clash** with DPDPGuard.ai: rename.
- **Trust in AI:** keep AI out of pass/fail decisions and require a quote and human acceptance.
- **Database access:** security teams resist it, so offer an on-premises agent, read-only access and masking.
- **Consent Manager registration** needs an Indian company with ₹2 crore net worth, so integrate with Consent Managers rather than becoming one at first.
- Competitors with funding (Privy, Sprinto, Securiti) are moving fast, so focus on evidence plus developer workflow and an SME price.

---

## 11. Open questions for the product owner

1. Target customer first: SMEs and startups, mid-market, or enterprise? (This changes price, setup and sales.)
2. Hosted SaaS, self-hosted, or both? Can customers' databases be reached only through an on-premises agent?
3. Which AI model or provider is allowed for customer data, and is an on-premises model required?
4. Are workflows (rights requests, breach, grievance) in scope, or do we integrate with others?
5. Will we offer the human expert review tier (partner law firm)?
6. New product name?
7. The AI tool repository you will share: is it to be **reused** (its engine) or **studied** (its approach)?

---

## 12. Next research (in progress)

- [ ] Study the AI tool repository the product owner will attach: its architecture, prompts, grounding and how it differs from our approach.
- [ ] Hands-on trial of ztrust, Consently, Privado open source, and DPDP Compass on our demo targets.
- [ ] Check the piicatcher and Presidio licences and their India recognisers.
- [ ] Check DPDPGuard.ai's scope and the trademark situation.
- [ ] Map each of the 52 duties to the method(s) in §6 (a draft table to go into `obligations.yaml` as `methods:`).

## Sources
- Competitor and market: itvoice.in (Top 7 Indian DPDP tools 2026); redacto.ai/blogs/dpdpa-compliance-tools; qverlabs.com; datadefend.in; sprinto.com/frameworks/dpdp; community.vanta.com (DPDP not supported); cbinsights.com/company/drata.
- AI tools: ai.icai.org/usecases_details.php?id=304 (DPDP Compass); cxotoday.com (BharatLaw AI launches DPDPGuard.ai); briefglance.com (Cross Identity VISHWAAS); oneindia.com (ComplyDP).
- Database and open source: github.com/tokern/piicatcher; microsoft.github.io/presidio; privado.ai (open source launch); ethyca.com/developer-hub.
- Website scanners: ztrust-dpdp-scanner.onrender.com; Consently; tribuneindia.com (96% of sites study).
- Consent manager threshold: india-briefing.com.
