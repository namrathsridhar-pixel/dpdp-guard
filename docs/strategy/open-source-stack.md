# Production open-source stack

Principle (product owner, Dec 2026): **production software uses standard, maintained open source wherever one exists. Do not write our own when a standard component does the job.** Licences must be permissive (MIT, BSD, Apache-2.0). LGPL is allowed only as an unmodified, separately installed library. No AGPL, Elastic, SSPL or non-commercial licences. **No generative AI model** (decided earlier).

Licences below were read from each package's metadata on PyPI on 17 Dec 2026, unless marked otherwise. Re-check them at every release.

## 1. Replace our home-made parts

| Area | Today (home-made) | Standard replacement | Licence | Why |
|---|---|---|---|---|
| Finding identifiers (Aadhaar, PAN, cards, email…) | `validators.py`: our regex, Verhoeff and Luhn | **Presidio Analyzer** 2.2.366 (data-privacy-stack; formerly Microsoft). Built-in recognisers: **IN_AADHAAR, IN_PAN, IN_GSTIN, IN_PASSPORT, IN_VOTER, IN_VEHICLE_REGISTRATION**, plus credit card, email, IP, IBAN and others. Each uses patterns, checksums and context words | MIT | Widely used, maintained, tested. Covers more Indian IDs than we do. The same engine can scan database samples later |
| Phone numbers | Our Indian-mobile regex | **phonenumbers** 9.0 (Python port of Google libphonenumber) | Apache-2.0 | The standard for phone parsing and validation |
| "Same site" and domain handling | Our list of two-part suffixes (`co.in`…) | **tldextract** 5.4 (uses the Public Suffix List) | BSD-3-Clause (PSL data: MPL-2.0, per the tldextract project) | The standard registrable-domain list |
| Login | Optional shared password | **Keycloak** (identity server) + **Authlib** 1.9 (OIDC client in FastAPI) | Apache-2.0 / BSD-3-Clause | Standard SSO, SAML and OIDC; roles from IdP groups |
| Masking of outputs | Our `masking.py` | Keep the masking step, but detect values with Presidio (above) and replace them with **Presidio Anonymizer** | MIT | One detector for every output |

Our Aadhaar, PAN, card and mobile tests stay as regression tests, so the swap must give the same or better results.

**Presidio and "no AI model":** Presidio's ID recognisers are deterministic (pattern, checksum and context words). By default Presidio also loads a **spaCy** language model (spaCy is MIT) for names and addresses in free text. That is a small statistical model, not a generative one, and a fixed version gives the same output for the same input. Proposal:
- **v1:** pattern recognisers only. Use spaCy's smallest English model only to supply context words, with person and location detection switched off.
- **Later:** a per-customer option to turn on name and address detection.

## 2. Add for the planned features

| Area | Standard component | Licence | Notes |
|---|---|---|---|
| Database discovery (Step 17) | **SQLAlchemy** 2.1: schema reflection for PostgreSQL, MySQL, SQL Server, Oracle | MIT | One code path for every database |
| PostgreSQL driver | **psycopg** 3.3 | LGPL-3.0 (library, unmodified) | Or **pg8000** (BSD-3, pure Python) to avoid LGPL. Licence to be confirmed before use |
| MySQL driver | **PyMySQL** 1.2 | MIT | |
| Production database for the app | **PostgreSQL** (replaces SQLite for multi-user) | PostgreSQL licence (permissive) | SQLite stays for the single-user CLI |
| Background jobs | **Celery** with **Valkey** (or RQ) | BSD-3 / BSD-3 *(to confirm)* | Avoid Redis 7.4+ (RSAL/SSPL; Redis 8 adds AGPL). Valkey is the BSD fork |
| Evidence pack signing (Step 19) | **cryptography** (Ed25519 signatures); optionally **Sigstore/cosign** | Apache-2.0/BSD *(to confirm)* | Standard signing, no home-made crypto |
| Org-specific rules (Step 16) | **Open Policy Agent (OPA)** with Rego policies, *or* our YAML templates | Apache-2.0 *(to confirm)* | Decide in Step 16; OPA is the standard "policy as code" engine |
| Observability | **OpenTelemetry** | Apache-2.0 | Traces and metrics for production |
| Secrets in CI and code | **Gitleaks** (already in use) | MIT | Keep |
| Browser checks | **Playwright** + Chromium (already in use) | Apache-2.0 / BSD | Keep |
| Code data flow (later, optional) | **Opengrep** (fork of the Semgrep CE engine) with **our own** rules | LGPL-2.1 *(to confirm)* | Never use Semgrep registry rules (restrictive licence). Run as a separate program |

## 3. Kept as our own (no standard exists)

| Item | Why it's ours |
|---|---|
| The 52 obligations, rules and DPDP mapping | This is the product; reviewed by counsel |
| Tracker list | Open lists are copyleft or non-commercial (EasyPrivacy is GPL/CC BY-SA, DuckDuckGo Tracker Radar is CC BY-NC-SA). We keep our own curated list |
| Personal-data field-name dictionary (Indian terms, Hindi transliterations) | No permissive standard list exists; extend it over time |
| Notice phrases in Indian languages | Same |

## 4. Rejected

| Component | Reason |
|---|---|
| TruffleHog | AGPL-3.0 |
| Bearer CLI | Elastic License 2.0 |
| DuckDuckGo Tracker Radar | CC BY-NC-SA (non-commercial) |
| Semgrep registry rules | Semgrep Rules License |
| PIICatcher | Archived January 2026 |
| Zitadel | AGPL-3.0 since 2025 |
| Redis 7.4+ | RSAL/SSPL, and AGPL option in 8 |
| Generative AI models | Product decision: no AI model |

## 5. Plan

Add **Step 14b** before Step 15:
1. Swap the validators for Presidio (pattern recognisers) plus phonenumbers.
2. Swap the suffix list for tldextract.
3. Update `THIRD_PARTY_NOTICES.md`.

Done when the existing tests pass, the new Indian IDs (GSTIN, passport, voter ID, vehicle) are detected, and false positives on the demo do not increase.
