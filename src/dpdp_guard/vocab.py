"""One vocabulary everywhere (brief §6.2). Screens, PDF, API and docs use these words and no others.

The engine keeps its stored outcome names (Passed, Failed, Needs Review, Not Tested, Not Applicable) so historical
snapshots stay readable; every label shown to a person goes through this module.
"""

from __future__ import annotations

# v3: verdicts say what was met, never "compliant": a scan cannot certify compliance.
VERDICT = {"bad": "Not met", "warn": "Needs decision", "good": "Met in the areas checked", "none": "Not assessed"}
CRITERION_STATUS = ["Met", "Not met", "Needs review", "Partly checked", "Not checked"]
CHECK_RESULT = {
    "Passed": "Passed",
    "Failed": "Failed",
    "Needs Review": "Needs review",
    "Not Tested": "Not tested",
    "Error": "Not tested",
    "Excluded": "Not tested",
    "Not Applicable": "Not applicable",
    "Informational": "For information",
    "Applicability Unknown": "Not tested",
}
STATE_RESULT = {
    "fix": "Failed",
    "review": "Needs review",
    "done": "Passed",
    "cleared": "Passed",
    "untested": "Not tested",
    "excluded": "Not applicable",
    "info": "For information",
    "unknown": "Not tested",
}
SEVERITY = ["Blocker", "Critical", "Major", "Minor"]
CONFIDENCE = ["Confirmed", "Likely", "Possible"]
RETIRED = ["To fix", "Gap", " pts"]  # leftovers from earlier screens; tests keep them out of rendered pages

GLOSSARY = [
    (
        "Verdict",
        "The one-line answer for a scan or a product: Met in the areas checked (every area checked meets the "
        "requirements), Not met (at least one area has a failed check) or Needs decision (no failures, but some checks need a "
        "person or a rescan). It always covers only what was checked, and it is never a certification.",
        ["Met in the areas checked", "Not met", "Needs decision"],
    ),
    (
        "Criterion",
        "One of ten areas of the DPDP Act and Rules that people ask about, such as Privacy notice or Security "
        "safeguards. Every check belongs to one criterion.",
        [],
    ),
    (
        "Criterion status",
        "How a criterion did on a scan: Met (every check passed), Not met (a check failed), Needs review "
        "(nothing failed, a person must decide), Partly checked (some checks passed, others could not run) or "
        "Not checked (no check could run).",
        CRITERION_STATUS,
    ),
    (
        "Check",
        "One automated test with a rule ID (for example WEB-CON-001), linked to the Act section and the Rules 2025 "
        "clause it supports.",
        [],
    ),
    (
        "Check result",
        "Passed (positive evidence), Failed (a confirmed problem), Needs review (a signal a person must judge), "
        "Not tested (it could not run, so it never counts as passed) or Not applicable (a condition rules it out).",
        ["Passed", "Failed", "Needs review", "Not tested", "Not applicable"],
    ),
    (
        "Severity",
        "How much harm a failed check could cause: Blocker, Critical, Major or Minor. Issues to fix are counted as "
        "critical (Blocker and Critical), major and minor. "
        "Penalty amounts are never used.",
        SEVERITY,
    ),
    (
        "Confidence",
        "How sure the evidence is. Only Confirmed evidence can produce Failed. Likely and Possible evidence "
        "produce Needs review.",
        CONFIDENCE,
    ),
    (
        "Areas met",
        "How many of the 10 areas of the DPDP Act and Rules are Met on a scan. Every report lists all 10, each with "
        "one state: Met, Not met, Needs review, Partly checked, Not checked or Not covered by this scan type. An area "
        "that no scan can test and where all your answers fit the law says Answered, keep your documents ready. It is "
        "counted apart, never as met.",
        [],
    ),
    (
        "Issues to fix",
        "Failed checks, counted by severity: critical, major and minor. Items that need review are counted separately.",
        [],
    ),
    (
        "Clear result",
        "A check that gave Passed or Failed. Checks that need a person to review, or could not run, are not clear.",
        [],
    ),
    (
        "Release gate",
        "Pass, Fail or Insufficient evidence for the scope that was scanned. Used in CI to block a release.",
        ["Pass", "Fail", "Insufficient evidence"],
    ),
    (
        "Legal requirement",
        "One duty of a Data Fiduciary in the Act or Rules, with its verbatim Gazette text and the date "
        "it applies from.",
        [],
    ),
    (
        "Data register",
        "Your own list of the personal data you hold: category, purpose, legal basis, retention and who "
        "receives it. Scans compare it with what they find.",
        [],
    ),
    (
        "Policies",
        "What your organisation does that no scan can see: requests and complaints, consent, security, breach, "
        "deleting. Each answer is a fact: a date, a name, a number or a document. Checked against the law and against scans.",
        [],
    ),
    ("Finding", "Evidence that a check failed or needs review, with where it was seen, the law and the fix.", []),
    (
        "Readiness",
        "For a product or the whole organisation: the share of assessed criteria that are Met, across its "
        "website, repository and database scans.",
        [],
    ),
    (
        "Applies from",
        "The date a legal requirement takes effect. Most apply from 13 May 2027. Consent managers can "
        "register from 13 November 2026.",
        [],
    ),
]


def result(outcome: str) -> str:
    """Plain-language label for a check outcome."""
    return CHECK_RESULT.get(outcome, outcome)


def state(st: str) -> str:
    """Plain-language label for a finding state."""
    return STATE_RESULT.get(st, st)


# Switched off in v3 (DPDP_SHOW_SCORE=1 brings them back to the glossary): the score's own terms.
SCORE_TERMS = [
    (
        "Compliance score",
        "0 to 100: points earned by passed checks out of the points of checks that passed or failed. "
        "Shown with a grade from A to E. It is not a certification.",
        [],
    ),
    (
        "Grade",
        "A (90 and above), B (75), C (60), D (40), E (below 40). A Critical or Blocker failure caps the grade at C.",
        ["A", "B", "C", "D", "E"],
    ),
    (
        "Coverage",
        "The share of applicable checks that gave a clear Passed or Failed result. Below 80% the score is "
        "Provisional and shows the range it could still move within.",
        [],
    ),
    (
        "Provisional",
        "A score based on fewer than 80% of the checks. It shows the lowest and highest score it could reach "
        "once the rest are decided.",
        [],
    ),
]
