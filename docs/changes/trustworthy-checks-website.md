# Checks that can be trusted: what changed on websites (stage A2)

| Topic | Now |
|---|---|
| Words of a notice | A right counts only when it is given. "You cannot withdraw", "coming soon" and "our partners can access your data" never pass. "You may withdraw, and this does not affect earlier use" does |
| A way to act | A real address, page or telephone number of the organisation, or a real link behind "click here". Not the word "form" or "settings" |
| Harder than consent | Withdrawal by notary, by post only or by a visit is reviewed (Rule 3(c)(i)) |
| Grievances | The notice must state a reply time of at most 90 days (Rule 14(3)) |
| Notice | It must say which data is used and why. A title, a label or a consent box is not a notice. Another company's policy is not yours |
| Text beside a form | It must cover everything the form asks for |
| Language | Read from the text, for English and the scripts of the Indian languages |
| Trackers | Tracker cookies and measurement requests to the site's own address count, before a choice, after Reject and after withdrawal |
| Boxes and switches | Radio buttons, fields outside a form and Indian languages are read; "do not send me ..." is not a consent |
| Ready, waiting for the rule pack | WEB-CON-009 (consent by using the site) and WEB-CON-010 (giving up a right) |

How a sentence is read: `scanners/notice_language.py`. All words: `rulepack/dictionaries/website_v1.yaml`, `notice_language`.

Known limits: an e-mail address at a company name other than the website's needs a person; rights in Indian languages other than
Hindi are read only in part, so those notices are reviewed; a sentence with unusual wording may be reviewed although it is right.
