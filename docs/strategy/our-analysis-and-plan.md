# DPDP Guard: our own analysis and improvement plan

This is our independent answer to Parts C and D of `DPDP-Guard-brief-for-AI-tool.md`. We will compare it with the other AI tool's answer before deciding anything. Status: **draft, December 2026**.

---

## 1. Conclusions first

1. **Keep the 52-duty register as the legal backbone, but change how it is presented and scored.** Add an applicability layer and a penalty-tier layer, and turn every "manual" duty into a guided route to proof. Do not move to a generic control framework.
2. **The current score can mislead a buyer. This is the biggest correction.** It counts only duties that the scans checked (`engine.py` lines 73–98). A website-only scan can show 100/100 while 27 manual duties and every code duty are unproven. For an assurance product this must change.
3. **The register misses or under-models these duties:**
   - Rule 23: furnish information to the Government, with non-disclosure.
   - Exemptions and applicability: s.17, Rule 12 (children exemptions) and Rule 16 (research).
   - s.6(5): the consequences of withdrawing consent.
   - Consent Manager duties, Rule 4 with the First Schedule. These apply only if the customer uses a Consent Manager.
4. **Order the work by penalty.** The Act's Schedule, checked in our gazette copy:

   | Item | Duty | Maximum penalty |
   |---|---|---|
   | 1 | Security safeguards, s.8(5) | ₹250 crore |
   | 2 | Breach notice, s.8(6) | ₹200 crore |
   | 3 | Children, s.9 | ₹200 crore |
   | 4 | Significant Data Fiduciary duties, s.10 | ₹150 crore |
   | 7 | Everything else | ₹50 crore |

   Database scanning hits item 1 and item 3 directly. That makes it the right core feature.
5. **AI is used to read, ask and draft, never to decide.** Research on legal AI tools found invented citations in 17–33% of answers (Magesh et al. 2024). Guidance from that research is to require a source for every claim and block claims without one. So AI output must quote our stored law text or the customer's document, and a person accepts it.

---

## 2. Part C: obligation model, our decision

**Options compared**

