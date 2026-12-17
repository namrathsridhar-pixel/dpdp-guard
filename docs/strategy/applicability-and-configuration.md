# Applicability and configuration: which duties apply, and who decides

Status: draft for decision, December 2026. Sources: our gazette copies of the Act (`rulepack/legal/act.pdf`) and Rules (`rulepack/legal/rules.pdf`), plus the research cited at the end.

## 1. Conclusions first

1. **The law decides what applies, not the user.** DPDP is horizontal: the Act has no sector chapters, so every organisation gets the same core duties. What changes is a small set of **legal triggers** set out in the Act and Rules: Significant Data Fiduciary status, children's data, exemptions, Third Schedule classes, Consent Manager use, startup or State notifications.
2. **So we give no free on/off switch for legal duties.** A switch would let a customer hide a failing duty, and the report would then give false assurance, which is our product's whole value. Instead:
   - **Applicability profile:** answer about 10 fact questions about the organisation. The Act's own conditions then mark duties as Not applicable, with the legal reason quoted.
   - **Every Not applicable is a recorded claim:** who answered, the date, the clause relied on, any supporting document, and a review date. It is shown in the report, never hidden.
   - **Sector packs add duties and never remove them:** banking, insurance, securities, health, telecom, education. Where a sector law overlaps, the stricter rule governs the design (practitioner guidance).
   - **Technical tuning is allowed for checks, not duties.** Users can exclude pages or folders, mark a single finding "not an issue" with a reason (this exists already), and adjust thresholds. All of it is logged and shown in the report.
   - **Accepted risk is allowed but counted.** A duty can be marked "risk accepted by <name>". It still counts as not proved in Coverage.
3. **This is how mature compliance tools work** (Vanta, Drata): scope is set per business unit or product and justified, and the auditor confirms the scope. We do the same, but each justification points to a DPDP clause.

## 2. What actually changes applicability (from the gazette text)

| Trigger | Legal source | Effect on duties | How we learn it |
|---|---|---|---|
| **Act applies at all** | s.3: processing in India (digital, or digitised later); outside India if offering goods or services to people in India. Not personal or domestic use. Not data the person made public, or made public under a legal duty | If out of scope, the scan is informational only | Profile question |
| **Significant Data Fiduciary (SDF)** | s.10; Rule 13. Status is notified by the Central Government | F1–F6 apply only if notified (penalty up to ₹150 crore) | Profile question plus the notification reference. Default: No, but warn when data volume or sensitivity is high |
| **Processes children's data** | s.9; Rules 10, 11 | K1–K4 apply (up to ₹200 crore) | Profile question **plus scan evidence**: age or DOB fields, school or child keywords. If the scan finds children's data and the profile says No, flag a contradiction |
| **Child exemptions (classes)** | Rule 12(1), Fourth Schedule Part A: clinical and mental health establishments and professionals; allied healthcare; educational institutions; crèches and day care; school transport | s.9(1) and s.9(3) are not applied **only for the stated purpose**, for example a school's tracking for education or safety. s.9(2) (no detrimental effect) still applies | Sector = health or education, plus a purpose question |
| **Child exemptions (purposes)** | Rule 12(2), Fourth Schedule Part B: legal functions; subsidies and benefits; **email-only account creation**; real-time location for safety; blocking harmful content; **confirming the user is not a child** | Same partial lift, limited to the purpose | Purpose questions |
| **Exemptions by purpose** | s.17(1)(a)–(f): legal claims, courts and regulators, crime, foreign principals under a foreign contract, mergers, loan-default checks | Most of Chapter II, all of Chapter III and s.16 do not apply. **s.8(1) and s.8(5) (security) still apply** | Per processing activity, not the whole company |
| **Research, archiving, statistics** | s.17(2)(b); Rule 16 with the Second Schedule standards | The Act does not apply if the standards are met and no decision about an individual is made | Per activity, plus evidence the standards are met |
| **Notified startups or classes** | s.17(3): Government may lift s.5, s.8(3), s.8(7), s.10, s.11 | Only if a notification exists. **None assumed** | Profile question plus the notification reference |
| **State or instrumentality** | s.17(4) | s.8(7), s.12(3) and sometimes s.12(2) do not apply | Profile question |
| **Erasure for inactive users** | Rule 8, Third Schedule: e-commerce with 2 crore or more registered users, online gaming with 50 lakh or more, social media with 2 crore or more; 3 years of inactivity | R2 and R3 apply only to these classes | Profile: sector plus user count |
| **Uses a Consent Manager** | s.6(7)–(9); Rule 4 (from 13 Nov 2026) | C6 applies | Profile question |
| **Uses processors** | s.8(1), s.8(2); Rule 6(1)(f) | G1, G2 and S6 apply. Almost always yes; the scan finds third-party SDKs and trackers | Scan evidence plus confirmation |
| **Transfers abroad** | s.16; Rule 15 (no countries restricted yet) | X1 is "Monitor" until a notification exists | Scan evidence (cloud regions, foreign SDKs) plus profile |
| **Dates** | Rule 1: Rule 4 from 13 Nov 2026; most duties from 13 May 2027 | Before the date, the status is "Upcoming" and not counted as a failure | Automatic |

Key point: **applicability is often per processing activity**, not per company. A hospital is exempt from s.9(1) only for treating a child, not for marketing to parents. The model has to support that.

## 3. Sector packs (add, never remove)

