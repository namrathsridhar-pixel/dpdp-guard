# Website Scan V1 — implementation record

> **Status:** Implemented · **Created:** 2026-12-18 · **Last updated:** 2026-12-18  
> Implementation record.  
> Written before v3: where it mentions a score, grade or the Overview page, see 12-v5.md for what is shown today.

Source requirement: *DPDP Guard Website Scan V1* (WS-01 to WS-10, AC-01 to AC-20).
Code: `src/dpdp_guard/scanners/website.py` (collector), `src/dpdp_guard/scanners/website_rules.py` (pure evaluator),
`rulepack/dictionaries/website_v1.yaml` (versioned word lists and limits), `templates/_website.html` (report view).

## Design

```
URL --prepare_url--> Collector (Chromium, route guard per journey) --> observations
observations --website_rules.evaluate--> 24 rules x instances --> summaries, reviews, rule counts
summaries --to_engine--> only High-confidence Failed instances become DPDP engine findings
```

* The collector only observes. It never decides an outcome. The evaluator is pure, so every rule is tested offline
  from recorded observations (`tests/fixtures/website/obs_good.json`).
* Each instance has: rule_id, rule_version, page, component, journey, applicability, expected, observed,
  evidence, outcome, reason, confidence, severity and limitation. `validate()` rejects three things: a Passed result
  with no evidence, a Failed result below High confidence, and Not Applicable with no reason.
* Rule summary precedence: Failed > Error > Not Tested > Needs Review > Passed. Informational and Not Applicable
  never produce a pass.
* Rules whose summary is not Passed or Failed are reported to the engine as *skipped*, so they are never counted
  as checked. The report keeps a `website` section with schema `website-v1`. The report schema is
  `dpdp-guard-report/2.0`.

## Requirement → change

| ID | What was built |
|---|---|
| WS-01 | Website settings form (page limit, notice URL, paths to skip, Accept approval, skip preferences) with server field errors and kept values. Hidden idempotency key: a duplicate submission within 24 h returns the same run. Roles use the existing RBAC policy (`scan.run`, `source.manage`). Sources store website settings. |
| WS-02 | `prepare_url` defaults to HTTPS, keeps the path, drops the fragment, and rejects credentials, sensitive query keys, bad schemes and bad IDNA. `destination_decision` blocks private, loopback, link-local, metadata, CGNAT, reserved and IPv4-mapped IPv6 addresses for every request. Main-frame navigation is limited to the approved host and its www variant. TLS is validated by the browser. Redirects, requests per journey, page timeout and the total time budget are bounded. Timeout, TLS, DNS, challenge, HTTP error, non-HTML and out-of-scope results are typed page errors, never the intended page. |
| WS-03 | 10 pages by default, capped at 25; the start page counts. The report gives discovered, attempted, inspected, failed and omitted counts, plus exclusions and blocked destinations. Linked and inline notices are found without a length threshold, and short form-level notices are tied to their form. PDFs are recorded as uninspected candidates. No screenshots, page HTML, cookie values, query strings or field values are stored. |
| WS-04 | Before-choice, Reject, Accept (only when approved) and Preferences journeys each run in a fresh browser context. Requests are captured immediately after the action and after a reload. A click counts only if the banner closes, and an unconfirmed click is never Passed. Clicks stay inside the banner. Buttons inside page forms are never clicked and forms are never submitted. |
| WS-05 | Progress messages come from worker events and are stored as `scans.detail`, then polled by the progress page. Run states are Queued, Running, Completed, Partial and Failed. Report `run_state` values are `complete`, `partial` and `failed`. |
| WS-06 | The 24 rules in `rulepack/rules.yaml`. Severities follow the spec defaults. `mapping` is `required_technical` for SEC-001, CON-001 and CON-004 (the only proof rules) and `supporting` for the rest. |
| WS-07 | Each form's field categories are compared with the form's own inline notice and the linked notice. Specific category wording passes. Generic wording or no match creates a review item for each field. |
| WS-08/09 | Outcome contract and precedence as above. Confidence below High turns Failed into Needs Review. |
| WS-10 | Report tab "Website evidence": scope counts first, then the highest confirmed severity, review count, untested count, all 24 rules with outcome filters and per-instance evidence, consent journeys and pages. Website-only scans use model 3.0. No legal grade is assigned. CLI prints the website summary. Exit 0 = workflow finished with no gate breach (stated as not a compliance statement), 1 = gate breach, 2 = partial or failed. Rescans are linked through `parent_id`. A comparison marks a website finding fixed only if its page was inspected again and the rule passed there. |

## Defaults and limits (`website_v1.yaml`, environment overrides)

| Setting | Default | Override |
|---|---|---|
| Pages per run (start page included) | 10 | form/source setting, `DPDP_MAX_PAGES` |
| Page cap | 25 | `DPDP_WEB_PAGE_CAP` |
| Page timeout | 30 s | `DPDP_WEB_PAGE_TIMEOUT` |
| Total time budget | 300 s | `DPDP_WEB_TIME_BUDGET` |
| Observation window after a consent action | 2 s | `DPDP_WEB_OBSERVE_MS` |
| Redirects | 5 | — |
| Requests per journey | 600 | — |
| Sitemap URLs read | 200 | — |
| Accept journey | off (needs approval) | setting |
| Preferences journey | on | setting |
| Private destinations | refused | `DPDP_ALLOW_PRIVATE=1` (isolated testing only) |

