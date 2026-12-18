# 06 · How scanning and scoring work

Plain-language spec. Every screen, label and calculation follows it. Implemented in `src/dpdp_guard/points.py`, `auth.can_view_scan` and the report templates; tested in `tests/test_points.py` and `tests/test_scan_access.py`.

---

## 1. Two kinds of scan

When you paste a link, the app asks one question:

> **Is this your organisation's website?**
> ( ) No, just check it   (default)
> ( ) Yes, it's ours

| | **Just check it** | **It's ours** |
|---|---|---|
| Use it for | Any website: a client, vendor, competitor, or a quick look | Your own website, code and databases |
| You get | **Compliance score** | **Compliance score** + **Paperwork checklist** |
| Company questions | Never asked | Asked once, pre-filled from what the scan saw |
| Who sees the result | Only the person who ran it | People with access to that source |
| Counts in the company dashboard | No | Yes |

---

## 2. Compliance score (out of 100)

**What it is:** how well the website itself behaves for a visitor, checked automatically.

**What it checks:** HTTPS; the cookie banner and whether Reject really works; trackers loading before you agree; the privacy notice; grievance and contact details; forms.

**How points work:** each check is worth points by how serious it is.

| Severity | Points |
|---|---|
| Critical | 10 |
| Major | 6 |
| Minor | 3 |

**Compliance score = points earned ÷ points possible × 100**

### What each result means

| Result | Shown as | Points |
|---|---|---|
| Passed | ✓ Passed | Earned |
| Failed | ✗ **To fix** | 0 |
| Unsure, a person must look | ? **To review** | 0 until reviewed |
| Could not check | **Not checked** (with the reason) | Left out, but shown next to the score |
| Doesn't apply (e.g. no forms) | Not applicable | Left out |

### The three rules that keep the score honest

1. **100 means nothing left to do.** Nothing to fix, nothing to review.
2. **Any Critical issue caps the label at "Needs work"**, whatever the number.
3. **The open work is always shown next to the number:**
   **Compliance score 74 · Fair · 2 to fix · 3 to review · 1 not checked**

Labels: **Good** 80+ · **Fair** 60–79 · **Needs work** below 60.

If more than a quarter of the checks could not run, the score says **"Incomplete — rescan"** instead of a number.

---

## 3. How you raise the score (like an ATS resume score)

The report shows one list, **"Earn more points"**, with the biggest gains first:

| Action | What happens |
|---|---|
| **Fix it and rescan** | Becomes ✓ Passed and earns its points |
| **Review: "Not an issue"** (a reason is required, and it is logged) | Earns its points |
| **Review: "Yes, it's a problem"** | Moves to To fix, still 0 |

Example: *"Google Analytics loads before consent — Critical — **+10 points** — fix and rescan."*

Only Compliance Managers and Engineering Managers can mark something "Not an issue". The decision applies to that check on that website, so the next scan keeps it, and it can be undone. A decision on a public check applies only to the reviewer's own checks of that site; it never changes the organisation's scans.

---

## 4. Paperwork checklist (your own organisation only)

Things no scanner can see: vendor contracts, breach procedure, data retention, DPO appointment, staff training.

- Shown as a **checklist**, not a score: **"8 of 27 done"**.
- Each item is a plain question, e.g. *"Do your vendors that handle personal data have a signed contract?"*. It says what proof is good enough, with buttons for **Upload document** and **Confirm it's in place**.
- **Done** = a document accepted by a Compliance Manager, or a confirmation. Confirmed items show "Confirmed"; documented ones show "Proved".
- Items that don't apply to your company are hidden after you answer the company questions. Unanswered questions **never cost anything**.
- The checklist **never changes the Compliance score**.

---

## 5. Pass / fail for releases

Separate from the score, for teams who need a yes or no:

- **Fails** if any Critical issue is open.
- Otherwise **passes** for what was checked.

---

## 6. Rescans

- Shows **"+12 since last scan"** only if the same pages were checked. Otherwise it says **"Different pages checked, so it can't be compared"**.
- A page that wasn't checked is never counted as fixed.

---

## 7. Roles

| Role | Just check any website | Scan our sources | Sees |
|---|---|---|---|
| Admin | ✓ | ✓ register and run | Everything |
| Compliance Manager | ✓ | ✓ run | All company scans + own checks |
| Engineering Manager | ✓ | ✓ register and run | All company scans + own checks |
| Contributor | ✓ | ✓ granted sources only | Granted sources + own checks |
| Viewer | ✗ | ✗ | Only sources granted to them |

- One access check is used for every page, export and API. A scan you may not see returns "Not found".
- Fixes two current bugs: the Compliance Manager has no scan option, and Viewers can see every scan.

---

## 8. Words used on screen

Use: **Compliance score, To fix, To review, Not checked, Paperwork checklist, Earn more points, Passed, Proved, Confirmed.**

Never show: denominator, ledger, model version, scope, eligible, escalation, inventory, ties-to-even.

The report never says "compliant" or "certified" and never shows penalty amounts. Footer: *"Automated checks and your own records. Not legal advice."*

---

## 9. Worked examples

**A. Public check of a typical site:** 18 passed, 2 to fix (one Critical), 3 to review, 1 not checked.
→ **Compliance score 71 · Needs work** (capped by the Critical) · 2 to fix · 3 to review · 1 not checked. No paperwork section.

**B. The same site after fixing the Critical issue and reviewing the 3 items as "Not an issue":**
→ **Compliance score 96 · Good** · 1 to fix · 0 to review.

**C. Clean site, nothing open, everything checked:**
→ **Compliance score 100 · Good**. This is the only way to get 100.

---

## 10. Implementation notes

- `points.compute()` returns the score, label, counts (`to_fix`, `to_review`, `not_checked`), the "Earn more points" list, the release check and the paperwork checklist. The score is called Website, Code or Database score after what was scanned, or Scan score for a mix.
- Scans store `scan_type` (`public` or `org`). Older scans count as `org`. Public checks: `scan.public_check` (Admin, Compliance Manager, Engineering Manager, Contributor). Organisation scans of a new target: `source.manage`; registered sources: `scan.run` on that source.
- `auth.can_view_scan()` is the only visibility rule. It guards the scan list, the report, status, decisions, exports, packs, schedules and rescans. A scan you may not see answers 404.
- Public checks are left out of the dashboard, alerts and rescan comparisons with organisation scans, and compare only with the same person's earlier checks.
- The older `website_score` column is still written for rollback but never shown.
- Not built yet: review decisions per page (today: per check per website).
