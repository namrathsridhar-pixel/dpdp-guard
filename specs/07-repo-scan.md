# 07 · Repository scan v2: specification

> **Status:** Implemented · **Created:** 2026-12-18 · **Last updated:** 2026-12-18  
> Phases built in product v2 (syntax trees, data flows, PR mode); see docs/dev/implementation-status.md.  
> Written before v3: where it mentions a score, grade or the Overview page, see 12-v5.md for what is shown today.

Status: approved direction; build in phases. This spec extends `06-points.md` and does not replace it.

## 0. Principles (non-negotiable)

1. **One Compliance score.** Repository findings use the existing points model:
   - Points per check: Critical/Blocker 10, Major 6, Minor 3.
   - Labels: Good 80+, Fair 60–79, Needs work below 60.
   - Any open Critical issue caps the label at Needs work.
   - No score if more than 25% of the possible points could not be checked.
   - Do **not** add percentage weights per category, a second label set or any other score.
2. **Categories group findings; they do not weight the score.** For each category, show points earned out of points possible, as progress only.
3. **Finding personal data is not a violation.** A PII field in a model or schema is *Informational*.
4. **Missing code is not a missing control.** Consent, deletion or rights may live in another service. Absence is *Needs Review*, never *Failed*.
5. **Evidence, not keywords.** A match inside a comment, docstring, test fixture, string literal or documentation never proves a safeguard exists, and never counts as a violation in production code.
6. **No AI in v1.** Detection is deterministic only.
7. **Privacy of output.** Never store, log or export:
   - secret values;
   - personal values found in code;
   - full file contents.

   Store only file path, line, rule, category and a **masked** snippet of at most 120 characters, with values replaced by `***`. Tokens are used only for cloning and are never stored.
8. **Never test leaked credentials** against providers (no live validation calls). Classify by pattern, location and git history only.
9. **Semgrep registry rules must not be used.** Their licence does not allow commercial SaaS use. Use Tree-sitter with our own rules. The Semgrep engine with our own rules is allowed only after a licence check.

## 1. Pipeline

| Step | What happens | Progress text |
|---|---|---|
| 1 Validate | Check URL, access and branch; clone shallow (depth 50); size limits | "Connecting to repository" |
| 2 Inventory | Languages, frameworks, manifests; mark test, vendor and generated paths | "Reading project structure" |
| 3 Parse | Tree-sitter syntax trees for supported languages (Python, JS/TS, Java, Go first) | "Reading code files (X of Y)" |
| 4 Detect | Secrets (Gitleaks), PII fields (Presidio and name dictionary), rule queries on syntax trees | "Checking for security issues" |
| 5 Classify | Outcome, severity and confidence for each instance, with the context adjustments below | "Classifying findings" |
| 6 Score | `points.compute` (existing) | — |
| 7 Report | Findings with evidence, law references, fix and GitHub deep link | "Generating report" |

Unsupported languages produce **Not Tested** with the reason "Language not supported yet". They never pass.

## 2. Code context (fixes the keyword problem)

Every match is tagged with a context:
- `code`: an executable statement;
- `comment`, `string` or `docstring`;
- `test`: `test/`, `tests/`, `__tests__`, `*_test.*`, `*.spec.*`, fixtures;
- `example`: `docs/`, `examples/`, `samples/`, `*.md`;
- `vendor` or `generated`: `node_modules`, `vendor/`, `dist/`, `build/`, `*.min.js`, lock files.

Rules:
- Only `code` in production paths can produce **Failed**.
- In `test` or `example` paths, a finding is downgraded one severity level and never exceeds Major. The exception is a real-format secret, which stays at its severity.
- `comment`, `string` and `docstring` matches never prove a safeguard. They are ignored for pass evidence.
- `vendor` and `generated` paths are skipped and counted in scan details.

## 3. Categories and checks (v1 = Phase 1, marked P1)

