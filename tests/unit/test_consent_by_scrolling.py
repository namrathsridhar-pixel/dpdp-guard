"""Scrolling, staying or closing the banner is no consent (WEB-CON-009, s.6(1)). Look-alikes that must stay quiet."""

import json
from pathlib import Path

import pytest

from dpdp_guard.scanners import notice_language as said
from dpdp_guard.scanners import website_rules as rules

TAKEN = [
    "By scrolling or continuing to use this site you agree.",
    "By scrolling this page, you accept our use of cookies.",
    "If you continue to use this website, we will assume that you agree.",
    "Closing this banner means you accept cookies.",
    "By closing this message you consent to the use of your data.",
    "By staying on this page you agree to our privacy policy.",
    "Still here? Then you agree.",
    "We use cookies. By scrolling you agree.",
    "इस साइट का उपयोग जारी रखकर आप कुकीज़ के उपयोग के लिए सहमत हैं।",
    "पेज स्क्रॉल करने पर आपकी सहमति मानी जाएगी।",
    "Site use karte rehne par aap cookies ke liye sehmat hain.",
    "Scroll karne ka matlab hai ki aap agree karte hain.",
    "By continuing to browse, you consent to our use of cookies.",
    "By continuing you agree.",
    "By simply staying on this website you accept everything described here.",
    "If you keep browsing, we take it that you are happy with cookies.",
    "If you continue to use this site we will assume that you are happy with it.",
    "If you do nothing, we assume that you accept.",
    "If you ignore this message, you agree to our use of cookies.",
    "Scrolling means that you accept.",
    "Your continued use of the website means that you agree to this.",
    "Continued browsing is considered as acceptance.",
    "You accept cookies when you scroll.",
    "You agree to tracking by continuing to use the app.",
    "Consent is implied when you stay on this page.",
    "By dismissing this notice you agree to the storing of cookies on your device.",
    "By clicking anywhere on this page you accept our cookies.",
    "If you don't change your settings, you agree to cookies.",
    "By not objecting you consent to analytics.",
    "Still reading? Great, then you accept cookies.",
    "Closing this pop-up counts as consent.",
    "When you continue to visit our website, you accept our privacy policy.",
    "This website uses cookies. By continuing to browse you accept our terms.",
    "By using our app you agree.",
    "By using or browsing this website you accept the use of cookies.",
    "No action means acceptance of all cookies.",
    "Ignoring this banner will be treated as your consent.",
    "By remaining on the site, you give us permission to use cookies.",
    "By scrolling past this message, you are agreeing to our data practices.",
    "Visiting this site implies your agreement to our privacy practices.",
    "वेबसाइट का उपयोग करके आप हमारी गोपनीयता नीति से सहमत होते हैं।",
    "यदि आप साइट का उपयोग जारी रखते हैं, तो हम मान लेंगे कि आप सहमत हैं।",
    "इस बैनर को बंद करके आप कुकीज़ स्वीकार करते हैं।",
    "इस पेज पर बने रहने पर आप सहमत माने जाएंगे।",
    "स्क्रॉल करने का मतलब है कि आप सहमत हैं।",
    "साइट ब्राउज़ करते रहने पर आपकी सहमति मानी जाएगी।",
    "Is website ko use karke aap hamari privacy policy se sehmat hain.",
    "Agar aap site use karte rehte hain to hum maan lenge ki aap agree karte hain.",
    "Banner close karne par aapki sehmati maani jayegi.",
    "Page scroll karne se aap cookies accept karte hain.",
    "Is page par rehne se aap sehmat hain.",
    "Browse karte rehne ka matlab hai aap raazi hain.",
    "By clicking “OK” or continuing to use our site, you agree to cookies.",
    "By clicking accept, scrolling the page or continuing to browse, you agree.",
    "Carry on browsing if you're happy with this.",
    "Continue using the site if you accept our cookies.",
    "Accessing this website constitutes your consent.",
    "If you continue after this message you agree.",
    "जारी रखकर आप सहमत होते हैं।",
    "आगे बढ़ने पर आप कुकीज़ स्वीकार करते हैं।",
    "Aage badhkar aap sehmat hain.",
    "By using our site you understand that we can use cookies and agree to this.",
]
QUIET = [
    "Scroll down to read our privacy notice.",
    "Scrolling does not mean consent.",
    "By scrolling you do not agree to anything.",
    "Closing this banner does not mean that you accept cookies.",
    "Continue to checkout.",
    "If you continue to have problems, call our support team.",
    "Close this message to go back to the shop.",
    "By closing your account you agree to pay open bills.",
    "You can stay on this page while we load your order.",
    "Select I agree to continue.",
    "स्क्रॉल करना सहमति नहीं है।",
    "हमारी गोपनीयता सूचना पढ़ने के लिए नीचे स्क्रॉल करें।",
    "Scroll karne se aapki sehmati nahi maani jayegi.",
    "By clicking Accept you agree to our use of cookies.",
    "By ticking this box you agree to receive our newsletter.",
    "Click Accept to consent, or Reject to continue without cookies.",
    "If you continue without accepting, only necessary cookies are used.",
    "Closing this banner refuses all optional cookies.",
    "If you close this banner, we use only necessary cookies.",
    "If you close this banner, no optional cookies are set until you accept them.",
    "Scroll to the bottom to accept or reject cookies.",
    "We never treat scrolling as consent.",
    "Staying on this page is not consent.",
    "Continued use of the site is not taken as acceptance.",
    "Does scrolling count as consent?",
    "Some websites say that by scrolling you accept cookies.",
    "It is wrong to treat silence as consent.",
    "Your silence is never consent.",
    "By using this website you agree to our terms and conditions.",
    "By placing an order you agree to the delivery terms.",
    "By continuing with your order you agree to the refund policy.",
    "By continuing to payment you accept the price shown.",
    "If you proceed to checkout, you accept our terms of sale.",
    "By using our store locator you can find a shop near you.",
    "By visiting our branch you can meet the staff.",
    "By visiting this page you can withdraw your consent.",
    "You can withdraw your consent by visiting your account settings.",
    "By using this page you can accept or reject cookies.",
    "If you stay with us for ten years, you get a gift.",
    "If you continue to use the medicine, ask your doctor.",
    "If you continue to receive messages, tell us and we will stop.",
    "If you keep the shoes, you accept the price.",
    "Continuing education courses are accepted by the state board.",
    "Scrolling text may be hard to read for some people.",
    "Close this window when you are done.",
    "Closing your account does not remove your invoices.",
    "You must accept the terms before you continue.",
    "You agree to the terms when you sign the contract.",
    "Please accept cookies to continue to use the video player.",
    "To continue, tick the box if you consent.",
    "If you agree, press the button below to continue.",
    "If you use this site from abroad, prices may be different.",
    "By browsing our catalogue you will find new ideas.",
    "By reading this guide you will understand how we use cookies.",
    "Using this site without cookies is possible.",
    "Still here? Our shop closes at nine.",
    "Still here? If you agree, press the button.",
    "You may continue to use the site after you refuse.",
    "We ask for your consent before we use cookies, and staying on the page changes nothing.",
    "कुकीज़ स्वीकार करने के लिए बटन दबाएँ।",
    'जारी रखने के लिए "मैं सहमत हूँ" चुनें।',
    "साइट का उपयोग करने से पहले अपनी सहमति दें।",
    "आप कभी भी अपनी सहमति वापस ले सकते हैं।",
    "साइट का उपयोग करके आप अपनी सहमति वापस ले सकते हैं।",
    "इस वेबसाइट का उपयोग करके आप हमारे नियम और शर्तें स्वीकार करते हैं।",
    "बैनर बंद करने पर केवल ज़रूरी कुकीज़ का उपयोग होगा।",
    "साइट पर बने रहना सहमति नहीं है।",
    "Cookies accept karne ke liye button dabaye.",
    "Site use karne se pehle apni sehmati de.",
    "Scroll karke niche jaye aur form dekhe.",
    "Aap apni sehmati kabhi bhi wapas le sakte hain.",
    "Is site ko use karke aap hamari terms and conditions se sehmat hain.",
    "Banner band karne par sirf zaroori cookies chalti hain.",
    "By clicking OK you agree to our use of cookies.",
    "By clicking Accept or Reject you make your choice.",
    "By clicking the link or using the form you can withdraw your consent.",
    "Continue reading our blog.",
    "If you agree, continue.",
    "Continuing without a choice sets no optional cookies.",
    "Before you continue, please accept or refuse cookies.",
    'आगे बढ़ने के लिए "सहमत हूँ" दबाएँ।',
]


