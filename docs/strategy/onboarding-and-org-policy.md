# Onboarding questions, organisation policies and rule configuration

Status: draft for decision, December 2026. Builds on `applicability-and-configuration.md`. Decided: **no on/off switch for legal duties.**

## 1. Conclusions first

1. **Onboarding asks only what the scans cannot see.** It runs in 5 short stages, about 30 questions, and many are pre-filled from scans. Each answer does one of three jobs:
   - (a) decide which duties apply;
   - (b) set a value that rules check against (for example "we keep data for 2 years");
   - (c) collect proof.
2. **Every organisation has different policies, so the policy becomes data.** The customer declares their own values (retention periods, purposes, vendors, allowed regions, languages, grievance service level). They can upload their policies, and AI pre-fills the values. **The scans then check reality against what they declared.** No competitor does this "you said X, your systems do Y" check.
3. **Rules have three layers:**
   - **Law rules:** fixed, from the rule pack, reviewed by counsel.
   - **Parameterised rules:** use the organisation's declared values, but can never be weaker than the law.
   - **Organisation rules:** the customer's own extra checks, labelled as "your policy", not law.

## 2. What the market does (research summary)

- Readiness tools ask yes/no questions per area. dpdpa.com's free maturity check has 61 questions in 12 areas, each mapped to a section, scored on 5 maturity levels. Glocert's checklist lists **the evidence to collect** for each question. miniOrange's checklist covers 8 domains.
- Law firms (AMLEGALS) advise, for each duty: the requirement, who or what system meets it, and **inspecting a sample**. They also advise identifying early: fiduciary or processor, children, guardians, overseas processing, sector retention and Significant Data Fiduciary status.
- TrustArc says to start with a **minimum inventory**: the "crown jewel" applications and the purpose of each. Fix in priority order, not 40 work streams at once.
- OneTrust builds the record of processing from questionnaires, and now increasingly from **automated discovery**, to cut down on questionnaires. It flags data kept longer than the retention policy.
- Ethyca Fides is "privacy as code": declare data categories, uses and policies in YAML; **CI fails** when a system breaks a policy (for example "contact data used for marketing").

**Our take:** combine the dpdpa.com mapping to sections, Glocert's evidence per question, TrustArc's inventory-first approach, OneTrust's automated discovery and Fides's declared policy enforced in CI, and add **scan-backed contradiction checks**.

## 3. Onboarding questions (v1)

Legend for "Does":
- **A** = decides applicability.
- **P** = sets a policy value used by rules.
- **E** = collects evidence.

"Pre-fill" = what scans can suggest. Every question has a "Not sure" option. That answer creates a task; it never guesses.

### Stage 1: About you (2 minutes)

| # | Question | Does | Pre-fill | Duties |
|---|---|---|---|---|
| 1 | Organisation name, website(s), apps, code repos, databases to connect | Scope | — | all |
| 2 | Do you offer goods or services to people in India, or process their data in India? | A | site language, `.in` domain, INR prices | s.3 |
| 3 | Sector (pick all): e-commerce, online gaming, social media, banking/NBFC/fintech, insurance, securities, health, education, child care / school transport, telecom, government, SaaS/B2B, other | A | site text | Third and Fourth Schedules, sector packs |
| 4 | Registered users in India: <50 lakh / 50 lakh–2 crore / >2 crore | A | — | Rule 8, Third Schedule |
| 5 | Has the government notified you as a Significant Data Fiduciary? (reference) | A, E | — | F1–F6 |
| 6 | Are you a notified startup class under s.17(3), or a State body? (reference) | A, E | — | s.17(3), (4) |
| 7 | Mainly a fiduciary (you decide why data is used), a processor for others, or both? | A | — | G1, G2 |

### Stage 2: Your data and purposes (the minimum inventory, about 10 minutes)

The scans list what they found. The user confirms it and adds the purpose.

