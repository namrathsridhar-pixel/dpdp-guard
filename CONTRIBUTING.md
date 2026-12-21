# Contributing to DPDP Guard

Thank you for helping. DPDP Guard checks websites, code repositories and databases against India's Digital Personal
Data Protection Act 2023 and the DPDP Rules 2025. It is an engineering aid, **not legal advice or certification**, and
every change must keep it that way.

## Ground rules

These rules are not optional. A pull request that breaks one will not be merged.

- **No personal data, no secrets.** Never store, log or export cookie values, credentials, tokens, query strings, raw
  network bodies, form field values, full page HTML, or database connection strings or passwords. Tests and fixtures
  use synthetic data only (for example, Aadhaar numbers that fail the Verhoeff checksum).
- **Local fixtures only.** Tests never reach live websites, live repositories or customer databases.
- **No compliance claims.** Never say a system "is compliant" or "certified". Never show penalty amounts. Keep the
  disclaimer on every report and export.
- **Cite the law.** Every rule points to a section of the Act and, where one applies, a Rule of the DPDP Rules 2025.
- **No model or vendor identifiers** in code, commit messages or pull requests.

See [SECURITY.md](SECURITY.md) for how to report a vulnerability, and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) for how
we treat each other.

## Set up

You need Python 3.11, 3.12 or 3.13 and Git. Chromium is installed by Playwright for website scans; Gitleaks is
optional (repository secret checks are marked *Not tested* without it).

Linux or macOS:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python -m playwright install chromium
pre-commit install
```

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
python -m playwright install chromium
pre-commit install
```

Run the app with the demo data: `scripts/demo.sh --reset` (Linux) or `.\scripts\demo.ps1 -Reset` (Windows), then
open <http://127.0.0.1:8000>.

## Check your change

```bash
scripts/check.sh          # lint, format check, type check, fast tests
scripts/check.sh --all    # the same, plus slow tests (browser, PDF, benchmarks)
```

Or run the pieces yourself:

```bash
ruff check .
ruff format --check .
mypy
pytest -m "not slow"
pytest                    # full suite, about 6 minutes
```

Every test must pass before you open a pull request. If you change scanner behaviour, also run the accuracy benchmark
(`scripts/refresh-accuracy.sh`) and say in the pull request how the tuning numbers moved. The published blind result
is measured once and never re-tuned against.

## Commit style

- One topic per commit, written as `Area: what changed, in plain words`, for example
  `Website: read privacy notices published as PDFs` or `Database: never sample credential columns`.
- Use the present tense and say what the user sees, not how the code does it.
- Keep commits small enough to review. Tooling, formatting and behaviour changes go in separate commits.
- Do not rewrite shared history (`main`, `feat/*`). Never force-push a branch someone else uses.

## Add or change a rule

Rules live in `rulepack/`. The full guide, with an example, is in [docs/dev/rule-pack.md](docs/dev/rule-pack.md). In
short:

1. Find or add the legal duty in `rulepack/obligations.yaml` (ID, theme, citation, effective date and a verbatim quote
   from the Gazette text).
2. Add the rule to `rulepack/rules.yaml`: `id`, `target`, `title`, `severity`, `confidence`, `obligations`, `ref`,
   `rationale` and `remediation`.
3. Implement the check in the matching scanner under `src/dpdp_guard/scanners/` and, for code rules, add fix examples
   to `rulepack/fixes.yaml`.
4. Add a test with a local fixture that shows the rule firing, and one that shows it staying quiet on safe input.
5. Bump `rulepack/VERSION` and the `version` field in `rules.yaml` together. The validator in
   `src/dpdp_guard/packcheck.py` rejects a pack whose citations, references or versions do not line up, and the tests
   run it.

## Report a false positive

Open an issue with the **False positive** template. Include the rule ID, a minimal synthetic snippet that reproduces
it, and what you expected. Never paste real personal data, secrets or private URLs.