def _outcome(page="Welcome to our shop.", banner="", rid="WEB-CON-009", whole=False):
    obs = json.loads((Path(__file__).parents[1] / "fixtures/website/obs_good.json").read_text(encoding="utf-8"))
    obs["pages"][0]["text"] = page
    obs["banner"]["text"] = banner
    r = rules.evaluate(obs)["rules"][rid]
    return r if whole else r["summary"]["outcome"]


@pytest.mark.parametrize("text", TAKEN)
def test_use_taken_as_consent_is_for_a_person_to_judge(text):
    assert said.consent_by_use(text)
    assert _outcome("Welcome. " + text) == "Needs Review"


@pytest.mark.parametrize("text", QUIET)
def test_ordinary_words_stay_quiet(text):
    assert not said.consent_by_use(text)


def test_a_banner_that_is_not_in_the_text_of_the_page_is_read_too():
    assert _outcome() == "Passed"
    assert _outcome(banner="we use cookies. by continuing to browse you agree.") == "Needs Review"


TAMIL = "இந்த தளத்தைத் தொடர்ந்து பயன்படுத்துவதன் மூலம் நீங்கள் குக்கீகளை ஏற்கிறீர்கள்."
TELUGU = "మీరు ఈ సైట్‌ను ఉపయోగించడం కొనసాగిస్తే మీరు అంగీకరిస్తున్నట్లు భావిస్తాము."
MARATHI = "ही साइट वापरत राहिल्यास तुम्ही कुकीजच्या वापरास सहमती देता आणि हे मान्य करता."
FRENCH = "En continuant à naviguer sur ce site, vous acceptez les cookies pour des statistiques."


