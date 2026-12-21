# Found during cleanup

Issues noticed while bringing the repository up to standard on `chore/repo-standards`, redone on `chore/repo-standards-2` after the product v2 merge (2026-12-21). None is fixed
here, because that branch must not change behaviour. Each needs its own small change and test.

| # | Where | What | Impact | Suggested fix |
|---|---|---|---|---|
| 1 | `bench/perf.py`, `make_repo(root, files, seed=3)` | The `seed` argument is never used: the function built a `random.Random(seed)` and never read it (Ruff F841; the unused variable was removed in the tooling commit). | Low. The generated benchmark repository is already deterministic, but callers may think a different seed gives a different repository. | Remove the parameter, or use the generator where the file mix is chosen. |
| 2 | `tests/e2e/test_accuracy_benchmark.py` | The published `blind` section is popped from `accuracy.json` before the comparison and never checked. | Low. A hand edit to the blind result would not fail any test. | Assert that `blind` exists and still records rule pack 1.10.0, commit `041f710`, 132 cases. |
| 3 | `pyproject.toml` | The package version is still `1.9.0`, while the rule pack is `1.11.0` and product v2 has shipped many features. | Low. `pip show dpdp-guard` and the Docker image report an old version. | Bump the version when product v2 is released and tag it; record it in `CHANGELOG.md`. |
| 4 | `pyproject.toml` description | "readiness scanner for code and websites" leaves out databases. | Cosmetic, shown on package indexes. | "for websites, code repositories and databases". |
| 5 | `src/dpdp_guard/app.py` and others, 40 `except Exception` blocks | Broad exception handlers (Ruff BLE001, not enabled). Several are deliberate (a failing page must not stop a scan), but some may hide real errors. | Unknown; needs a review per site. | Narrow each to the expected exception or log it, one module at a time. |
| 6 | `raise` inside `except` (Ruff B904, ignored) | Re-raised errors drop the original cause in several places. | Debugging only: tracebacks are shorter than they could be. | Add `from e` (or `from None` where the cause would leak details) and enable B904. |
| 7 | Date handling (Ruff DTZ, not enabled) | `date.today()` and naive `datetime` are used for effective dates and retention ages. | Edge cases near midnight IST on a server set to UTC. | Use one clock helper with `Asia/Kolkata`, and test the boundary. |
| 8 | CI on Windows | The suite passed on the owner's Windows laptop (`docs/dev/verification.md` §4), but GitHub's Windows runners have no Chromium and Gitleaks preinstalled and may differ. | Possible red CI on Windows on the first run. | Watch the first run; fix or mark platform-specific tests. |
| 9 | FastAPI route handlers in `app.py` (70) | No docstrings. They were left out on purpose: FastAPI shows a handler's docstring on `/docs` and in `openapi.json`, so adding them changes the API description. | None today. | Add them in a change that also reviews `/docs` exposure. |