| # | Question | Does | Pre-fill | Duties |
|---|---|---|---|---|
| 8 | Your main products or activities (e.g. "online store", "lending", "patient care", "marketing") | Inventory | site menus, repo names | all |
| 9 | For each activity: which personal data and why? | P | fields found in code, columns found in the database, form fields on the site | N2, C2, minimisation |
| 10 | Legal basis per activity: consent, or a legitimate use under s.7 (which one) | A, P | — | L1, C1 |
| 11 | Do any users include **children under 18** or **persons with disability under guardianship**? | A | DOB/age columns, school terms, under-18 values in the database | K1–K4 |
| 12 | If yes: why? (education, health, safety tracking, email-only account, age check, other) | A | — | Rule 12, Fourth Schedule |
| 13 | Do you use Aadhaar? For what, and under what authority? | P | Aadhaar found by the validator | C2, S1 |
| 14 | Any activities relying on exemptions: legal claims, fraud or crime, loan default, mergers, foreign contracts, research or statistics? | A, E | — | s.17, Rule 16 |

### Stage 3: Your policies (values the rules check against, about 8 minutes)

Upload your privacy policy, retention policy, breach plan and vendor list. AI pre-fills the answers and quotes the sentence it used. The user confirms each one.

| # | Question | Does | Law limit (cannot be weaker) | Checked against |
|---|---|---|---|---|
| 15 | Retention period per data type or activity (e.g. KYC 5 years as required by sector law, marketing 1 year) | P | Erase when the purpose ends, or 3 years of inactivity for Third Schedule classes; **keep logs at least 1 year** (Rule 6(1)(e), 8(3)) | Database: row age, last activity. Code: TTL and deletion jobs |
| 16 | Inactive-user erasure: after how long, and how do you warn users 48 hours before? | P | Rule 8(2) | Database dormancy counts; message templates |
| 17 | Vendors and processors (name, purpose, country, contract signed?) | P, E | s.8(2), Rule 6(1)(f) | Trackers and SDKs found on the site and in code |
| 18 | Countries where data is stored or accessed | P | s.16 (none restricted yet) | Cloud regions, SDK hosts |
| 19 | Notice languages offered | P | English or an Eighth Schedule language (s.5(3)) | Website notice language |
| 20 | Grievance contact and target response time | P | **No more than 90 days** (Rule 14(3)) | Website contact; ticket clock |
| 21 | DPO or contact person (name, email; based in India if you are an SDF) | P, E | s.8(9), s.10 | Website contact page |
| 22 | Encryption and masking standard for sensitive fields | P | Rule 6(1)(a) | Database clear-text columns; code |
| 23 | Consent: how collected and withdrawn? Do you use a registered Consent Manager? | A, P | s.6, Rule 4 | Banner test; withdrawal link |

### Stage 4: Your processes (proof for the manual duties, about 5 minutes, can be finished later)

| # | Question | Does | Evidence asked |
|---|---|---|---|
| 24 | Do you have a breach response plan that notifies the Board and affected people, with a 72-hour report? | E | Plan document; last drill date |
| 25 | Backups and restore tests? | E | Last restore test record |
| 26 | Access reviews and logging? | E | Review record; log retention setting |
| 27 | Did you send a notice to users who consented before the Act? | E | Campaign record (N8) |
| 28 | How do you stop processing, including at processors, after consent is withdrawn? | E | Process description or job (C4) |
| 29 | For SDFs: DPIA date, auditor name, algorithm review, localisation directions | E | Reports (F2–F6) |

### Stage 5: Owners and review (1 minute)

| # | Question | Does |
|---|---|---|
| 30 | Owner per area (legal/DPO, engineering, website, security) for tasks and sign-off | Workflow |
| 31 | Re-check frequency (scans: every PR / daily / weekly; profile review: every 12 months) | Monitoring |

Design rules for onboarding:
- Plain language.
- One idea per question.
- "Why we ask" shows the clause.
- Save and resume at any point.
- Stage 1 alone already gives a useful result.
- Stages 4–5 can be finished later.

## 4. Handling different organisation policies

**Principle: the law is the floor; the organisation's policy is the target.**

| Situation | What we do |
|---|---|
| Policy is **stricter** than the law (e.g. erase marketing data after 1 year) | Use it. A failure is shown as "Breaks your policy" (lower severity than "Breaks the law") |
| Policy is **weaker** than the law (e.g. grievance service level of 120 days) | Do not accept it. Flag "Your policy conflicts with Rule 14(3)", and apply the law's limit |
| Policy is **silent** | Use the law's default and create a task: "Decide your retention for X" |
| **Sector law** requires longer keeping (e.g. RBI KYC records) | Record it as a reason ("kept under <sector rule>"). Erasure checks then exclude that data only with the reference stored |
| **Declared ≠ observed** (says 1 year; the database has rows 4 years old) | Fail with both facts shown: "Your policy says 1 year. 12,400 rows are older than 1 year in `orders.customer_phone`" |
| Policy **changes** | Version it; the report states which policy version was used |

