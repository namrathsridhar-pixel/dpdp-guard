# DPDP Guard: brief for the AI review tool

**Read this whole file first.** It is the only context you need. Your output is three things:
1. An honest understanding of your own approach compared with ours.
2. **Corrections** to what DPDP Guard has built so far.
3. A **new sequenced roadmap**, including your decision on how the law should be modelled (Part C).

Rules for you:
- Cite file paths or links for every claim.
- Keep "observed in code" separate from "claimed in a README".
- Keep facts separate from opinion.
- Never send secrets or personal data anywhere.
- Put conclusions first.

Contents:
- **Part A:** product context, USP, competitors and direction.
- **Part B:** questions about your own approach.
- **Part C:** decide the obligation model.
- **Part D:** corrections and the roadmap you must produce.
- **Part E:** output format.

---

# Part A: Product context and analysis

Our current state and thinking. Challenge any of it.

---

## A.1. Context: what exists today (v1.3)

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

## A.2. What the buyer is really paying for: assurance

A compliance buyer (DPO, CFO, founder) is not buying scans. They are buying the ability to **say with confidence, and prove to the Data Protection Board, an auditor or a client, that every duty is handled**.

Assurance needs five things. A scanner alone gives only the first two.

1. **Coverage:** every one of the 52 duties is addressed. None is silently skipped.
2. **Evidence:** each "compliant" has proof attached (a scan result, a document, a log, a screenshot) and a date.
3. **Traceability:** the chain runs law clause → duty → check → evidence → owner.
4. **Currency:** it stays true over time through continuous re-scans and alerts when something changes. A one-off audit does not do this.
5. **Accountability:** the method is reviewed by a qualified lawyer, and each claim says who signed it off.

> **USP proposal:** *"Every DPDP duty is covered, proved and kept current, with the law quoted next to each item."* A DPO should be able to hand our report to the Board or to a client's audit team as is.

---

## A.3. "Why not just ask ChatGPT or Claude whether I am DPDP compliant?"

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

## A.4. The ClearTax lesson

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

## A.5. Competitor approaches (December 2026)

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

## A.6. Covering all 52 duties end to end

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

## A.7. Database scanning (core feature): first design thoughts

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

## A.8. Where AI goes (and where it must not)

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

## A.9. Proposed product shape

1. **Connect:** website, repos, databases, cloud, documents.
2. **Discover:** automatic scans build the data map.
3. **Assess:** 52 duties, each with a status and proof.
4. **Close gaps:** AI-guided interview, generated artefacts, fix suggestions in pull requests.
5. **Operate:** rights requests, grievances, breach clock, consent records (or integrate with a registered Consent Manager).
6. **Prove:** evidence pack, Board-ready report, client questionnaire answers.
7. **Monitor:** CI and scheduled re-scans, drift alerts, deadline reminders.

Possible tiers: Free (website scan), Team (code + website + database in CI), Business (all duties + AI + workflows), Assured (+ expert review sign-off).

---

## A.10. Risks

- **Liability:** never claim "you are compliant". Say "evidence shows X of 52 duties met", with a disclaimer and a lawyer-reviewed method.
- **Name clash** with DPDPGuard.ai: rename.
- **Trust in AI:** keep AI out of pass/fail decisions and require a quote and human acceptance.
- **Database access:** security teams resist it, so offer an on-premises agent, read-only access and masking.
- **Consent Manager registration** needs an Indian company with ₹2 crore net worth, so integrate with Consent Managers rather than becoming one at first.
- Competitors with funding (Privy, Sprinto, Securiti) are moving fast, so focus on evidence plus developer workflow and an SME price.

---

## A.11. Open questions for the product owner

1. Target customer first: SMEs and startups, mid-market, or enterprise? (This changes price, setup and sales.)
2. Hosted SaaS, self-hosted, or both? Can customers' databases be reached only through an on-premises agent?
3. Which AI model or provider is allowed for customer data, and is an on-premises model required?
4. Are workflows (rights requests, breach, grievance) in scope, or do we integrate with others?
5. Will we offer the human expert review tier (partner law firm)?
6. New product name?
7. The AI tool repository you will share: is it to be **reused** (its engine) or **studied** (its approach)?

---

## A.12. Next research (in progress)

