# The rule pack: rules, obligations and citations

The rule pack in `rulepack/` is the legal brain of DPDP Guard. Code decides *what was observed*; the pack decides *which
duty that observation is evidence for* and *which part of the law says so*. The pack is data, versioned on its own
(`rulepack/VERSION`), and validated every time it loads.

DPDP Guard reports technical indicators mapped to the law. It is not legal advice or certification, and nothing in the
pack may say a system "is compliant".

## Files

| File | What it holds |
|---|---|
| `rules.yaml` | Every check: what a scanner looks for, its severity, confidence, the duties it supports and its citation. |
| `obligations.yaml` | The register of legal duties of a Data Fiduciary, each with a verbatim quote from the Gazette text. |
| `fixes.yaml` | "How to fix" examples per language for code rules. Illustrative, never real identifiers or secrets. |
| `applicability.yaml` | Questions that decide which duties apply (for example, children's data, Significant Data Fiduciary). |
| `evidence_checklists.yaml` | What evidence a person can upload for duties a scanner cannot observe. |
| `cases.yaml` | Privacy operations: rights requests, grievances and breaches, with their statutory or policy clocks. |
| `sectors/` | One small file for each sector (health, education, banking and more). A file can only add questions: it never hides a duty or changes a result by itself. |
| `dictionaries/` | Field names, code patterns, SDK and tracker lists the scanners match against. |
| `legal/act.pdf`, `legal/rules.pdf` | The official Gazette texts of the DPDP Act 2023 and the DPDP Rules 2025. |
| `legal/pages.yaml` | Section and Rule numbers mapped to PDF pages, so every citation in the app links to the official page. |

## How the pieces connect

```mermaid
flowchart LR
    S[Scanner observation] -->|rule_id + evidence| R[rules.yaml rule]
    R -->|obligations: list| O[obligations.yaml duty]
    R -->|ref: s.x, Rule y| C[Citation]
    O -->|quote, source| C
    C -->|legal/pages.yaml| P[Official PDF page]
    R --> F[fixes.yaml example]
```

1. A scanner emits a **signal**: a `rule_id` and evidence that says *where* (file and line, URL, table and column),
   never the personal value itself.
2. The **engine** (`src/dpdp_guard/engine.py`) looks the rule up and turns signals into findings with an outcome:
   *Passed*, *Failed*, *Needs Review*, *Not Tested*, *Error*, *Not Applicable* or *Informational*.
3. Each rule lists the **obligations** (duties) it supports. Criteria scores and the report group findings by duty.
4. Each rule and duty carries a **citation** (`ref`). The report links it to the Gazette page.

### Confidence decides what can fail

| Confidence | Meaning | Can produce *Failed*? |
|---|---|---|
| `Confirmed` | Direct observation of a breach of the technical expectation. | Yes |
| `Likely` | Strong signal, but a person should check. | No, *Needs Review* |
| `Possible` | Heuristic: a variable name, a missing phrase. | No, *Needs Review* |

A clean scan is never proof on its own: rules that look for *absence* become *Not Tested* when coverage is limited.
Severity (`BLOCKER`, `CRITICAL`, `MAJOR`, `MINOR`, `INFO`) estimates potential harm and sets the points a check is
worth; it never uses a statutory penalty amount.

### Citations

A citation is a section of the Act (`s.8(5)`), a Rule (`Rule 6(1)(a)`) or a Schedule (`First Schedule ...`). The
validator checks the format against the bundled texts. Where a duty is detailed by the DPDP Rules 2025, the rule must
cite the Rule as well as the section.

## The validator

`src/dpdp_guard/packcheck.py` rejects a pack before it can judge anything. It checks:

- unique IDs and required fields for rules and duties;
- allowed severities, targets, confidence levels and check types;
- that every rule points at duties that exist;
- citation format, and that a rule cites a Rule whenever its duties do;
- ISO effective dates on duties, evidence weights on manual duties;
- that every website rule has an evaluator and every evaluator has a rule;
- an honest legal-review status: `approved` must name its reviewer;
- that `rulepack/VERSION` and the `version` in `rules.yaml` match.

The tests `tests/unit/test_packcheck.py` and `tests/unit/test_classification.py` run it, and also mutate the pack to
prove each defect is caught.

## Add a rule, step by step

The example adds a repository rule. Its IDs (`S9`, `CODE-SEC-009`) and field names are illustrative: copy the
exact shape from a neighbouring rule in the same scanner. Website and database rules follow the same steps in their scanner.

### 1. Find or add the duty

Look in `obligations.yaml` for the duty the check gives evidence for. If none fits, add one with a verbatim quote:

```yaml
- id: S9
  theme: Security
  ref: s.8(5), Rule 6(1)(b)
  summary: Control access to personal data
  check: code+database
  effective: '2027-05-13'
  quote: <exact words from the Gazette text>
  source: DPDP Rules 2025, G.S.R. 846(E), Gazette of India No. 760, 13 Nov 2025, Rule 6(1)(b)
```

### 2. Add the rule

```yaml
- id: CODE-SEC-009
  target: repo
  title: Personal data written to a world-readable temp file
  severity: MAJOR
  confidence: Possible          # start below Confirmed until a blind test proves it
  obligations: [S9]
  ref: [s.8(5), Rule 6(1)(b)]
  rationale: Files in shared temp folders can be read by other users on the machine.
  remediation: Use a private temp directory (mode 0700) or keep the data in memory.
```

### 3. Implement the check

Emit a signal from the scanner, with location only:

```python
add("CODE-SEC-009", {"file": rel, "line": node.lineno, "snippet": masked_line})
```

Never put the personal value, a secret, a query string or full page HTML in evidence. Use the masking helpers in
`src/dpdp_guard/masking.py` for any snippet.

### 4. Add fix examples

For code rules, add a short before/after per language in `fixes.yaml`, using synthetic data only.

### 5. Test it on local fixtures

Add two tests: one that shows the rule firing on a small synthetic input, and one that shows it staying quiet on safe
input. Write the files in `tmp_path`; never contact a live site or repository.

```python
def test_temp_file_rule_flags_personal_data_written_to_shared_tmp(tmp_path):
    (tmp_path / "svc.py").write_text("open('/tmp/out.txt', 'w').write(user.email)\n")
    r = scan_path(tmp_path)
    assert [s["evidence"]["line"] for s in r["signals"] if s["rule_id"] == "CODE-SEC-009"] == [1]


def test_temp_file_rule_ignores_private_temp_directories(tmp_path):
    (tmp_path / "svc.py").write_text("with tempfile.TemporaryDirectory() as d: save(d, user.email)\n")
    assert not [s for s in scan_path(tmp_path)["signals"] if s["rule_id"] == "CODE-SEC-009"]
```

### 6. Update counts, version and accuracy

- Rule and score totals in `tests/unit/test_classification.py` and `tests/integration/test_points.py` change with
  every new check; update them in the same commit.
- Bump `rulepack/VERSION` and the `version` in `rules.yaml` together (minor version for a new rule).
- Run `scripts/refresh-accuracy.sh` and report how the tuning numbers moved. Do not tune against the blind set.
- Add a line to `CHANGELOG.md` under *Unreleased*.

## Change or retire a rule

- Changing severity or confidence changes scores: say so in the pull request and the changelog.
- Promoting a rule to `Confirmed` needs evidence from a blind test, recorded in `docs/dev/scanner-accuracy.md`.
- Do not reuse a retired rule ID; old reports and suppressions refer to it.