## Migration, compatibility and rollback

* SQLite: the `scans` table gains `detail` and `idem` columns through the existing additive migration loop. No data
  is rewritten. Older reports still render: the website tab appears only when `report.website.rules` exists.
* `inventory.website` keeps its earlier keys (`privacy_url`, `banner_location`, `banner_buttons`, `reject_flow`,
  `pages`, `trackers`, `cookies`, `forms`, `headers_present`) for existing screens and integrations. `screenshot`
  is no longer produced.
* `meta.run_state` changes from `complete | incomplete` to `complete | partial | failed`. Integrations that tested for
  `== "incomplete"` should test `!= "complete"`. Exit codes are unchanged.
* Rule pack is now 1.6.0: website severities were aligned and the `mapping` field was added.
* Rollback: revert the commit. The two added columns are ignored by older code. Reports produced by V1 keep a
  `website` section that older templates ignore.

## Acceptance criteria coverage

| AC | Covered by |
|---|---|
| AC-01 | `test_prepare_url_ac01`, `test_field_errors_ac01` |
| AC-02 | `test_viewer_cannot_start_website_scan_ac02`; scope, tampering and revocation in `test_rbac2.py` (AC-08, AC-13, AC-14 there) |
| AC-03 | `test_idempotent_submit_and_settings_saved_ac03`; linked rescans in `test_rbac2.py::test_ac03_*` |
| AC-04 | `test_private_and_metadata_addresses_blocked_ac04`, `test_destination_decision_ac04`, `test_redirect_outside_approved_hosts_is_not_the_intended_page`, `test_ac04_invalid_certificate_never_passes_transport` |
| AC-05 | `test_page_limit_counts_start_page_and_reports_omitted`; replay check in `test_compliant_fixture_reject_accept_preferences` |
| AC-06 | `test_unreachable_site_is_failed_and_every_rule_errors`, `test_secondary_http_500_is_partial`, offline state tests |
| AC-07 | `test_ac07_inline_notice_pdf_and_unrelated_long_page` |
| AC-08 | `test_ac08_word_traps_do_not_change_outcomes`, `test_precedence_ac08` |
| AC-09 | `test_ac09_category_specific_matching`, `test_not002_reconciliation_ws07`, `test_low_confidence_cannot_fail_ac09` |
| AC-10 | `test_compliant_fixture_reject_accept_preferences`, `test_con004_reject_journey_ac10` |
| AC-11 | `test_con001_before_choice` (unclassified → review), `test_con004_reject_journey_ac10` |
| AC-12 | `test_con003_preselected_consent_ac11`; no POST reaches the fixture server in the browser tests |
| AC-13 | `test_ac13_generic_contact_and_nominee_keyword_do_not_prove` |
| AC-14 | Positive, negative and indeterminate fixtures per rule in `test_website_v1.py`; `test_rule_catalogue_is_consistent` validates the 24 IDs |
| AC-15 | `test_only_failed_reach_engine_and_untested_are_skipped`, `test_ac15_ac18_failures_stay_visible_and_markup_is_escaped` |
| AC-16 | `test_ac16_website_only_has_no_percentage_penalty_or_certificate` |
| AC-17 | `test_comparison_needs_the_page_rechecked_ac17` |
| AC-18 | `test_persisted_section_has_no_page_text_or_query_strings`, `test_excerpt_masks_personal_values`, markup escaping test |
| AC-19 | `test_cli_exit_codes_ac19` (0, 1, 2); repository-only and historical rendering covered by the existing suite |
| AC-20 | `test_repo_plus_failing_website_is_partial_ac20` |

## Known limitations

* **DNS rebinding.** The destination check resolves DNS just before the browser connects. A hostile resolver could
  answer differently in between, so run scan workers behind an egress policy that blocks private ranges.
* **PDF notices** are recorded but not read in V1.
* **Login walls and bot challenges** are detected only through challenge phrases in the dictionary. Unknown
  challenge pages may be inspected as normal pages.
* **Legal mappings** in `website_v1.yaml` are marked `legal_review: draft`.
* **Language.** Notice wording is analysed in English. Absence in a non-English notice is a review item, not a failure.
* **Read permissions.** Per-source read permissions for status, evidence and reports arrive in RBAC phase 4.
* **Tracker classification.** The service list is a versioned dictionary. Unknown third parties are listed as
  third-party hosts, not as trackers.
* **Security headers.** Only the landing response is evaluated, and only for presence, not effectiveness.

## Website readiness integration

[Model 3.0](06-points.md) replaces both the earlier nine-rule indicator and blended readiness points. The 24 checks comprise 17 potentially scored rules and seven inventory rules. Missing phrases in a readable notice require review. Missing prerequisites prevent a test. Explicitly captured empty header sets differ from unavailable headers. Reject needs a confirmed choice, network evidence and observation after reload. Review decisions are bound to an exact instance in one scan. Only matching technical snapshots can produce a delta.

Rule pack 1.7.0 carries the impact rationale next to each citation. A configured HTTP form that collects personal data is Critical. A plain HTTP landing page alone is Major. Neither requires submitting a form.
