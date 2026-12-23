"""Numbers that a word names, in English and Indian languages. The word is the proof: without it, or beside a word for a
thing, the same form is not reported."""

import random

import pytest
import yaml

from dpdp_guard import rulepack
from dpdp_guard.scanners import worded

R = random.Random(11)
d = lambda n, first="123456789": R.choice(first) + "".join(R.choice("0123456789") for _ in range(n - 1))  # noqa: E731
a = lambda n: "".join(R.choice("ABCDEFGHJKLMNPRSTUVWXYZ") for _ in range(n))  # noqa: E731
MAKE = {
    "PASSPORT": lambda: R.choice("JKLMNPRSTUVWZ") + d(7),
    "VOTER_ID": lambda: a(3) + d(7),
    "DRIVING_LICENSE": lambda: (
        f"{R.choice(['KA', 'MH', 'DL', 'TN', 'UP'])}{R.randint(10, 60)} {R.randint(2004, 2024)}{d(7, '0123')}"
    ),
    "BANK": lambda: d(R.choice((11, 12, 14, 16))),
    "PERSON_ID": lambda: d(R.choice((4, 5, 6, 8))),
}


def test_the_word_file_holds_words_only():
    raw = yaml.safe_load((rulepack.ROOT / "dictionaries/id_words.yaml").read_text(encoding="utf-8"))
    groups = [
        *raw["official"].values(),
        *raw["person"],
        *raw["thing"],
        *raw["amount"],
        raw["own_number"],
        raw["marker"],
        raw["bank"],
    ]
    assert all(isinstance(w, str) for g in groups for w in g)


FOUND = [
    ("PASSPORT", "passport no. {}"),
    ("PASSPORT", "Passport No.{} of the guest"),
    ("PASSPORT", "passport of the guest is {}"),
    ("PASSPORT", "copy of {} passport taken"),
    ("PASSPORT", "यात्री का पासपोर्ट नंबर {} है"),
    ("PASSPORT", "பாஸ்போர்ட் எண் {} சரிபார்க்கப்பட்டது"),
    ("PASSPORT", "ಪಾಸ್‌ಪೋರ್ಟ್ ಸಂಖ್ಯೆ {} ನೀಡಿದ್ದಾರೆ"),
    ("VOTER_ID", "voter id {}"),
    ("VOTER_ID", "EPIC no {} seen"),
    ("VOTER_ID", "मतदाता पहचान पत्र {} दिखाया"),
    ("VOTER_ID", "ఓటరు ఐడి నంబర్ {} ఇచ్చారు"),
    ("DRIVING_LICENSE", "driving licence {}"),
    ("DRIVING_LICENSE", "DL no {} checked at the gate"),
    ("DRIVING_LICENSE", "ड्राइविंग लाइसेंस {} जमा किया"),
    ("DRIVING_LICENSE", "ড্রাইভিং লাইসেন্স নম্বর {} দেখিয়েছেন"),
    ("BANK", "account no {} at the city branch of the bank"),
    ("BANK", "refund to a/c {} IFSC HDFC0001234"),
    ("BANK", "खाता संख्या {} में पैसे भेजें"),
    ("BANK", "வங்கி கணக்கு எண் {}"),
    ("PERSON_ID", "membership no. {} renewed"),
    ("PERSON_ID", "UHID {} came for review"),
    ("PERSON_ID", "employee code: {}"),
    ("PERSON_ID", "सदस्य क्रमांक {} नवीनीकरण"),
    ("PERSON_ID", "ರೋಗಿ ಸಂಖ್ಯೆ {} ದಾಖಲಾಗಿದೆ"),
    ("PERSON_ID", "hall ticket no {} lost"),
]


@pytest.mark.parametrize("kind,text", FOUND)
def test_the_word_names_the_number(kind, text):
    for _ in range(12):
        v = MAKE[kind]()
        assert worded.find(text.format(v))[:1] == [(kind, v, text.index("{"), text.index("{") + len(v))], text


@pytest.mark.parametrize(
    "text", ["account {} opened for the electricity board", "gas account no {}", "खाता संख्या {} बिजली का"]
)
def test_an_account_is_a_bank_account_only_when_the_text_speaks_of_a_bank(text):
    v = MAKE["BANK"]()
    assert [f[0] for f in worded.find(text.format(v))] == ["PERSON_ID"]


