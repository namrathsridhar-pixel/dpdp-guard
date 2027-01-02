"""Section 8(9): the notice names the Data Protection Officer, or a person who answers questions about personal data. A name for
complaints alone is a question, and questions about an order, a job or another company do not count. Invented names only."""

import re

import pytest
from test_notice_language import rules, said

from dpdp_guard import findings, notices, rulepack
from dpdp_guard.scanners.documents import notice_result

SHOP = "privacy@acme.example"
GO = "grievance@acme.example"


def first(text, owner="acme.example"):
    url = f"https://{owner}/privacy"
    page = {"url": url, "path": "/privacy", "ok": True, "text": text, "kind": "notice", "forms": [], "links": []}
    doc = {"url": url, "kind": "linked", "inspected": True, "text": text, "lang": "en"}
    seen = {"start": {"ok": True, "url": url}, "pages": [page], "notice_docs": [doc], "scope": {}, "banner": {}, "journeys": {}}  # fmt: skip
    r = rules.evaluate(seen)["rules"]["WEB-DPO-001"]
    return r["summary"]["outcome"], r["instances"][0]


def in_a_file(text):
    return notice_result([("notice.txt", text)])["website"]["rules"]["WEB-DPO-001"]["instances"][0]["reason"]


ENOUGH = [
    f"Our Data Protection Officer is Asha Rao, {SHOP}.",
    f"Privacy Officer: {SHOP}",
    f"Questions about your personal data? Write to {SHOP}.",
    f"For questions about your personal data, write to {SHOP}.",
    "Do you have questions about your data? Write to help@acme.example.",
    "If you have any questions about this privacy policy, please contact us at hello@acme.example.",
    f"Any queries regarding how we use your personal information can be sent to {SHOP}.",
    f"For privacy questions, e-mail {SHOP}.",
    f"Questions: {SHOP}",
    f"Our privacy team answers your questions about personal data: {SHOP}.",
    "For queries relating to your personal data, call us on +91 80 4000 1234.",
    "If you have questions about data protection, use https://acme.example/contact-privacy.",
    f"Do not hesitate to write with any questions about your personal data: {SHOP}.",
    f"For questions about your personal data, write to our grievance officer at {GO}.",
    f"Our Grievance Officer is Asha Rao, {GO}. She also answers questions about your personal data.",
    f"Our Grievance Officer is Asha Rao, {GO}. For any questions or queries, write to the same address.",
    f"For any queries or complaints, contact our Grievance Officer at {GO}.",
    f"Do you have a question? Contact our Grievance Officer at {GO}.",
    f"आपके डेटा के बारे में प्रश्न हों तो {SHOP} पर लिखें।",
]
ENOUGH += """If you have any questions, concerns or complaints about this Privacy Policy, contact privacy@acme.example.
In case of any queries with respect to the processing of your personal data, please write to contact@acme.example.
Should you have any questions or concerns about our privacy practices, reach us at support@acme.example.
You may contact us at privacy@acme.example with any questions about your personal data.
Write to privacy@acme.example if you have a question about your personal data.
Contact privacy@acme.example for any questions about how your data is processed.
Person who answers questions about personal data: Asha Rao, asha@acme.example.
To ask a question about your personal data, e-mail privacy@acme.example.
Email us at privacy@acme.example for questions about your data.
If you have questions or comments about this notice, you may email us at hello@acme.example.
Queries about your personal information may be addressed to privacy@acme.example.
For any clarification or query on your personal data, contact privacy@acme.example.
Asha Rao answers questions about your personal data: asha@acme.example.
Got questions about your data? E-mail privacy@acme.example.
If you have any questions about this Privacy Policy, You can contact us: By email: hello@acme.example
For any questions about your child's personal data, write to privacy@acme.example.""".splitlines()  # written after the rule


@pytest.mark.parametrize("n", range(len(ENOUGH)))
def test_somebody_who_answers_questions_is_enough(n):
    assert first(ENOUGH[n])[0] == "Passed", ENOUGH[n]
    if "https:" not in ENOUGH[n]:  # a file does not say which site is yours
        assert in_a_file(ENOUGH[n]) == "in_a_file", ENOUGH[n]  # found, and nobody can see that it is published


