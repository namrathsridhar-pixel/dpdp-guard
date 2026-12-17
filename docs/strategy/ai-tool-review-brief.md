# Review brief: studying the other AI tool

Use this brief when we study the AI tool repository the product owner will share. The review must produce three outputs, not just a description of the other tool:
1. **Understand** how it works.
2. **Correct** what is wrong or weak in DPDP Guard today.
3. **Plan** the new roadmap.

Read `docs/strategy/product-analysis.md` first for our current state, USP and open questions.

---

## Part 1: Understand the other tool (facts only, with file paths)

1. **Problem and user:** Who is it for, and what result does the user get?
2. **Input:** Does it work from a questionnaire, uploaded documents, live scans or integrations? Which of its inputs are self-declared and which are observed?
3. **Architecture:** What are the main modules? How does data flow from input to output?
4. **AI usage:**
   - Which model or provider does it use?
   - What are its prompts? Point to the prompt files.
   - How is the AI grounded? Look for retrieval over the law text, citations and fixed templates.
   - Does the AI decide pass/fail, or only explain and draft?
   - How does it limit hallucinated sections of the law?
5. **Law coverage:**
   - How does it break down the Act and Rules?
   - How many duties does it have?
   - Does it quote the gazette text, and does it cover the Rules 2025 dates?
6. **Repeatability:** Does the same input give the same output? Is there an audit log of prompts and answers?
7. **Data safety:**
   - Does customer personal data go to an external model?
   - Is there redaction or an on-premises option?
   - How are secrets handled?
8. **Output:** What does the report look like, and what is the evidence format? Can someone other than the user verify it?
9. **Workflows:** Does it handle rights requests, grievances, breaches or consent records, or only assess?
10. **Quality:** What do its tests, licence, dependencies, maturity and known gaps look like?

---

## Part 2: Corrections to DPDP Guard (compare each point with ours)

For each item, give one verdict: **theirs is better / ours is better / same / different trade-off**. Give a reason and file references on both sides.

1. **Obligation register:**
   - Did they find duties we missed?
   - Did we split or merge any wrongly?
   - Do they have different section references?
   - Run this check against our `rulepack/obligations.yaml` (52 duties).
2. **Rules:** For each of our 41 rules in `rulepack/rules.yaml`, check:
   - Is it a false positive or a false negative?
   - Is the severity wrong?
   - Is it linked to the wrong duty?
   - Is there a better detection method?
3. **Manual duties (27):** Do they turn any of these into automatic checks, AI-assisted checks or guided ones? How?
4. **Scoring and risk:** Is their scoring more defensible or easier to explain than ours?
5. **Report:** Which ideas would make our report clearer for the DPO, the engineering lead, the developer and the website owner?
6. **Wording and claims:** Do we say anything that sounds like "you are compliant" or is legally risky? How do they word their disclaimers?
7. **Architecture:** Is there anything we should change now? For example the rule pack format, the engine, storage or plug-in points for AI.
8. **Mistakes to avoid:** What did they do badly that we should not copy?

Output: a numbered list of **corrections to make now**. For each one, give the files to change and its effort (S/M/L).

---

## Part 3: New roadmap

Using Parts 1 and 2 and the product analysis:

1. **Reuse:**
   - Which components or prompts can we reuse, and is the licence compatible?
   - What should we only learn from rather than reuse?
2. **Positioning:** After seeing their tool, is our USP still true: evidence over opinion, all 52 duties, continuous checking? If not, how should it be sharpened?
3. **AI plan:**
   - Where AI goes in our product: document review, guided interview, drafting, a grounded assistant, classifying database columns.
   - The guardrails it needs: quoted source, confidence score, human acceptance, audit log, no personal data sent out.
4. **Database scanning (core):** Does the other tool do anything here? What should our first version be?
5. **Sequenced roadmap**, in the format of `specs/03-tasks.md`: steps in order, each with **Ask first / Do / Done when**. Cover:
   - corrections (Part 2) first;
   - then database scanning;
   - then the AI guided interview and document review for the manual duties;
   - then evidence pack and continuous monitoring;
   - then workflows (rights requests, grievances, breaches);
   - then pricing tiers and hosting.
6. **Decisions needed from the product owner:** list them as questions with options.

---

## Rules for the reviewer
- Every claim needs a file path from either repo, or a source link.
- Keep the two separate:
  - "observed in their code" versus "their README claims";
  - facts versus our opinion.
- Never paste secrets or customer data from either repo.
- Keep it lean. Specs are read by agents, so put conclusions first and details after.