def test_iban_and_the_other_checksums_do_not_need_the_nearest_word():
    from dpdp_guard.scanners import database

    assert not {"IBAN_CODE", "IN_AADHAAR", "IN_PAN", "CREDIT_CARD", "IN_BANK_ACCOUNT"} & database.WORD_DECIDES


def test_digits_of_every_script():
    assert worded.find("सदस्य क्रमांक ८८२१३")[0][:2] == ("PERSON_ID", "८८२१३")
    assert worded.find("পাসপোর্ট নম্বর M১২৩৪৫৬৭")[0][:2] == ("PASSPORT", "M১২৩৪৫৬৭")


# the exact form of an official number, beside a word for a thing or beside no telling word at all: 60 for each type
THINGS = """order {}|invoice no {}|ticket {} closed|tracking number {}|AWB {} in transit|batch {} expired|part no {}|serial {}
model {} in stock|SKU {}|room block {}|bill {} pending|voucher {}|challan no {}|coupon {} used|GRN {} received|PO {} raised
shipment {} left the hub|consignment {}|parcel {} returned|docket {}|lot {} rejected|engine {}|chassis {}|asset {} moved|
token {} issued|transaction {} failed|UTR {}|meter {} replaced|transformer {}|server {} down|error {}|build {}|firmware {}
tender {}|circular {}|vehicle {}|truck {} at the gate|item {} on rack four|product code {}|courier {} delayed|receipt {}
ref {}|see {}|{} is done|please check {}|sent {} today|{}|code {}|number {}|value {} stored|key {}|{} and {}|new {} came
ऑर्डर {} आया|बिल {} बाकी|टिकट {} रद्द|பில் {} செலுத்தப்பட்டது|ఆర్డర్ {} వచ్చింది|ಬಿಲ್ {} ಬಾಕಿ|অর্ডার {} এসেছে|passport office sent parcel {}
voter awareness camp order {}|driving school invoice {}|bank holiday, courier {}|licence server error {}|election duty vehicle {}"""
THINGS = [t.strip() for t in THINGS.replace("\n", "|").split("|") if t.strip()]


@pytest.mark.parametrize("kind", ["PASSPORT", "VOTER_ID", "DRIVING_LICENSE", "BANK"])
def test_look_alikes_are_not_reported(kind):
    assert len(THINGS) >= 60
    wrong = []
    for text in THINGS:
        for _ in range(5):
            wrong += [
                (text, f) for f in worded.find(text.format(MAKE[kind](), MAKE[kind]())) if f[0] in worded.OFFICIAL
            ]
    assert not wrong, wrong[:5]


@pytest.mark.parametrize(
    "text",
    """passport office opens at 1000|2 passport size photos, 350 rupees|voter list 2024 part 118|driving licence test slot 45, room 201
bank holiday on 26-01-2026|account opened on 12-05-2024|membership fee 5000|customer care 18001234567|patient capacity 250
employee count 4500|ISO 27001 certified|roll of paper 200 m|student strength 1200|policy of 2019|staff of 450|member since 2019
the patient waited in 2041|call 9876543210 after 5|version 10.2.345|Rs 45000 paid by the customer|₹ 125000|flight 6789 delayed
train 12627 left|GST 29ABCDE1234F1Z5|consumer court case 451 of 2023|library opens at 0930|ration shop 1123 closed
ग्राहक सेवा 18001234567|सदस्यता शुल्क 5000 रुपये|कुल मरीज 250|மொத்தம் 1200 மாணவர்கள்|మొత్తం 450 ఉద్యోగులు|""".replace("\n", "|")
    .strip("|")
    .split("|"),
)
def test_sentences_that_only_look_dangerous(text):
    assert worded.find(text) == [], text


def test_a_very_long_or_odd_text_is_fast_and_safe():
    import time

    began = time.monotonic()
    for text in (
        "passport " * 5000 + "M1234567",
        "A1" * 20000,
        "1-" * 20000,
        "ß" * 400 + " passport M1234567",
        "",
        None,
    ):
        worded.find(text)
    assert time.monotonic() - began < 3