Where policy values come from:
1. Onboarding answers.
2. Uploaded documents, where AI extracts the value and quotes the sentence, and a person confirms it.
3. Settings, edited later.

Every value records who set it and when, plus its source (answer, document or setting).

## 5. Rule configuration model

```yaml
# rulepack/rules.yaml — law rules (fixed, counsel-reviewed)
- id: DB-RET-001
  title: Personal data kept beyond the retention period
  obligations: [R1, R2]
  severity: MAJOR
  params:
    retention_days: {from: org_policy.retention.<category>, default: law, floor: law}
  law_limit: "Erase when the purpose ends; 3 years of inactivity for Third Schedule classes"

# org/policy.yaml — per customer (versioned, audit-logged)
policy_version: 3
retention:
  marketing: {days: 365, source: "Retention Policy v2 §4", set_by: dpo@…, date: 2026-12-10}
  kyc: {days: 1825, reason: "RBI KYC Master Direction", source: …}
grievance_sla_days: 30
allowed_regions: [ap-south-1, ap-south-2]
notice_languages: [en, hi, ta]
vendors:
  - {name: Razorpay, purpose: payments, country: IN, contract: signed}

# org/rules.yaml — organisation's own extra checks (labelled "your policy", not law)
- id: ORG-001
  title: No analytics trackers on checkout pages
  type: website.tracker_on_path
  params: {path: "/checkout", category: analytics}
  severity: MAJOR
```

What can be configured and how:

| Item | How | Limits |
|---|---|---|
| Law rules | Fixed | Updated only through rule pack releases |
| Parameters (retention, service level, regions, languages, vendors, encryption standard) | Org policy values | Floor = the law; conflicts are flagged |
| Severity of org rules | Customer sets | Shown separately from law findings |
| Custom org rules | From templates: tracker on path, field must be encrypted, column must not exist, region allowed, file pattern banned | Template types only in v1; no free code |
| Scan scope (pages, folders, tables, sample size) | Settings | Shown in the report |
| Single finding: "not an issue" | Exists | Reason required, logged |

Report wording separates the two kinds of finding:
- **"Breaks the law (s.X)"**: counts in Coverage and Health.
- **"Breaks your policy"**: counts only in a separate "Policy adherence" figure.

## 6. Why this beats competitors

- Questionnaire tools take answers on trust. We **pre-fill from scans and then test the answers**.
- Big platforms build data maps from long questionnaires. We **discover first and ask only the gaps** (the ClearTax experience).
- Policy-as-code tools (Fides) need engineers to write YAML. We **turn the DPO's own policy document into checks**, with AI extraction and human confirmation.

## 7. Decisions needed

1. Approve the five-stage onboarding, with Stages 4–5 deferrable.
2. Approve "law is the floor": weaker policies are flagged and the law's limit applies.
3. Approve the separate "Breaks your policy" category and its own score.
4. Custom org rules in v1 from templates only? *(Recommended.)*
5. AI extraction from uploaded policies in v1, or v2? *(Suggest v1 for retention, service level, vendors and languages only.)*

## Sources
- dpdpa.com/tools/dpdpa-maturity-assessment.html (61 questions, 12 areas, mapped to sections)
- glocertinternational.com/resources/templates/dpdp-readiness-checklist (evidence per question)
- miniorange.com/blog/dpdp-compliance-checklist (8 domains)
- amlegals.com/guide-to-dpdp-gap-assessment-india (requirement → owner → sample)
- trustarc.com (10 steps; minimum inventory, prioritise)
- onetrust.com/glossary/data-mapping and data-mapping-automation; onetrust.com/blog/why-privacy-teams-need-data-discovery
- ethyca.com/privacy-as-code; ethyca.com/evaluating-code-with-fides
- Gazette text for the law limits: Rules 6(1)(e), 8, 14(3); Act s.5(3), s.8, s.16