@pytest.mark.parametrize(
    "text,language", [(TAMIL, "Tamil"), (TELUGU, "Telugu"), (MARATHI, "Marathi"), (FRENCH, "other")]
)
def test_a_language_that_the_check_cannot_read_is_not_tested_and_says_why(text, language):
    for where in ({"page": "Welcome. " + text}, {"banner": text.lower()}):
        r = _outcome(**where, whole=True)
        assert r["summary"]["outcome"] == "Not Tested"
        assert language in json.dumps(r, ensure_ascii=False) and "cannot read" in json.dumps(r)


@pytest.mark.parametrize(
    "text",
    [
        "हिन्दी தமிழ் తెలుగు বাংলা मराठी ગુજરાતી",  # a language menu
        "తెలుగు వార్తలు",
        "Buy fresh fruits, vegetables, grocery, dairy, bakery products online at best prices today.",
        "हम आपकी जानकारी का उपयोग ऑर्डर भेजने के लिए करते हैं।",
        "Aap site use karne ke liye apna number de sakte hain.",
    ],
)
def test_names_and_languages_it_can_read_still_pass(text):
    assert _outcome("Welcome to our shop.\n" + text) == "Passed"


def test_the_check_on_rights_reads_only_english():
    """WEB-CON-010 has English wording rules only, so a Hindi text is never a pass there."""
    assert _outcome("हम आपकी जानकारी का उपयोग ऑर्डर भेजने के लिए करते हैं।", rid="WEB-CON-010") == "Not Tested"
    assert _outcome(rid="WEB-CON-010") == "Passed"
