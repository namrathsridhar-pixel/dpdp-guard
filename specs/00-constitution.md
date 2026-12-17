# DPDP Guard — Constitution (non-negotiables)

These principles govern every spec, design and task. A change that violates one needs an explicit amendment here.

1. **Indicators, not verdicts.** The tool reports *technical compliance indicators* mapped to DPDP sections. It never claims "you are DPDP compliant". Every report carries the disclaimer and a manual-attestation checklist for non-technical obligations.
2. **Traceable rules.** Every rule has an ID, a DPDP Act / Rules citation, a rationale, a severity, and a remediation. No uncited rule ships.
3. **Privacy of the scanner itself.** Scans run locally / in the customer's CI. No source code or personal data leaves the machine. Data samples are processed in memory and never written to reports — only masked previews (e.g. `XXXX-XXXX-1234`).
4. **Developer-first.** Runs as a single CLI, finishes in CI time (< 5 min for a 500k LOC repo), produces SARIF so it plugs into GitHub/GitLab/SonarQube without custom glue.
5. **Deterministic and testable.** Same input → same findings. Every rule has positive and negative fixtures.
6. **Legal review gate.** The rule pack (DPDP mapping) is versioned separately and reviewed by a privacy lawyer before each release.
7. **Spec first.** No code without an approved spec entry; specs are updated in the same PR as behaviour changes.
