# Legal sources and review process

The obligation mapping in `rulepack/obligations.yaml` is a **draft** (`legal_review.status: draft`). Every report shows this status until counsel approves it.

## Primary sources to store here
| File (to add) | Source |
|---|---|
| `dpdp-act-2023.pdf` | Digital Personal Data Protection Act, 2023 (Act No. 22 of 2023), Gazette of India, 11 Aug 2023 — meity.gov.in / egazette.gov.in |
| `dpdp-rules-2025.pdf` | Digital Personal Data Protection Rules, 2025, notified 13 Nov 2025 — egazette.gov.in |
| `rulepack/legal/order.pdf` (stored) | Digital Personal Data Protection (Removal of Difficulties) Order, 2026, S.O. 5458(E), Gazette of India No. 5248, 6 Oct 2026. Changes words in s.9(1) and s.10(2)(c)(ii); no duty is new |
| `rulepack/legal/corrigenda.pdf` (stored) | Corrigenda to the DPDP Rules, 2025, G.S.R. 892(E), dated 10 Dec 2025, Gazette of India No. 806, 11 Dec 2025. Only words change. No duty and no date changes. None of our quotes holds a corrected word |
| `meity-faqs.pdf` | MeitY explanatory notes / FAQs on the Rules (if published) |
| `cert-in-directions-2022.pdf` | CERT-In directions of 28 Apr 2022 (overlapping security timelines) |

## Review steps
1. Add the PDFs above and extract text into `docs/legal/text/` (one file per section/rule).
2. For each obligation, add a `quote:` field with the exact clause text and confirm `ref:` and `effective:`.
3. Counsel reviews `obligations.yaml` and `rules.yaml` (severity, wording, remediation).
4. On approval set `legal_review: {status: approved, reviewer: <name/firm>, date: <YYYY-MM-DD>}` and bump the rule-pack version.
5. Changes to `rulepack/` require review by the legal owner (add them to CODEOWNERS).

## Watch list (re-review triggers)
- Central Government notifications under s.16 (restricted countries) and Rule 13(4) (localisation).
- Data Protection Board orders and MeitY clarifications.
- Amendments to the Act or Rules.
