# Third-party components

DPDP Guard is MIT licensed. It runs the following open-source components **unmodified, as separate programs or libraries**.
Licences must be re-checked before each release (constitution §6, `specs/03-tasks.md`).

| Component | Use | Licence |
|---|---|---|
| Gitleaks | Secret detection (subprocess) | MIT |
| Playwright for Python | Browser automation, PDF rendering | Apache-2.0 |
| Chromium | Headless browser | BSD-3-Clause and others |
| FastAPI | Web framework | MIT |
| Uvicorn | ASGI server | BSD-3-Clause |
| Jinja2 | Templates | BSD-3-Clause |
| PyYAML | Rule pack loading | MIT |
| python-multipart | Form parsing | Apache-2.0 |
| Git | Repository cloning (subprocess) | GPL-2.0 (separate program, not linked) |
| Presidio Analyzer (data-privacy-stack, formerly Microsoft) | Identifier detection: Aadhaar, PAN, card, GSTIN, passport, voter ID, vehicle registration, email | MIT |
| phonenumbers (port of Google libphonenumber) | Indian mobile number detection | Apache-2.0 |
| tldextract + bundled Public Suffix List snapshot | Registrable-domain ("same site") checks, offline | BSD-3-Clause (list data MPL-2.0) |
| spaCy | Blank tokenizer for Presidio only; no statistical model is downloaded or used | MIT |

Tracker list in `rulepack/dictionaries/website.yaml` is curated by this project (no third-party list included).

No AI or machine-learning model is used for detection (product decision, December 2026).

Avoided for licence reasons: Bearer CLI (Elastic License 2.0), TruffleHog (AGPL-3.0), DuckDuckGo Tracker Radar (CC BY-NC-SA), Semgrep Registry rules (Semgrep Rules License).

## Database scanning (v1.7)
| Component | Licence | Use |
|---|---|---|
| SQLAlchemy 2.x | MIT | Schema reflection and read-only connections |
| pg8000 | BSD-3-Clause | PostgreSQL driver (pure Python) |
| PyMySQL | MIT | MySQL / MariaDB driver (pure Python) |

## Sign-in (v1.8)
| Component | Licence | Use |
|---|---|---|
| Authlib | BSD-3-Clause | OpenID Connect sign-in (Keycloak or any OIDC provider) |
| itsdangerous | BSD-3-Clause | Signed session cookie |
| httpx | BSD-3-Clause | HTTP client used by Authlib |

Recommended identity provider: Keycloak (Apache-2.0), run separately. Not bundled.

## Syntax-tree parsing (v2)
- tree-sitter (py-tree-sitter), MIT licence: https://github.com/tree-sitter/py-tree-sitter
- tree-sitter-javascript, tree-sitter-typescript, tree-sitter-java, tree-sitter-go, MIT licence: https://github.com/tree-sitter
- openpyxl, MIT licence: reads Excel records of processing for the data register import.