COMPLAINTS = [
    f"Grievance Officer: Asha Rao, {GO}.",
    f"Our grievance officer answers within 30 days: {GO}.",
    f"Our Grievance Officer handles complaints and replies within 30 days: {GO}.",
    f"शिकायत अधिकारी: आशा राव, {GO}",
    f"Grievance Redressal Officer, Acme, {GO}. Complaints are answered within 30 days.",
]


@pytest.mark.parametrize("n", range(len(COMPLAINTS)))
def test_somebody_for_complaints_alone_is_a_question(n):
    outcome, i = first(COMPLAINTS[n])
    assert (outcome, i["reason"]) == ("Needs Review", "complaints_only")
    assert (
        "Section 8(9) asks for the Data Protection Officer, if you have one, or a person who answers" in i["observed"]
    )
    assert in_a_file(COMPLAINTS[n]) == "complaints_only"


LOOK_ALIKES = [
    "Questions about your order? Write to help@acme.example.",
    "For questions about your order, write to help@acme.example.",
    "Questions about a payment? Write to help@acme.example.",
    "If you have questions about a refund, e-mail help@acme.example.",
    "Questions about a job at Acme? Write to people@acme.example.",
    "For queries regarding delivery, call us on +91 80 4000 1234.",
    "Order queries: help@acme.example",
    "Payment questions go to help@acme.example.",
    "For job enquiries, write to people@acme.example.",
    "Press enquiries: desk@acme.example",
    "For sales queries, contact hello@acme.example.",
    "Do you have questions about our products? Write to hello@acme.example.",
    "Questions about your data plan? Write to help@acme.example.",
    "Questions about your data pack or recharge? Call us on +91 80 4000 1234.",
    "Questions about our privacy screens? Write to hello@acme.example.",
    "Do you have questions about privacy glass for your office? Write to hello@acme.example.",
    "Questions about your admission? Write to office@acme.example.",
    "If you have questions, write to hello@acme.example.",
    "Questions? Write to hello@acme.example.",
    "For technical questions, contact hello@acme.example.",
    "For general enquiries, contact hello@acme.example.",
    "Questions about your order? Our privacy policy is at https://acme.example/privacy.",
    f"No questions will be answered at {SHOP}.",
    f"We do not answer questions about personal data at {SHOP}.",
    f"Questions about your personal data cannot be answered by e-mail. {SHOP} is for complaints.",
    f"Questions about your personal data will be ignored when you write to {SHOP}.",
    f"Questions about your personal data are not answered at {SHOP}.",
    f"Please don't send questions about your personal data to {SHOP}.",
    f"From next month, questions about your personal data go to {SHOP}.",
    f"Questions about your personal data: {SHOP} is no longer in use.",
    f"A person for questions about personal data will be appointed. Write to {SHOP}.",
    "Questions about your personal data? Write to noreply@acme.example.",
    "Questions about your personal data? This mailbox is not read: inbox@acme.example.",
    "Questions about your personal data? Write to privacy@payco.example.",
    "For questions about the personal data that PayCo holds, write to privacy@payco.example.",
    "For questions about PayCo's use of your personal data, write to help@acme.example.",
    "For questions about personal data held by our partners, write to help@acme.example.",
    "For questions about how PayCo uses your personal data, write to help@acme.example.",
    "Our payment provider answers questions about your personal data: privacy@payco.example.",
    "Questions about your personal data? Write to the Data Protection Board of India at https://dpb.gov.in/complaint.",
    "You can send questions about your personal data to the police or to a court, and copy help@acme.example.",
    "Frequently asked questions about your personal data: https://acme.example/privacy/faq",
    "Questions about your personal data are answered in our help pages: https://acme.example/help.",
    "We ask you questions about your personal data when you call us on +91 80 4000 1234.",
    "We may contact you with questions about your personal data from help@acme.example.",
    "We will ask you a security question before we show your personal data. Write to help@acme.example.",
    "Our survey has questions about your personal data. Write to survey@acme.example to take part.",
    "Any questions about your personal data are discussed in our webinar. Register at events@acme.example.",
    "We forward your questions about your personal data to another company. Write to help@acme.example.",
    "For job applicants: questions about your personal data go to people@acme.example.",
    "Questions about your personal data? Write to careers@acme.example.",
    "Questions about your personal data? Write to orders@acme.example.",
    "If you live in the European Union, send questions about your personal data to eu@acme.example.",
    "Questions about your personal data are important to us.",
    "Questions about your personal data? Write to us.",
    "Questions about your personal data? Write to [your privacy email].",
    "Questions about your personal data? Visit https://acme.example/.",
    "Questions about your personal data? Come to our office in Bengaluru.",
    "Orders: orders@acme.example. Questions about your personal data are answered in section 4.",
    "Write to hello@acme.example for offers. There is no question that your personal data matters.",
    "The security of your personal data is not in question. Write to hello@acme.example for offers.",
    "आपके ऑर्डर के बारे में प्रश्न हों तो help@acme.example पर लिखें।",
    f"आपके डेटा के बारे में प्रश्नों का उत्तर नहीं दिया जाता। {SHOP}",
    f"Grievance Officer: Asha Rao, {GO}. Questions about orders go to orders@acme.example.",
    f"Grievance Officer: Asha Rao, {GO}. For other queries, write to hello@acme.example.",
    f"Grievance Officer: Asha Rao, {GO}. Questions about your order? Write to her.",
]
LOOK_ALIKES += """Questions about your personal data shop card? Write to cards@acme.example.
For questions about your warranty or your personal details on the bill, call +91 80 4000 1234.
Our tutors answer your questions about biology. Write to tutor@acme.example.
Any query about your personal information form? Ask at the front desk or hello@acme.example.
Customers often have questions about personal data. We wrote a guide: https://acme.example/help/guide.
Do you have questions about your personal trainer? Write to gym@acme.example.
Questions about our private rooms? Write to rooms@acme.example.
We train staff to answer questions about personal data. Training requests: training@acme.example.
We receive many questions about your personal data. Offers are at hello@acme.example.
If you have questions about your personal data, read this notice. For offers, write to hello@acme.example.
For queries on your EMI, write to our Grievance Officer at grievance@acme.example.
The Board may have questions about your personal data. Write to hello@acme.example.
A question about your personal data is a serious matter. Our sales team: hello@acme.example.
Grievance Officer: grievance@acme.example. We ask a few questions before we answer.
If you have questions about your personal data, speak to your bank. Our number: call +91 80 4000 1234.
Questions about your personal data must be sent by post. E-mail hello@acme.example is for orders.
Results of your query are shown within seconds. Contact hello@acme.example.
SQL query logs hold your personal data. Contact hello@acme.example.
For your search queries and personal data we use cookies. Contact hello@acme.example.
We store your queries and your personal information. Contact us at hello@acme.example.
We use your enquiries, your personal data and your location for ads. Call +91 80 4000 1234.
When you send enquiries about products we collect your personal data. Write to hello@acme.example to order.
Your enquiry and personal data is stored by us at hello@acme.example.
Do you have questions about your personal data held in the school library? The library is at library@other.example.
If you have questions about your personal loan, write to loans@acme.example.
Questions about our data services? Write to hello@acme.example.
Any questions about the privacy of our hotel rooms? Call us on +91 80 4000 1234.
For questions about this statement of account, write to help@acme.example.
For questions about your personal data on the shipping label, contact your courier or hello@acme.example.
Students may send questions about data protection as a subject to tutor@acme.example.
We have answered all questions about your personal data. Write to hello@acme.example for a printed copy.
Questions about your personal data? Our assistant Mia knows the answer. Chat only, hello@acme.example is for suppliers.
Questions about your personal data were raised in 2025. Call +91 80 4000 1234 for the annual report.
For the questions in the form, your personal data is needed. Call +91 80 4000 1234.
If you have queries about your policy renewal, write to hello@acme.example.
If you have questions about your data centre contract, write to hello@acme.example.
Have a question about your parcel? Write to hello@acme.example.
For queries about your test results, call +91 80 4000 1234.
For queries about fees, write to hello@acme.example.
Any question on how we deliver your furniture can be sent to hello@acme.example.
Questions about how we repair your phone? Call us on +91 80 4000 1234.
Query about your information desk visit? Call +91 80 4000 1234.
For questions about the personal data of our suppliers, write to buying@acme.example.
For questions about personal data of your employees in our payroll tool, write to hello@acme.example.
If you have questions about this notice of meeting, write to secretary@acme.example.
If you have questions about the notice board, write to hello@acme.example.
Unless you have questions about your personal data, write to hello@acme.example.
If you have questions about your personal data, call 1930 or visit your bank; hello@acme.example is our shop.
Your questions about personal data help us improve hello@acme.example.
For questions about your privacy, please see our cookie page. Contact hello@acme.example for gifts.
Grievance Officer: grievance@acme.example. For questions about the menu, call +91 80 4000 1234.
Any query on the privacy of your neighbours? Call +91 80 4000 1234.
For questions regarding data privacy laws in general, hire a lawyer. Contact hello@acme.example.
Questions about how your parcel is handled? Write to hello@acme.example.
Questions about our statement? Our accountants are at hello@acme.example.
Any questions about your rights as a tenant? Write to hello@acme.example.
For questions about consent to surgery, call +91 80 4000 1234.
If you have questions about this, write to hello@acme.example.
If you have questions about the policy, write to hello@acme.example.
If you have questions about your child, write to teacher@acme.example.
Any questions about your child's safety? Call +91 80 4000 1234.
Questions about storage? Write to hello@acme.example.
Questions about access to the building? Call +91 80 4000 1234.
If you have questions about your data, ask the shop that sold you the phone. Write to hello@acme.example for spare parts.
Do you have questions about your personal data? Write them down and keep them. hello@acme.example is our press desk.
For questions about your personal data held by us in paper files of the old company, hello@acme.example cannot help.
Questions about your personal data? Write to your bank at care@bank.example.
Answers to questions about your data: none. Write to hello@acme.example.
If questions about your personal data come up, our partner PayCo answers them at hello@acme.example.
Questions about privacy? Buy our book. Write to shop@acme.example.
Do you have questions about the personal data? Write to hello@acme.example to win a prize.
For questions about your personal data, log in and open the chat. Sales: sell@acme.example.
For questions on personal information in a CV, call +91 80 4000 1234.""".splitlines()  # written after the rule, to try it with words it had not seen