| Model | Assurance | Engineer-friendly | Lawyer-friendly | Verdict |
|---|---|---|---|---|
| Clause by clause (every sub-section) | High | Low (too many items, overlaps) | High | Use as the *trace layer*, not the main view |
| Control framework (ISO 27701 / SCF / NIST crosswalks exist) | Medium (one mapping removed from the law) | Medium | Medium | Offer *mapping exports* later; don't make it the core |
| Data lifecycle (collect → erase) | Medium | High | Low | Use as an *engineering view* |
| Applicability first | High (no false "fail" on duties that don't apply) | High | High | **Adopt** |
| Penalty and risk weighted | High (matches what the Board fines) | Medium | High | **Adopt for ordering and scoring** |
| **Current 52 duties** | Good (each has a quote and a reference) | Good | Good | **Keep as the backbone** |

**Recommended model: 52 duties (kept and extended), with four layers on top.**
1. **Applicability:** 6–8 questions first:
   - Are you or might you be a Significant Data Fiduciary?
   - Do you process children's data?
   - Do you use processors?
   - Do you transfer data abroad?
   - Do you use a Consent Manager?
   - Do you rely on legitimate uses only?
   - Does an exemption apply (s.17, Rules 12 and 16)?

   Duties that do not apply become **Not applicable (reason, who answered)**, not Fail and not "Not checked".
2. **Penalty tier:** each duty gets its Schedule item (1–7). The score and the top fixes are ordered by tier first, then by severity.
3. **Proof method:** each duty lists the methods that can prove it (`methods:` in `obligations.yaml`): scan-web, scan-code, scan-db, integration, document-AI, interview, attestation, workflow.
4. **Views:** the same data shown as the legal view (by section), the engineering view (by lifecycle) and the DPO view (by status and proof).

**IDs:** keep all 52 existing IDs. Add new duties with new IDs, for example `G5` for Rule 23 and `C8` for s.6(5) and the Consent Manager duties. Each new one needs a quote, and counsel must confirm it.

**Status per duty:** Proved (system), Proved (document), Attested, Failing, Not applicable, Not yet proved. "Not yet proved" replaces both "Manual" and "Not checked", and it **counts against coverage**.

---

## 3. Part D1: corrections to the current build

| # | Correction | Why | Files | Effort |
|---|---|---|---|---|
| 1 | **Split "score" into two numbers: Coverage (duties proved ÷ duties applicable) and Health (passing ÷ checked, weighted by penalty tier).** Never show 100 while duties are unproven | Today's score ignores manual and unchecked duties, which misleads a buyer | `engine.py`, `report.html`, PDF, tests | M |
| 2 | Weight by penalty tier as well as rule severity | Matches real exposure: s.8(5) is ₹250 crore, everything else ₹50 crore | `engine.py`, `obligations.yaml` (`schedule_item:`) | S |
| 3 | Add the applicability questions and the "Not applicable" status | Stops false failures, for example children's duties for a B2B app | `obligations.yaml` (`applies_if:`), index form, engine | M |
| 4 | Add the missing duties: Rule 23, s.6(5), Consent Manager use, and the exemptions as applicability | Completeness is the core of assurance | `obligations.yaml`, RECONCILIATION.md | S (plus counsel) |
| 5 | Show the reason for every unproven duty, and the scan scope (pages and files) | The user asked "why some are not checked"; a reviewer must see the scope | engine, scanners, report | M |
| 6 | Rename the product | "DPDPGuard.ai" (BharatLaw AI) already exists | everywhere | S |
| 7 | Wording: never "compliant"; say "X of Y applicable duties proved on <date>" | Liability | templates, README | S |
| 8 | Fix the Tamil-only notice false fail and add phrases in more languages | Accuracy | `website.yaml`, tests | S |
| 9 | A "pass" from absence (no signal found) should state what was searched | Absence of evidence is not proof | report templates | S |

---

## 4. Part D2: roadmap (in order; each step uses Ask first / Do / Done when in `specs/03-tasks.md`)

**Phase 1: Make the result trustworthy** (corrections 1–9)
- Ask first:
  - Approve the Coverage + Health score.
  - Agree the applicability questions.
  - Choose a new name.
- Done when: a demo scan shows coverage, health, the applicable duties and a reason for every unproven duty.

**Phase 2: Database scanning (core; hits penalty items 1 and 3)**
- Ask first:
  - Which engines first (Postgres and MySQL)?
  - How many sample rows, and are values allowed?
  - Where do credentials live?
  - Will it run as an on-premises agent?
- Do:
  1. Read the schema, then sample values, then validate them with our Indian validators.
  2. Judge the findings against duties:
     - S1: clear-text identifiers;
     - minimisation: full Aadhaar where the last 4 digits would do;
     - R1–R4: rows past retention or dormant accounts;
     - K1: minors without a guardian-consent link.
  3. Link columns to code fields and forms to build a data map.
  4. Store counts and masked samples only.
- Approach follows the industry pattern: metadata first, then a sample, then an optional full scan (BigID describes the same steps).
- Done when: the demo database gives the expected findings and no raw values are stored.

**Phase 3: Close the 27 manual duties with guidance (the ClearTax experience)**
- Ask first:
  - Which AI provider may see customer documents?
  - Is a model on the customer's own servers needed?
- Do:
  1. A guided interview with questions pre-filled from scan facts.
  2. Policy and contract upload, with AI review that must quote the sentence it relied on.
  3. Generated drafts: notice in the scheduled languages, retention schedule, breach plan, processor contract clauses, record of processing.
  4. Named attestation with a re-confirmation date.
- Done when: every applicable duty has a route to Proved or Attested.

**Phase 4: Evidence pack and continuous monitoring**
- Do:
  - A signed, dated evidence pack.
  - Scheduled re-scans, drift alerts and deadline reminders (13 Nov 2026, 13 May 2027).
  - A "what changed since last scan" view.
- Done when: a regression triggers an alert, and the pack can be handed to an auditor.

**Phase 5: Operate**
- Ask first: build these, or integrate with Consent Managers and existing rights-request tools?
- Do:
  - Rights-request inbox with a 90-day clock (Rule 14(3)).
  - Breach workflow: notify the Board and affected people within 72 hours (Rule 7).
  - Erasure jobs driven by the database findings.

**Phase 6: Go to market**
- Hosting.
- Tiers: Free website scan; Team (code, web, database in CI); Business (all duties with AI); Assured (expert sign-off).
- A partner law firm for the Assured tier.
- Exports mapped to ISO 27701 and NIST (SCF and NIST already publish DPDP crosswalks).

**Running in parallel throughout:** counsel review of the register (needed before any "Assured" claim).

---

## 5. Decisions needed from the product owner
1. Approve replacing the single score with Coverage + Health. *(Recommended: yes.)*
2. Approve the applicability questions and the "Not applicable" status. *(Yes.)*
3. New product name: options to be proposed.
4. Database v1: Postgres + MySQL, sample 100 rows, masked, on-premises agent? *(Recommended.)*
5. AI provider and data policy: external with redaction, or on the customer's own servers?
6. Workflows: build or integrate?
7. Target customer first: SMEs, mid-market or enterprise.

## Sources
- Penalties: the DPDP Act 2023 Schedule, from our gazette copy `rulepack/legal/act.pdf`.
- Crosswalks: NIST Privacy Framework DPDPA crosswalk (nist.gov); Secure Controls Framework STRM for DPDPA 2023; Payatu ISO 27701:2025 crosswalk.
- Legal AI reliability: Magesh et al., "Hallucination-Free? Assessing the Reliability of Leading AI Legal Research Tools" (arXiv 2405.20362); EY, "Managing hallucination risk in LLM deployments" (2026).
- Database scanning approach: bigid.com/data-scanning.
- Competitors: sprinto.com/frameworks/dpdp; G2 Privy by IDfy; IDfy press on Data Compass and the MeitY/NeGD challenge.
