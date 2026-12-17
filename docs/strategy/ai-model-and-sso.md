# AI model and SSO with persona-based roles

Status: draft for decision, December 2026. Any open-source component may be used, but **check its licence file before adopting it**. We prefer Apache 2.0 or MIT and avoid AGPL, Elastic and non-commercial licences.

## Part 1: Do we need an AI model?

### Conclusion
**Yes, but not for the core.** Scanning, pass/fail and scoring stay deterministic: the same input always gives the same result, so it can be audited. A model is needed only for the jobs rules cannot do well. **The product must work fully with AI switched off**; it then falls back to manual forms.

| Job | Need a model? | What to use |
|---|---|---|
| Website, code and database checks; pass/fail; score | **No** | Our rules and validators |
| Finding names and addresses in free text or DB columns | A small NLP model, not an LLM | **Presidio** (MIT) with spaCy, plus our Indian validators |
| Reading uploaded policies and contracts: pull out retention, vendors, grievance service level, languages; check notice items against Rule 3 | **Yes, an LLM** | See options below |
| Guided interview: turning scan facts into plain questions | Yes (or templates) | LLM, with template fallback |
| Drafting notices (22 languages), retention schedule, breach plan, contract clauses | Yes | LLM; a person reviews |
| Explaining a finding for each persona; "Why is S1 failing?" assistant | Yes | LLM grounded only on this customer's evidence and our gazette text |
| Labelling unclear database columns (e.g. `col_17`) | Optional | Small LLM over masked samples |

### Model options

| Option | For | Notes |
|---|---|---|
| **A. Self-hosted open-weight model (default)** | Customers who cannot send data out (banks, health, government) | Apache 2.0 checkpoints exist in 2026 (e.g. the Qwen and Mistral "Ministral" families, and Gemma variants per the model index). **Check each model card's licence.** Serve with vLLM or Ollama; a 7–14B model is enough for extraction, 27B-class for drafting. |
| **B. Hosted API (optional)** | SMEs wanting quality without GPUs | Personal data is redacted first with Presidio, never sent raw. Customer consent is recorded, and the provider is chosen per tenant. |
| **C. Off** | Strict environments | Manual forms only. Scans still work. |

Build one **provider interface** (OpenAI-compatible API) so A, B and C can be swapped per tenant.

### Guardrails (required)
1. **Grounding:** the model sees only (a) our stored Act and Rules text, (b) the customer's own uploaded document, and (c) scan facts. The corpus is small, so plain full-text search is enough; no vector database is needed in v1.
2. **Quote or drop:** every extracted value or claim must quote its source sentence. The code checks that the quote exists in the source, and drops the claim if it doesn't.
3. **The model never sets pass/fail or "Proved".** A person accepts each AI result, and their name is logged.
4. **Audit log:** prompt, model, version, output, and who accepted it.
5. **Evaluation set:** 50 sample policies and notices with known answers. Run it on every model change and publish the accuracy internally.

## Part 2: SSO and persona-based access

### Conclusion
Use **Keycloak** (Apache 2.0) as the identity layer. It is the standard choice for workforce SSO and supports OIDC, SAML, LDAP/AD, MFA and SCIM-style provisioning through extensions. Customers sign in with their own provider (Microsoft Entra ID, Google Workspace, Okta and others) through **OIDC or SAML**. The groups they already have map to our roles.

Alternatives:
- **Authentik:** MIT core; good, with a proxy mode.
- **Ory Kratos/Hydra:** Apache 2.0; more build work.
- **Zitadel:** avoid unless its licence is re-checked; 2026 sources say it moved to AGPL-3.0.

### Roles (from our personas)

| Role | Persona | Sees | Can do |
|---|---|---|---|
| **Org admin** | IT or platform owner | Everything (masked data) | Set up SSO, map groups, connect systems, manage users, billing |
| **DPO / privacy lead** | DPO | All duties, evidence, policy, reports | Answer onboarding, set policy values, accept AI results, mark Not applicable or Risk accepted, sign off, export the evidence pack |
| **Engineering lead** | Engineering lead | Code, database and website findings; duties related to their systems | Connect repos and databases, set scan scope, assign fixes, mark "not an issue" (with a reason) |
| **Developer** | Developer | Findings for their repos; file and line detail | View, comment, link fixes; no sign-off |
| **Website owner** | Website / marketing | Website findings, banner, notice, trackers | Upload the notice, fix the banner, confirm vendors |
| **Security lead** *(optional)* | CISO / security | Security duties (S1–S7, B1–B3), secrets, database encryption | Evidence for security duties, breach plan |
| **Auditor** | External or internal auditor | Read-only report, evidence pack, history, audit log | Comment only; access has an expiry date |
| **Executive viewer** | CEO / board | Summary, coverage, top risks, deadlines | View only |

Rules:
- **Least privilege by default.**
- Only the DPO can sign off or change applicability.
- Only the org admin or engineering lead can add database or repo connections.
- Connection secrets are write-only: once saved, nobody can read them back.
- Raw personal data is never shown to any role. Only masked examples are kept.
- Every action goes to the audit log, which the auditor role can read.

### How it works
1. Each customer organisation is a tenant (Keycloak realm or organisation) with its own SSO connection.
2. The admin maps IdP groups to roles, for example `grp-privacy` → DPO and `grp-eng` → Engineering lead.
3. Users are added or removed automatically from the IdP (SCIM / just-in-time); leavers lose access at once.
4. Tokens carry the tenant and roles; our API checks permissions on every request.
5. MFA is enforced by the customer's identity provider or by Keycloak.
6. The CLI and CI use **service tokens** scoped to one repo or project, not user accounts.
7. Small teams without SSO get email login with MFA through the same Keycloak.

### Changes to the current app
- Replace basic auth (`DPDP_PASSWORD`) with OIDC login (Authlib or a similar library in FastAPI).
- Add `tenant_id` to every table, and `role` checks on every route.
- Add an audit log table.
- Show each persona their own home page: DPO → coverage and sign-off; developer → my findings.

## Decisions needed
1. Approve: no AI in pass/fail; AI only for reading, asking, drafting and explaining, with quote-or-drop. *(Recommended.)*
2. Default model: self-hosted open-weight, with a hosted API optional per tenant? *(Recommended.)*
3. Identity: Keycloak? *(Recommended.)* Which identity providers first? *(Suggest Microsoft Entra ID and Google Workspace.)*
4. Approve the 8 roles, including Security lead, Auditor and Executive viewer. Earlier we had no CISO persona; add one?

## Sources
- Identity: authgear.com (open-source identity providers 2026; Keycloak vs Zitadel); wz-it.com (Authentik vs Zitadel; Zitadel AGPL since March 2025); skycloak.io (open-source authentication comparison 2026). Several are vendor-written, so verify licences in each repository.
- Models: daily.dev open-weight model index; premai.io and rework.com 2026 open-source LLM comparisons (licences and sizes). Verify each model card.
- Presidio: microsoft.github.io/presidio.
