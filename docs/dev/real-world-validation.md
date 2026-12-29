# Real-world validation

> **Validation record from 20 December 2026**, kept as history. The scores and "Public check" wording below are as
> the app showed them then; the check results are what matters and still hold for the same rule pack.

Scans of public repositories and public websites on the owner's Windows laptop (20 Dec 2026), run through the app in
a real Chromium browser (New scan form, Engineer persona, Standard mode). Every **Failed** result was reviewed by
hand against the evidence the report shows. Screenshots are kept outside the repository.

A scan cannot certify DPDP compliance. These results describe what the scanner saw on one day, not whether any of
these organisations complies with the law.

The names of the websites and repositories are left out on purpose. Website A is an IT company, B a broker, C and D are
payment companies, E and F deliver food. Library A is a client library, Service B a web application for staff records.

**In short.** 2 repositories and 6 websites. Before the fix, the two repositories had 54 Confirmed failures; all 54
were invented values in tests, mocks and docs (false positives). After the fix they have none, and those matches are
listed for review without counting in the score. The websites gave 4 Failed results, on Website C and Website D
(trackers before consent, no consent interface); all 4 were confirmed by hand. Four websites had fewer than half
of their checks decided, so their headline is now a range; the other two have no score (Website D partly complete,
Website F refused the scanner). Website E also blocked the scanner, with a challenge page.

## 1. Why this was done

Earlier real-world scans showed three credibility problems:

1. **Test and sample data counted as real.** Library A scored 64 with 47 Confirmed failures: 38 "validated
   identifiers" in `tests/` and `tests/mocks/` and 9 Gitleaks keys in `documents/*.md`. All of them are invented
   example values. Service B scored 84 with 7 Confirmed phone numbers, all in `test_*.py` files.
2. **An SDK judged as a service.** Library A is a client library. It was marked Needs review for "no consent
   records", "no withdrawal endpoint", "no deletion logic" and four rights endpoints: duties of the services that
   use it, not of the library.
3. **One big number on little evidence.** a public website of an open-source project showed "A 99" with 2 of 15 checks decided (13%).

And one failure: public repositories sometimes failed with "Repository not found".

## 2. What changed

| Problem | Change |
|---|---|
| Test and sample data | Files under `tests/`, `test/`, `spec/`, `mocks/`, `__mocks__/`, `fixtures/`, `examples/`, `samples/`, `docs/`, names like `test_*`, `*_test.*`, `*.test.*`, `*.spec.*`, `conftest.py`, and Markdown or reStructuredText documents never give Confirmed or Failed. Their matches are listed as **Needs review** in a separate **Test and sample data** group with the reason, and do not count in the score. Gitleaks matches there are labelled **example key** |
| Library or SDK | A repository with no route framework and a package manifest (`setup.py`, `pyproject.toml`, `setup.cfg`, a public `package.json`, `*.gemspec`, `*.nuspec`, `Cargo.toml [lib]`, a `composer.json` library) or a client-style name (`*-sdk`, `*-client`, `*-python`, …) is a **library**. Consent (CODE-CON-), rights (CODE-DPR-) and deletion (CODE-RET-001) checks are **Not applicable**, with the reason shown under "Does not apply here". Security checks still run |
| Low evidence | When fewer than half of the checks give a clear result, the headline is **Provisional** with the range (for example "15–100"), not one number: report, board PDF and home table |
| Needs review without a reason | Every Needs review shows **Why it needs review** in one line (all 56 rules), in the report, the PDF and the findings CSV |
| "Repository not found" | See §5 |

## 3. Repositories

| Repository | Type found | Before (earlier scan today) | After | Failed results reviewed by hand |
|---|---|---|---|---|
| Library A (182 files) | Library or SDK: no route framework, `setup.py` client name | **64**, 2 checks Failed, 47 Confirmed findings (38 in `tests/`, 9 in `documents/`) | **99 · Provisional** (5 of 8 checks decided, 63%), **0 Failed**. 47 matches under Test and sample data (38 identifiers, 9 example keys). 7 consent, rights and deletion checks Not applicable with the reason | None left. The 47 earlier failures were all invented values in tests, mocks and docs: **47 false positives removed** |
| Service B (1,453 files) | Service: a route of its web framework was found in one of its files | **84**, 1 check Failed, 7 Confirmed phone numbers | **99 · Provisional** (8 of 15, 53%), **0 Failed**. 7 matches under Test and sample data (`test_employee_request.py`, `test_employee_profile.py`). Consent and rights checks stay **Needs review** (a service) | None left. The 7 earlier failures were phone numbers in test files: **7 false positives removed** |

Needs review items left, with the reason the app now shows:

- Library A: CODE-SEC-005 (sensitive field names such as password, bank account and UPI ID, with no masking
  code in the library), CODE-SEC-006 (no access logging), CODE-SEC-007 (no log retention setting). Each is a
  reasonable question for an SDK, not a failure.
- Service B: CODE-CON-001/002 and CODE-DPR-001..004 (no consent model or rights endpoints recognised in this app;
  its framework provides some of these in the framework, which the scan does not read), CODE-SEC-007.

Observation, then fixed: Service B showed "Not compliant in 3 of 9 areas" although no code check failed. Those
three areas came from comparing the scan with the **Academy demo organisation's** data register and policy profile
(undeclared data types, unsigned processor contracts), which says nothing about someone else's code.

