# Website scanner: link depth, withdrawal and revisit journeys, Hindi and Kannada fixtures

Branch `feat/website-journeys-v2`, based on `feat/scanner-reliability-v2` at `55d08f9`. Files changed:
- `scanners/website.py` and `scanners/website_rules.py`
- the website fixtures and `tests/e2e/test_website_journeys.py`
- this document

## Link depth

- **How discovery works:** pages are discovered breadth-first from the start page and the sitemap, and the queue stays in priority order. Discovery stops at `max_depth` links from the start page.
  - `settings["max_depth"]` defaults to 4 and is capped at 10. Scan modes already pass 2, 4 or 6 (`modes.website`).
- **Loops:** URLs are de-duplicated after normalisation, so a page linking back to the home page or to itself is never revisited.
- **Out-of-depth links:** they are never queued. Their count is recorded as `observations.scope.beyond_depth`.
- **Over the page or time limit:** these pages are recorded under `omitted`, as before.
- **Unchanged:** host restrictions, page budgets, the time reserve for consent tests, and exclusions.
- **New observation fields:**
  - `settings.max_depth`
  - `scope.beyond_depth`
  - `pages[].depth`

## Revisit after a saved Reject (`journeys.revisit`)

After a confirmed Reject, the scanner opens a new tab in the same browser profile and loads the start page again.

| Observation | WEB-CON-004 instance (journey `revisit`) |
|---|---|
| An optional service is requested on return | Failed (high confidence, with the host as evidence) |
| No optional service, banner stays hidden | Passed |
| The banner appears again (the choice was not remembered) | Needs Review |
| The revisit could not complete | Needs Review |
| Not run (time budget) | No instance |

## Withdrawal after an approved Accept (`journeys.withdraw`)

The withdrawal journey runs **only** when the Accept journey is approved (the existing `accept_journey` opt-in). Otherwise it is recorded as `not_run` and adds nothing to the score.

Steps, in a fresh, isolated browser context:
1. Click Accept inside the banner.
2. Find a visible link or button whose text names consent settings. A submit button inside a form is never clicked.
3. Click it, then check the page is still within the approved hosts.
4. Click an unambiguous refusal control in the reopened choices.
5. Reload and observe network requests.

| Observation | WEB-CON-004 instance (journey `withdraw`) |
|---|---|
| An optional service is requested after withdrawal (immediately or after reload) | Failed |
| None, and the choice was confirmed | Passed (with the number of steps) |
| No withdrawal control, no unambiguous refusal, a click that could not be made, or the control left the site | Needs Review, with the reason |

The rule is WEB-CON-004: Act s.6(1), s.6(4) and s.6(6); duties C1 and C3. No new rule ID was needed.

## Hindi and Kannada fixtures

Located in `tests/fixtures/website/hindi` and `tests/fixtures/website/kannada`: a start page, a notice page, and a registration form that is never submitted.

| Behaviour | Hindi | Kannada |
|---|---|---|
| Notice discovered | Yes, by the Hindi link text (dictionary) | Yes, by the `/privacy.html` path only |
| WEB-NOT-001 (notice route) | Passed | Passed or Needs Review |
| Notice wording checks (NOT-002/003/004) | Needs Review or Passed; never Failed | Never Failed |
| WEB-NOT-006 (language) | Passed (an Eighth Schedule language) | Passed or Needs Review |

Wording checks on unsupported languages return Needs Review, never Failed: missing wording is not a violation.

## Integration needs (shared files I did not change)

1. **`rulepack/dictionaries/website_v1.yaml`:**
   - Add a `withdraw_labels` list. The labels are temporarily in `website.py` as `WITHDRAW_LABELS`.
   - Add Kannada words to `notice_link` (`ಗೌಪ್ಯತೆ`, `ಗೌಪ್ಯತಾ`), `reject_labels` (`ತಿರಸ್ಕರಿಸಿ`) and `accept_labels` (`ಒಪ್ಪಿಕೊಳ್ಳಿ`).
   - Add Hindi and Kannada phrases for the notice sections (`withdrawal`, `rights`, `board`).

   Until then, Kannada notices are found only by URL path, and non-English wording stays Needs Review.
2. **`modes.py` / `report.py`:** no change needed. `max_depth` is already passed from the mode. The Accept opt-in (`accept_journey`) also gates withdrawal; the scan form's text should say so.
3. **Report and UI:** the Scan evidence tab lists journeys generically, so `revisit` and `withdraw` show without changes. A label map (`withdraw` → "Withdraw consent", `revisit` → "Return visit") would read better.
4. **Accuracy corpus (`bench/corpus.py`):** add withdrawal and revisit scenarios using the new observation fields.

## Tests

- `tests/e2e/test_website_journeys.py` (7 browser tests on local sites):
  - withdrawal and revisit passing on a site that honours them
  - tracking after withdrawal failing
  - a refusal remembered only for the session going to review
  - withdrawal needing the Accept opt-in and never guessing
  - link depth with loops
  - the Hindi site
  - the Kannada site
- Existing website, browser, classification and benchmark tests are unchanged and pass.
