# Third-party notices

DPDP Guard is MIT licensed. It uses the components below **unmodified**, as libraries or as separate programs.
Licences are re-checked before each release. Versions are the minimums or ranges in `pyproject.toml`.

## Runtime libraries (installed with `pip install dpdp-guard`)

| Component | Licence | Used for |
|---|---|---|
| FastAPI | MIT | Web application |
| Uvicorn | BSD-3-Clause | ASGI server |
| Jinja2 | BSD-3-Clause | HTML templates and reports |
| PyYAML | MIT | Rule pack loading |
| python-multipart | Apache-2.0 | Form and file uploads |
| Playwright for Python | Apache-2.0 | Browser automation (website scans) and PDF rendering |
| Presidio Analyzer | MIT | Identifier recognisers: its IP, MAC and IBAN recognisers, and DPDP Guard's own for Aadhaar, PAN, card, GSTIN, passport, voter ID, vehicle registration, email, UPI, IFSC, driving licence, ABHA, IMEI and GPS |
| spaCy | MIT | Blank tokenizer for Presidio only; no statistical model is downloaded or used |
| phonenumbers | Apache-2.0 | Indian mobile number validation (port of Google libphonenumber) |
| tldextract (with a bundled Public Suffix List snapshot) | BSD-3-Clause (list data MPL-2.0) | Same-site checks, offline |
| SQLAlchemy | MIT | Read-only database connections and schema reflection |
| pg8000 | BSD-3-Clause | PostgreSQL driver (pure Python) |
| PyMySQL | MIT | MySQL / MariaDB driver (pure Python) |
| python-tds, sqlalchemy-pytds | MIT | SQL Server driver (pure Python) |
| pyOpenSSL | Apache-2.0 | Encrypted line to SQL Server |
| certifi | MPL-2.0 | List of trusted certificate authorities (used unchanged) |
| python-oracledb | UPL-1.0 or Apache-2.0 | Oracle driver; Oracle's own client is not needed |
| tree-sitter-php, tree-sitter-c-sharp | MIT | Reading PHP and C# code |
| PyMongo | Apache-2.0 | MongoDB driver |
| Authlib | BSD-3-Clause | OpenID Connect sign-in |
| itsdangerous | BSD-3-Clause | Signed session cookie |
| httpx | BSD-3-Clause | HTTP client used by Authlib |
| pypdf | BSD-3-Clause | Reading privacy notices published as PDF |
| openpyxl | MIT | Reading Excel records of processing for the data register import |
| py-tree-sitter | MIT | Syntax trees for code analysis |
| tree-sitter-javascript, tree-sitter-typescript, tree-sitter-java, tree-sitter-go | MIT | Grammars for JavaScript/TypeScript, Java and Go |

## Optional: an open model on the owner's computer (docs/user/models.md)

Off until the owner installs it. The model is downloaded from its maker, not shipped with DPDP Guard. It adds suggestions and
decides no result.

| Component | Licence | Used for |
|---|---|---|
| [cidcodes/indic-e5-small](https://huggingface.co/cidcodes/indic-e5-small), made from intfloat/multilingual-e5-small | MIT, both | Suggestions for columns, free texts and notices |
| ONNX Runtime | MIT | Runs the model |
| Hugging Face Tokenizers | Apache-2.0 | Cuts a text into the pieces the model knows |

## Separate programs (run as subprocesses, not linked)

| Component | Licence | Used for |
|---|---|---|
| Chromium (downloaded by Playwright) | BSD-3-Clause and others | Headless browser |
| Gitleaks (optional) | MIT | Secret detection |
| Git | GPL-2.0 | Repository download |

## Development and CI tools (`pip install -e ".[dev]"`)

| Component | Licence |
|---|---|
| pytest, pytest-cov | MIT |
| Ruff | MIT |
| mypy | MIT |
| pre-commit | MIT |
| types-PyYAML | Apache-2.0 |

## Data

- The tracker list in `rulepack/dictionaries/` is curated by this project. No third-party tracker list is included.
- `rulepack/legal/act.pdf` and `rulepack/legal/rules.pdf` are the Gazette of India publications of the DPDP Act,
  2023 and the DPDP Rules, 2025 (Government of India works, reproduced for reference).

## Deliberately not used

Bearer CLI (Elastic License 2.0), TruffleHog (AGPL-3.0), DuckDuckGo Tracker Radar and Disconnect lists
(non-commercial Creative Commons licences), Semgrep Registry rules (Semgrep Rules License). No AI or
machine-learning model is used to decide any result.