| Sector | Extra layers to add later (separate packs, cite each source) | Known friction with DPDP |
|---|---|---|
| Banking, NBFC, fintech (RBI) | Payment data localisation, digital lending guidelines, KYC retention | Mandatory retention versus the erasure right. One breach triggers CERT-In, RBI and DPDP notices |
| Securities (SEBI) | Cyber-resilience framework; record retention | SEBI's localisation position needs checking against the current circular |
| Insurance (IRDAI) | Information security guidelines; record retention | Retention versus erasure |
| Health (ABDM) | Health Data Management Policy; EHR standards | ABDM adds duties beyond DPDP |
| Telecom (TRAI/DoT) | Licence conditions, retention | Retention |
| Education and edtech | Children by default; the Fourth Schedule exemption for institutions | Exemption only for education and safety tracking |
| All | CERT-In 6-hour incident reporting (Directions 2022) | Parallel to the DPDP 72-hour report |

For v1, ship only the **profile plus DPDP triggers**. Add sector packs one at a time, each with its own legal source and counsel review. Until then, show a notice: "Sector rules not yet covered: <list>".

## 4. What users can and cannot configure

| Item | Allowed? | How |
|---|---|---|
| Legal duty: on or off | **No** | Only through the applicability profile, with the reason quoted and recorded |
| Legal duty: Not applicable | Yes, **by rule** | Profile answer + clause + who + date + review date + optional document |
| Legal duty: Risk accepted | Yes | Named owner + reason + expiry. Still counts as not proved |
| Technical check: exclude pages or folders | Yes | Scan scope settings, shown in the report |
| Technical finding: not an issue | Yes (exists) | Reason required; shown in the history |
| Technical check: thresholds (pages, rows sampled, file size) | Yes | Settings, shown in the report |
| Add custom internal checks or policies | Later | Custom rules marked "organisation policy", kept separate from the law |
| Edit law text, severity or penalty tier | **No** | Comes from the rule pack, versioned, counsel-reviewed |

## 5. Guardrails against gaming

- **Contradiction checks:** if the profile says "no children's data" but the database scan finds DOBs under 18, flag it.
- **Coverage** shows applicable duties and also how many were marked Not applicable. A report with many N/A items says so.
- Each N/A carries an **expiry**: re-confirm every 12 months or when the scan detects a change.
- An **audit log** records every profile change. The evidence pack includes the profile.
- Wording: "Based on your answers on <date>, X duties do not apply".

## 6. How it changes the product

- **Onboarding (the ClearTax style):** 8–12 plain questions, pre-filled from scans where possible. Example: "We found DOB fields. Do you serve users under 18?" The result is a profile.
- **Data model:** add `applies_if:` to each duty in `obligations.yaml`, plus `exemptions:` referencing s.17, Rule 12 and Rule 16 with conditions. Add `schedule_item:` for the penalty tier and `effective:` (already there).
- **New statuses:** Not applicable (reason), Upcoming (date), Risk accepted.
- **Engine:** Coverage = proved ÷ applicable. N/A duties are excluded but listed. Upcoming duties are listed separately.
- **Per-activity support:** the profile can list processing activities (for example "patient care", "marketing"). Exemptions attach to an activity.

## 7. Profile questions (draft v1)

1. Do you process personal data of people in India, or offer goods or services to them? (s.3)
2. Has the government notified you as a Significant Data Fiduciary? (s.10) If yes, give the notification reference.
3. Do any of your users, or people whose data you hold, include children under 18 or persons with disability who have a lawful guardian? (s.9; Rules 10, 11)
4. Sector: health, education, child care or transport, e-commerce, online gaming, social media, banking or fintech, insurance, securities, telecom, government, other. (Fourth Schedule; Third Schedule; sector packs)
5. Registered users in India: under 50 lakh / 50 lakh–2 crore / over 2 crore. (Third Schedule)
6. Do you use processors or vendors that handle personal data for you? (s.8(2))
7. Do you use a registered Consent Manager? (Rule 4)
8. Is any data stored or accessed outside India? (s.16)
9. Do any activities rely on s.17 exemptions (legal claims, crime, loan default, mergers, foreign contract)? Which activities?
10. Do you do research, archiving or statistics without making decisions about individuals? (s.17(2)(b), Rule 16)
11. Are you a startup or class notified under s.17(3), or a State body? Give the reference.

## 8. Decisions needed

1. Approve: **no free on/off for legal duties**; Not applicable only through the profile, with the clause quoted. *(Recommended.)*
2. Approve "Risk accepted", still counted as not proved. *(Recommended.)*
3. v1 scope: DPDP triggers only, sector packs later. Which sector first? *(Suggest banking and fintech, or health.)*
4. Per-activity exemptions in v1, or company-level only to begin with? *(Suggest company-level in v1, activities in v2.)*

## Sources
- Gazette text (our copies): Act s.3, s.9, s.10, s.16, s.17 and the Schedule; Rules 1, 4, 8, 10–13, 15, 16 and the Third and Fourth Schedules.
- Sector overlap: ksandk.com (DPDP and sector regulators RBI/SEBI/IRDAI/TRAI); taxmann.com (FinTech and BFSI guidance); azbpartners.com (financial services); Cyril Amarchand Mangaldas blog (NBFCs and fintechs); barandbench.com (CERT-In and DPDP); tcs.com (converged GRC).
- Scoping practice: help.drata.com (scope determination checklist); vanta.com (adaptive scoping and auditor portal).