| Category | Check ID | Check | Outcome rules | Severity | DPDP ref |
|---|---|---|---|---|---|
| Security safeguards | REPO-SEC-001 (P1) | Hard-coded secret in production code or config | Failed | Critical when it matches a real provider format outside test paths; Major otherwise | s.8(5), Rule 6 |
| | REPO-SEC-002 (P1) | Secret present in git history only | Failed | Major: rotate the secret and purge history | s.8(5) |
| | REPO-SEC-003 (P1) | Weak password hashing (MD5, SHA1, unsalted SHA-256) applied to a password-like variable | Failed | Critical | s.8(5), Rule 6(1)(a) |
| | REPO-SEC-004 (P1) | Strong hashing (bcrypt, argon2, scrypt, PBKDF2) in the password flow | Passed when found in a `code` context | — | s.8(5) |
| | REPO-SEC-005 (P1) | TLS verification disabled (`verify=False`, `rejectUnauthorized:false`) | Failed | Major | s.8(5) |
| Logging | REPO-LOG-001 (P1) | Personal identifier variable passed to a logger or print at info level or above | Failed | Critical when Aadhaar, PAN, passport or bank data; Major for email or phone; Minor at debug level | s.8(5), Rule 6 |
| Personal data collection | REPO-PD-001 (P1) | Inventory of PII fields in models, schemas and DTOs | Informational | — | s.5, s.6 |
| | REPO-PD-002 (P1) | Sensitive identifiers (Aadhaar, PAN) stored without encryption or masking markers nearby in code | Needs Review | Major | s.8(5) |
| Third-party sharing | REPO-TP-001 (P1) | Analytics, ads or crash SDKs in manifests | Informational, listed by name | — | s.6, s.8(2) |
| | REPO-TP-002 (P3) | PII variable flows into a third-party SDK call | Needs Review | Major | s.8(2) |
| Consent | REPO-CON-001 (P2) | Consent capture and record model: a table or model with timestamp and purpose | Passed when found in `code`; otherwise Needs Review | Major | s.6, Rule 3 |
| | REPO-CON-002 (P2) | Consent withdrawal route (endpoint or handler) | Passed or Needs Review | Major | s.6(4) |
| Retention and deletion | REPO-RET-001 (P2) | Deletion or erasure endpoint, or scheduled purge job | Passed or Needs Review | Major | s.8(7), Rule 8 |
| Data principal rights | REPO-DPR-001 (P2) | Access, correction and erasure handlers; grievance route | Passed or Needs Review | Major | s.11–s.13 |
| Children's data | REPO-CHD-001 (P2) | Age or date-of-birth field present without age-gate or parental-consent logic | Needs Review | Major; **Not Applicable** when no age or DOB fields exist | s.9 |

A check that cannot run (parse failure, unsupported language) is **Not Tested**. It is never treated as passed.

## 4. Finding record (stored)

```json
{
  "rule_id": "REPO-LOG-001",
  "category": "Logging",
  "outcome": "Failed",
  "severity": "CRITICAL",
  "confidence": "High",
  "file": "src/services/customer.py",
  "line": 142,
  "context": "code",
  "pii_category": "aadhaar",
  "snippet_masked": "logger.info(\"user %s\", ***)",
  "method": "syntax-tree",
  "ref": ["s.8(5)", "Rule 6"],
  "remediation": "Mask or remove the identifier before logging",
  "link": "https://github.com/<owner>/<repo>/blob/<sha>/src/services/customer.py#L142"
}
```

Group findings by rule. The report shows one finding per rule with N instances, so 400 log lines do not become 400 findings.

## 5. UI

- Report the **Findings** tab, as for websites: title, severity, DPDP section badge, the law text, the fix, and instances with file:line links to GitHub at the scanned commit.
- Add a **"What we found in this code"** grid, like the website's:
  - languages and files read;
  - personal data fields found, by category;
  - secrets;
  - logging of personal data;
  - password hashing;
  - third-party SDKs;
  - consent, deletion and rights handlers found or not found;
  - skipped paths.
- Show a per-category progress line ("Security 18 of 25 points") as information only.
- No release gate in the UI. The gate stays in the CLI and future pull request checks.

## 6. Phases

1. **P1 accuracy:**
   - Tree-sitter parsing and the context tagging from section 2;
   - SEC-001 to 005, LOG-001, PD-001/002, TP-001;
   - the finding record and the UI from section 5.
2. **P2:** CON, RET, DPR and CHD checks (handler detection in route definitions for FastAPI, Flask, Django, Express, Spring).
3. **P3:** data flow within a file, then across files (source → sink); TP-002.
4. **P4:** pull request checks (GitHub App or Action), scheduled rescans, alerts when a check regresses.

## 7. Acceptance tests (local fixtures only)

Add `tests/fixtures/repo/{good,bad,tricky}`:
- **tricky:**
  - the word "consent" or "encrypt" only in comments → no pass;
  - `md5` inside a string or comment → no fail;
  - a secret in `tests/fixtures` with a dummy value → not Critical;
  - Aadhaar logged at debug level in a test → not Failed.
- **bad:**
  - an AWS-format key in `config.py`;
  - `hashlib.md5(password)`;
  - `logger.info(aadhaar)`;
  - `verify=False`

  Each must produce the expected Failed finding at the correct line.
- **good:** bcrypt, masked logging, a consent model, a deletion endpoint → the expected Passed results.
- Stored report and logs contain no secret or PII values (assert on a canary value).
- The score is computed only by `points.compute`, with no new score function.
- Unsupported language → Not Tested; more than 25% unscorable → no score.
