# Data register and policy profile: today's faults fixed (stage B0)

| Topic | Now |
|---|---|
| Good answers | "Stated, not proven": they never count as passed. A blank or "Not sure" stays open, a "No" is a problem |
| Does not apply | Only after an explicit answer. New question: "Does any vendor or service process personal data for you?" |
| Reply time | 1 to 90 days; anything else is refused with the reason (Rule 14(3)). What was typed stays on the page |
| Children | The three ways of Rule 10(1) to choose from. An earlier free text is kept as the note |
| Vendors | No country means "country not given", not India. End dates are read in the usual forms |
| Placeholders | "n/a", "tbd", "none", "-", "x" count as no answer |
| A type that is already declared | Both texts are shown side by side; nothing is overwritten without a choice |
| Import | Shows new, changed, unchanged and unreadable rows first. Empty cells change nothing. Over 1,000 rows the file is refused as a whole |
| Legal basis | Only those of the DPDP Act. "Legitimate interests" is reported, not converted |
| How long | One number and one unit. Under one year asks a question (Rule 8(3)) |
| Services | Matched by whole names and known other names |
| "Government ID" on a form | Asks which ones, when only some ID types are declared |
| Data types you added | Changed in place, with the same ID and entry |
| Earlier versions | Every change and removal in the register is kept: old text, new text, person, time |
| Another organisation's entry | 404 on save and delete |

Modules: `declared.py` reads periods, dates and placeholders. Table: `register_history`. Service names:
`website_v1.yaml`, `service_names` and `everyday_words`.

For the reviewer: `storage.audit()` still files every entry under one organisation. Personal data seen only as a name in source
code still makes REG-001 fail when it is not declared; the audit asks for "Needs Review" there.