- [ ] This review (you).
- [ ] Hands-on trial of ztrust, Consently, Privado open source, and DPDP Compass on our demo targets.
- [ ] Check the piicatcher and Presidio licences and their India recognisers.
- [ ] Check DPDPGuard.ai's scope and the trademark situation.
- [ ] Map each of the 52 duties to the method(s) in A.6 (a draft table to go into `obligations.yaml` as `methods:`).

## A.13. Sources
- Competitor and market: itvoice.in (Top 7 Indian DPDP tools 2026); redacto.ai/blogs/dpdpa-compliance-tools; qverlabs.com; datadefend.in; sprinto.com/frameworks/dpdp; community.vanta.com (DPDP not supported); cbinsights.com/company/drata.
- AI tools: ai.icai.org/usecases_details.php?id=304 (DPDP Compass); cxotoday.com (BharatLaw AI launches DPDPGuard.ai); briefglance.com (Cross Identity VISHWAAS); oneindia.com (ComplyDP).
- Database and open source: github.com/tokern/piicatcher; microsoft.github.io/presidio; privado.ai (open source launch); ethyca.com/developer-hub.
- Website scanners: ztrust-dpdp-scanner.onrender.com; Consently; tribuneindia.com (96% of sites study).
- Consent manager threshold: india-briefing.com.

---

# Part B: Describe your own approach (facts only, with file paths)

Answer these about **your own** tool, so the comparison with ours is grounded.

1. **Problem and user:** Who is it for, and what result does the user get?
2. **Input:** Does it work from a questionnaire, uploaded documents, live scans or integrations? Which of its inputs are self-declared and which are observed?
3. **Architecture:** What are the main modules? How does data flow from input to output?
4. **AI usage:**
   - Which model or provider does it use?
   - What are its prompts? Point to the prompt files.
   - How is the AI grounded? Look for retrieval over the law text, citations and fixed templates.
   - Does the AI decide pass/fail, or only explain and draft?
   - How does it limit hallucinated sections of the law?
5. **Law coverage:**
   - How does it break down the Act and Rules?
   - How many duties does it have?
   - Does it quote the gazette text, and does it cover the Rules 2025 dates?
6. **Repeatability:** Does the same input give the same output? Is there an audit log of prompts and answers?
7. **Data safety:**
   - Does customer personal data go to an external model?
   - Is there redaction or an on-premises option?
   - How are secrets handled?
8. **Output:** What does the report look like, and what is the evidence format? Can someone other than the user verify it?
9. **Workflows:** Does it handle rights requests, grievances, breaches or consent records, or only assess?
10. **Quality:** What do its tests, licence, dependencies, maturity and known gaps look like?

---

# Part C: Is the 52-obligation approach right? (you decide)

Today's model has 52 "obligations". They are our own breakdown of the Act and Rules, in 12 themes: Notice, Consent, Legitimate uses, General, Security, Breach, Retention, DPO and grievance, Children, Principal rights, Significant Data Fiduciary, Cross-border. Each obligation has a section or rule reference, the gazette quote and a check type (`website`, `code`, `code+website`, `manual`). Rules link to obligations, and the score is weighted by obligation. **No lawyer has reviewed this breakdown yet.**