Owner decision (20 Dec 2026): register and policy checks run only on an organisation scan of one of the
organisation's own saved sources; any other repository or website scan is a **Public check** (DPDP rules only).
Rescan of Service B through New scan as the Engineer (scan `c7794d960e`, 28 s, 1,453 of 1,453 files): the header
reads "Repository scan · Public check", with the line "DPDP rules only. Not compared with your data register or
policy profile". Verdict **Needs decision: "No failures found. 3 areas still need a decision or a rescan"** (2 of 5
areas met; Consent, Security and User rights need review). No REG or POL check appears, no area is Not met, and the
score is unchanged (99, Provisional 67–100, 8 of 15 checks decided). That matches the hand review above: nothing in
the code failed, and the open questions are the consent and rights checks its framework may answer.

## 4. Websites

Standard mode, from the laptop in India, one scan each. "Decided" is the number of checks that gave a clear result.

| Website | Pages read | Decided | Headline now | Failed | Hand review of each Failed result |
|---|---|---|---|---|---|
| Website A | 32 (140 s) | 5 of 17 (29%) | **Provisional 33–100** | 0 | — |
| Website B | 50 (100 s) | 5 of 15 (33%) | **Provisional 35–100** | 0 | — |
| Website C | 12 (128 s) | 6 of 14 (43%) | **Provisional 29–83** (would have shown "64" before) | WEB-CON-001, WEB-CON-002 | **Confirmed.** Fresh browser, no clicks: requests to Microsoft Clarity, Google Analytics and Tag Manager, DoubleClick, Meta Pixel, LinkedIn, Segment and Bing before any choice. No cookie or consent control anywhere on the page (the only "accept" is part of an advertising strip) |
| Website D | 33 (124 s) | 5 of 14 (36%) | **No score**: scan partly complete (two of the site's own pages returned HTTP 500) | WEB-CON-001, WEB-CON-002 | **Confirmed.** Fresh browser, no clicks: Google Analytics, Tag Manager, DoubleClick, Meta Pixel and Mixpanel requested on the home page and on `/privacy`. No cookie or consent wording or control on the home page |
| Website E | 1 (12 s) | 1 of 13 (8%) | **Provisional 9–100** | 0 | — |
| Website F | 0 (4 s) | — | **No score**: "The scan failed" (page request refused) | 0 | — |

**False positives among Failed website results: none** (4 Failed results on 2 sites, all confirmed by hand). The
hand check confirms what was observed; whether a given tracker has another lawful basis is a legal question the
report leaves to a person.

Needs review, by reason (every one now shows "Why it needs review"): notice wording the scanner did not recognise
(rights, withdrawal route, Board complaint, nomination), a privacy or grievance contact with no route next to it, a
form page with no notice link nearby, and WEB-CON-001 where requests were seen but could not be classified.

Limitations seen:

- **Bot protection.** Website F loads in a normal browser but refused the scanner's browser: the scan failed and
  no score was shown (correct). Website E served a 107-character challenge page (HTTP 202); the scanner read it as
  a one-page site. Only a wide range is shown (9–100) and nothing failed, but the report does not yet say "blocked
  by bot protection". Follow-up: treat a near-empty HTTP 202 or challenge page as a failed page attempt.
- **Server errors on the site itself.** Website D returned HTTP 500 on two articles the scanner chose to
  read; the scan is marked partly complete and no score is given. Its Failed results are still listed.
- **Subdomains.** Website B links to its careers subdomain, which is outside the approved host and was not read.

## 5. "Repository not found" for public repositories

| Where | Result |
|---|---|
| Laptop, no token, web form: the public addresses of Library A and Service B | **Not reproduced**: both scanned (182 and 1,453 files) |
| Laptop, with an expired or invalid token | **Reproduced**: GitHub answers 401 even for a public repository, and the app showed "Repository not found or access denied" |
| URL variants (`/tree/main`, `#readme`, `?tab=readme`) | Git would fail on them, but the form rejects them before a scan starts, with a message |
| Cloud container | **Not tested**: this laptop has no Docker and this session had no access to the container |

Fix (our code): when a clone with a token is refused, the scanner retries once without the token. If the
repository is public the scan continues with a note ("GitHub refused the access token … the public repository was
read without it"); if it is private the error now says the token was refused rather than "not found". Verified live
on the laptop with an invalid token: Library A scanned, 182 files, with the note.
`tests/integration/test_repo_pr_mode.py::test_refused_token_falls_back_to_a_public_clone`.

## 6. Benchmark

Twelve labelled cases modelled on these repositories were added as a separate split, `realworld` (synthetic values
only): identifiers in `tests/`, `tests/mocks/*.json`, `examples/` and a Go `_test.go` file (expected Passed); a
Gitleaks key in a Markdown document (Passed) and one in source (Failed); an identifier in library source (Failed);
consent, deletion and access checks on an SDK (Not applicable); a service of that framework (Needs
review).

| Run | Result |
|---|---|
| Previous scanner on the 12 new cases | 5 false Failed (tests, mocks, examples, Go test, docs key), 1 false pass (access endpoint marked Not applicable) |
| New scanner on the 12 new cases | 12 of 12 as labelled: 2 true Failed, 0 false Failed |
| Tuning and held-out sets (512 cases) | Unchanged: 0 false Failed, the same 9 known misses (8 WEB-CON-005 left to review, 1 TypeScript phone) |
| Blind set (132 cases, measured 20 Dec 2026) | Kept as measured; not recomputed |

The new cases were written with the fix, so they are a regression guard, not a blind measurement.
