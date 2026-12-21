## What this changes

<!-- One or two sentences, in plain words: what a user will see differently. -->

## Why

<!-- Link the issue, spec section or legal reference. -->

## How it was tested

- [ ] `ruff check .`, `ruff format --check .` and `mypy` pass
- [ ] `pytest` passes (full suite, including slow tests, if scanners or reports changed)
- [ ] New or changed rules have a firing test and a quiet test on local fixtures
- [ ] Accuracy benchmark rerun if scanner behaviour changed (paste the tuning numbers below)

## Safety checklist

- [ ] No personal data, secrets, tokens, cookie values, query strings, form values or page HTML are stored, logged or exported
- [ ] Tests use local fixtures only, never live websites or customer systems
- [ ] No claim of compliance or certification, no penalty amounts, and the disclaimer is still shown
- [ ] Rule changes cite a section of the Act and, where one applies, a Rule of the DPDP Rules 2025
- [ ] `CHANGELOG.md` updated under *Unreleased*