**Your task:**
1. Judge whether a flat list of 52 duties is the best model for **assurance**. Consider these alternatives, or a mix of them:
   - **Clause-by-clause:** every section and sub-rule is a line item, with nothing interpreted.
   - **Control framework:** like ISO 27701 or SOC 2. Controls map to clauses, one control can cover several clauses, and controls are evidence-friendly.
   - **Data lifecycle:** collect, use, store, share, erase, breach. Easy for engineers to follow.
   - **Applicability-driven:** questions first (Are you a Significant Data Fiduciary? Do you process children's data? Do you use processors? Do you transfer data abroad?), then only the duties that apply.
   - **Risk-weighted:** ordered by penalty in the Schedule (for example ₹250 crore for security safeguards) and by likelihood.
   - **Persona or role views:** one model, shown differently to the DPO, engineering and the website owner.
2. Check our 52: what is missing, double-counted, wrongly split, wrongly referenced, or wrongly marked as automatic or manual?
3. Recommend the model, with reasons, and show how it maps from the current 52. **Keep the IDs stable or provide a migration table**, because rules, reports and tests depend on them.
4. Say how the chosen model supports the per-duty statuses: Proved (system), Proved (document), Attested, Failing, Not applicable (with reason).

## Current 52 obligations

| ID | Theme | Summary | Reference | Check |
|---|---|---|---|---|
| N1 | Notice | Give a notice at or before requesting consent | s.5(1) | website |
| N2 | Notice | Itemised description of personal data and specified purpose | s.5(1)(i), Rule 3(b) | website |
| N3 | Notice | Manner of withdrawing consent | s.5(1)(ii), Rule 3(c)(i) | website |
| N4 | Notice | Manner of exercising data principal rights and grievance redressal | s.5(1)(ii), Rule 3(c)(ii) | website |
| N5 | Notice | Manner of complaining to the Data Protection Board | s.5(1)(iii), Rule 3(c)(iii) | website |
| N6 | Notice | Notice available in English or any Eighth Schedule language | s.5(3) | website |
| N7 | Notice | Notice is standalone, clear and understandable independently | Rule 3(a) | website |
| N8 | Notice | Notice to principals whose consent was given before the Act | s.5(2)(a) | manual |
| C1 | Consent | Consent is free, specific, informed, unconditional, unambiguous, by clear affirmative action | s.6(1) | website |
| C2 | Consent | Consent limited to personal data necessary for the purpose | s.6(1) | manual |
| C3 | Consent | Withdrawal of consent as easy as giving it | s.6(4) | code+website |
| C4 | Consent | Stop processing (and cause processors to stop) after withdrawal | s.6(6) | manual |
| C5 | Consent | Consent request in clear and plain language, in English or an Eighth Schedule language, with contact details | s.6(3) | website |
| C6 | Consent | Support consent managers where used | s.6(7)-(9), Rule 4 | manual |
| C7 | Consent | Be able to prove notice and consent (consent records) | s.6(10) | code |
| L1 | Legitimate uses | Processing without consent only for specified legitimate uses | s.7 | manual |
| G1 | Accountability | Fiduciary responsible for processing incl. by processors | s.8(1) | manual |
| G2 | Accountability | Engage processors only under a valid contract | s.8(2) | manual |
| G3 | Accountability | Ensure completeness, accuracy and consistency where data used for decisions or disclosed | s.8(3) | manual |
| G4 | Accountability | Implement appropriate technical and organisational measures | s.8(4) | manual |
| S1 | Security safeguards | Encryption, obfuscation, masking or virtual tokens for personal data | s.8(5), Rule 6(1)(a) | code |
| S2 | Security safeguards | Access control over computer resources | s.8(5), Rule 6(1)(b) | code+website |
| S3 | Security safeguards | Logs, monitoring and review to detect unauthorised access | s.8(5), Rule 6(1)(c) | code |
| S4 | Security safeguards | Measures for continued processing (backups etc.) | s.8(5), Rule 6(1)(d) | manual |
| S5 | Security safeguards | Retain logs and personal data for detection/investigation for one year | Rule 6(1)(e) | code |
| S6 | Security safeguards | Safeguards provided for in contracts with processors | Rule 6(1)(f) | manual |
| S7 | Security safeguards | Technical and organisational measures to observe safeguards | Rule 6(1)(g) | manual |
| B1 | Breach notification | Intimate each affected data principal without delay | s.8(6), Rule 7(1) | manual |
| B2 | Breach notification | Intimate the Board without delay | s.8(6), Rule 7(2)(a) | manual |
| B3 | Breach notification | Detailed report to the Board within 72 hours | Rule 7(2)(b) | manual |
| R1 | Retention & erasure | Erase personal data on withdrawal / when purpose served, and cause processors to erase | s.8(7) | code |
| R2 | Retention & erasure | Erase after prescribed period of inactivity for specified classes | s.8(8), Rule 8, Third Schedule | manual |
| R3 | Retention & erasure | Inform principal at least 48 hours before erasure | Rule 8(2) | manual |
| R4 | Retention & erasure | Retain processing logs for at least one year | Rule 8(3) | code |
| D1 | Contact & grievance | Publish business contact of DPO / person who answers questions, and include it in every rights response | s.8(9), Rule 9 | website |
| D2 | Contact & grievance | Establish an effective grievance redressal mechanism | s.8(10), s.13 | code+website |
| K1 | Children & guardians | Verifiable parental consent before processing a child's data | s.9(1), Rule 10 | code |
| K2 | Children & guardians | Lawful guardian consent for persons with disability | s.9(1), Rule 11 | manual |
| K3 | Children & guardians | No processing likely to cause detrimental effect on a child | s.9(2) | manual |
| K4 | Children & guardians | No tracking, behavioural monitoring or targeted advertising of children | s.9(3) | code |
| P1 | Data principal rights | Right to access summary of personal data and processing | s.11 | code+website |
| P2 | Data principal rights | Right to correction, completion, updating and erasure | s.12 | code+website |
| P3 | Data principal rights | Respond to grievances within prescribed period (max 90 days) | s.13, Rule 14(3) | manual |
| P4 | Data principal rights | Right to nominate | s.14 | code+website |
| P5 | Data principal rights | Publish the means to exercise rights on website/app | Rule 14(1)(a)-(b) | website |
| F1 | Significant Data Fiduciary | Appoint a DPO based in India | s.10(2)(a) | manual |
| F2 | Significant Data Fiduciary | Appoint an independent data auditor | s.10(2)(b) | manual |
| F3 | Significant Data Fiduciary | Data Protection Impact Assessment once every 12 months | s.10(2)(c)(i), Rule 13(1) | manual |
| F4 | Significant Data Fiduciary | Annual audit and report of significant observations to the Board | s.10(2)(c)(ii), Rule 13(2) | manual |
| F5 | Significant Data Fiduciary | Due diligence on algorithmic software | Rule 13(3) | manual |
| F6 | Significant Data Fiduciary | Localise specified personal data as directed | Rule 13(4) | manual |
| X1 | Cross-border transfer | No transfer to countries restricted by Central Government notification | s.16, Rule 15 | manual |

---

# Part D: Corrections and new roadmap

## D1. Corrections to DPDP Guard

For each item, give one verdict: **your approach is better / ours is better / same / different trade-off**. Give a reason and file references on both sides.

1. **Obligation register:**
   - Did they find duties we missed?
   - Did we split or merge any wrongly?
   - Do they have different section references?
   - Run this check against our `rulepack/obligations.yaml` (52 duties).
2. **Rules:** For each of our 41 rules in `rulepack/rules.yaml`, check:
   - Is it a false positive or a false negative?
   - Is the severity wrong?
   - Is it linked to the wrong duty?
   - Is there a better detection method?
3. **Manual duties (27):** Do they turn any of these into automatic checks, AI-assisted checks or guided ones? How?
4. **Scoring and risk:** Is their scoring more defensible or easier to explain than ours?
5. **Report:** Which ideas would make our report clearer for the DPO, the engineering lead, the developer and the website owner?
6. **Wording and claims:** Do we say anything that sounds like "you are compliant" or is legally risky? How do they word their disclaimers?
7. **Architecture:** Is there anything we should change now? For example the rule pack format, the engine, storage or plug-in points for AI.
8. **Mistakes to avoid:** What did they do badly that we should not copy?

Output: a numbered list of **corrections to make now**. For each one, give the files to change and its effort (S/M/L).

---

## D2. New roadmap

Using Parts 1 and 2 and the product analysis:

1. **Reuse:**
   - Which components or prompts can we reuse, and is the licence compatible?
   - What should we only learn from rather than reuse?
2. **Positioning:** After seeing their tool, is our USP still true: evidence over opinion, all 52 duties, continuous checking? If not, how should it be sharpened?
3. **AI plan:**
   - Where AI goes in our product: document review, guided interview, drafting, a grounded assistant, classifying database columns.
   - The guardrails it needs: quoted source, confidence score, human acceptance, audit log, no personal data sent out.
4. **Database scanning (core):** Does the other tool do anything here? What should our first version be?
5. **Sequenced roadmap**, in the format of `specs/03-tasks.md`: steps in order, each with **Ask first / Do / Done when**. Cover:
   - corrections (Part 2) first;
   - then database scanning;
   - then the AI guided interview and document review for the manual duties;
   - then evidence pack and continuous monitoring;
   - then workflows (rights requests, grievances, breaches);
   - then pricing tiers and hosting.
6. **Decisions needed from the product owner:** list them as questions with options.

---

# Part E: Output format and rules
- Every claim needs a file path from either repo, or a source link.
- Keep the two separate:
  - "observed in their code" versus "their README claims";
  - facts versus our opinion.
- Never paste secrets or customer data from either repo.
- Keep it lean. Specs are read by agents, so put conclusions first and details after.

Deliver one markdown file containing:
1. A summary of no more than 10 lines.
2. Part B answers.
3. The Part C decision with a mapping or migration table.
4. A numbered list of corrections, each with files and effort (S/M/L).
5. The sequenced roadmap (Ask first / Do / Done when).
6. Decisions for the product owner, each with options.
