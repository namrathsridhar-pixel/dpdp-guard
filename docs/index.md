# DPDP Guard documentation

DPDP Guard checks websites, code repositories, databases and files against India's Digital Personal Data Protection Act 2023
and the DPDP Rules 2025. It reports technical indicators mapped to the law; it is **not legal advice or
certification**.

## Using DPDP Guard (`docs/user/`)

| Page | For |
|---|---|
| [User guide](user/guide.md) | Running the app; scanning; reading reports; your organisation's records; exports; sign-in. |
| [How DPDP Guard works](user/how-it-works.md) | Every stage of a website, code, database and files scan, how findings map to the law, how reports are classified. |
| [Demo script](user/demo-script.md) | A guided walk through the demo organisation, screen by screen. |
| [Website journeys](user/website-journeys.md) | What the website scanner clicks, crawls and revisits. |
| [An optional open model](user/models.md) | A small model on your own computer that adds suggestions and decides nothing: what it does, how to install it, how good it is. |
| [Scanner limitations](user/scanner-limitations.md) | What each scanner cannot see, and what that means for a result. |
| [CI examples](user/examples/) | GitHub workflows that run DPDP Guard on pushes and pull requests. |

## Developing DPDP Guard (`docs/dev/`)

| Page | For |
|---|---|
| [Rule pack](dev/rule-pack.md) | How rules, obligations and citations work, and how to add a rule with a test. |
| [Implementation status](dev/implementation-status.md) | What is built, against which spec section. |
| [Scanner accuracy](dev/scanner-accuracy.md) | The tuning and blind test sets, and how accuracy is measured. |
| [Scanner performance](dev/scanner-performance.md) | Timings and limits for large repositories, sites and databases. |
| [Verification](dev/verification.md) | End-to-end verification record, including the laptop run. |
| [Real-world validation](dev/real-world-validation.md) | Scans of public sites and repositories, every Failed result checked by hand. |
| [Repository hygiene](dev/repo-hygiene.md) | What is kept out of Git and why. |
| [Found during cleanup](dev/found-during-cleanup.md) | Issues noticed while tidying the repository, not yet fixed. |
| [Contributing](../CONTRIBUTING.md) | Set-up, checks, commit style. |

## Legal sources (`docs/legal/`)

| Page | For |
|---|---|
| [Legal sources and review](legal/README.md) | The official texts used and the legal-review status of the mapping. |
| [Register vs official text](legal/RECONCILIATION.md) | Each duty reconciled against the Gazette wording. |
| [Questions for a lawyer](legal/questions-for-a-lawyer.md) | Where the law can be read in more than one way, and what the product does until a lawyer answers. |

## Strategy and decisions (`docs/strategy/`)

Background analysis from 17 December 2026, kept for the record. These shaped the product; the specs (especially 12) and
the code are the current truth.

| Page | Topic |
|---|---|
| [Our analysis and plan](strategy/our-analysis-and-plan.md) | Obligation model, corrections, roadmap. |
| [Merged review decisions](strategy/merged-review-decisions.md) | External review compared with our own analysis. |
| [Applicability and configuration](strategy/applicability-and-configuration.md) | Which duties apply, and who decides. |
| [Onboarding and organisation policy](strategy/onboarding-and-org-policy.md) | Onboarding questions and rule configuration. |
| [AI model and SSO](strategy/ai-model-and-sso.md) | Why there is no AI model; persona-based roles. |
| [Open-source stack](strategy/open-source-stack.md) | Standard components and their licences. |
| [Database scan performance](strategy/database-scan-performance.md) | Scanning large databases safely. |
| [Brief for the review tool](strategy/DPDP-Guard-brief-for-AI-tool.md) | Context pack written for an external review. |

## Specifications (`specs/`)

Each spec starts with its status (Draft, Implemented or Superseded) and dates.

| Spec | Status |
|---|---|
| [00 Constitution](../specs/00-constitution.md) | Implemented (in force) |
| [01 Requirements](../specs/01-requirements.md) | Implemented (v1) |
| [02 Design](../specs/02-design.md) | Implemented (v1.3) |
| [03 Build plan](../specs/03-tasks.md) | Implemented |
| [04 RBAC](../specs/04-rbac.md) | Implemented |
| [05 Website scan v1](../specs/05-website-v1.md) | Implemented |
| [06 Assessment model 4.0](../specs/06-points.md) | Superseded by 08 and 12 (no score is shown) |
| [07 Repository scan v2](../specs/07-repo-scan.md) | Implemented |
| [08 Criteria report](../specs/08-criteria.md) | Implemented; area counting and the policy profile superseded by 12 |
| [09 Product v2 brief](../specs/09-product-v2-brief.md) | Implemented |
| [10 Research](../specs/10-research.md) | Implemented |
| [11 v2 build plan](../specs/11-plan.md) | Implemented |
| [12 Product v3 to v5](../specs/12-v5.md) | Implemented: the current truth for results, organisation sources and the questionnaire |

Older specs keep the file paths that were current when they were written; `docs/` was reorganised on 2026-12-20.