@pytest.mark.parametrize("n", range(len(LOOK_ALIKES)))
def test_a_look_alike_never_passes(n):
    assert first(LOOK_ALIKES[n])[0] == "Needs Review", LOOK_ALIKES[n]


@pytest.mark.parametrize("n", [n for n, x in enumerate(LOOK_ALIKES) if not re.search(r"to privacy@payco", x)])
def test_a_look_alike_in_a_file_never_counts_as_found(n):
    assert in_a_file(LOOK_ALIKES[n]) != "in_a_file", LOOK_ALIKES[n]


def test_a_file_with_the_address_of_another_company():
    """A file does not say whose it is, so an address of a second company needs "us" or "our" beside it."""
    text = "Write to us at hello@acme.example.\nQuestions about your personal data? Write to privacy@payco.example."
    assert in_a_file(text) != "in_a_file"
    text = "Payments are handled by our provider.\nQuestions about your personal data? Write to privacy@payco.example."
    assert in_a_file(text) != "in_a_file"


def test_there_are_at_least_fifty_look_alikes():
    assert len(set(LOOK_ALIKES)) >= 50


def test_the_notice_page_reads_with_the_same_rule():
    for text in (ENOUGH[2], COMPLAINTS[0], LOOK_ALIKES[0]):
        state = notices.points("n", text)["WEB-DPO-001"]["state"]
        assert (state == "found") == (in_a_file(text) == "in_a_file")
    assert not hasattr(notices, "_ANSWERS") and not hasattr(notices, "_who_answers")


def test_the_page_says_why_and_what_to_write():
    words = findings.words()["rules"]["WEB-DPO-001"]
    assert "For questions about your personal data, write to" in words["wording"]
    assert "For questions about your personal data, write to" in words["by"]["complaints_only"]["fix"]
    fix = rulepack.load()["rules"]["WEB-DPO-001"]["remediation"]
    assert "a person who answers questions about personal data" in fix and "grievance officer" not in fix


def test_the_lists_of_words_stand_in_the_rule_pack():
    assert said._rx("question").search("any queries") and not said._rx("question").search("questionable")
