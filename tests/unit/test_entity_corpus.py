"""Every identifier type recognised by value is proven on true values and look-alikes (bench/entity_corpus.py)."""

import random

import pytest

from bench.corpus import aadhaar, phone
from bench.entity_corpus import cases, measure
from dpdp_guard.scanners.database import by_chance
from dpdp_guard.validators import detect_all, proven_entities


@pytest.fixture(scope="module")
def results():
    return {m["type"]: m for m in measure()}


def test_no_false_alarm_on_any_look_alike(results):
    for m in results.values():
        assert m["alike_n"] >= 50 and m["alike"] == 0, m
        assert m["true_n"] >= 25 and m["true"] / m["true_n"] >= 0.85, m


def test_the_result_does_not_depend_on_one_lucky_set_of_values():
    for m in (m for seed in (1, 2, 3) for m in measure(seed)):
        assert m["alike"] == 0, m


def test_numbers_that_pass_a_checksum_by_luck_are_not_believed():
    refs = [str(400000000000 + 7919 * i) for i in range(100)]  # one in ten passes the Aadhaar checksum
    assert by_chance("rrn", refs) == {"AADHAAR"}
    r = random.Random(5)
    assert by_chance("holder_ref", [aadhaar(r) for _ in range(30)]) == set()  # every one passes: real numbers
    mixed = [f"ref {x} settled" for x in refs[:60]] + [f"ref {aadhaar(r)} settled" for _ in range(40)]
    assert "AADHAAR" not in by_chance("details", mixed)  # far more than luck explains
    assert by_chance("recipient", [phone(r) for _ in range(40)]) == set()
    assert by_chance("customer_no", [str(7000000000 + i) for i in range(40)]) == {"PHONE"}


def test_only_proven_types_can_fail_and_a_bank_branch_code_cannot(results):
    assert {k for k, m in results.items() if not m["can_fail"]} == {"IFSC code"}
    assert "IN_IFSC" not in proven_entities() and "IN_UPI" in proven_entities()


def test_look_alikes_and_true_values_are_different_values():
    for name, spec in cases().items():
        if name == "Date of birth":
            continue  # a date is a date: only the column says whether it is a birth date
        true = {v for vs in spec["true"].values() for v in vs}
        assert not true & {v for vs in spec["alike"].values() for v in vs}, name


@pytest.mark.parametrize(
    "text,context,certain",
    [
        ("KA01 20190012345", ["dl", "number"], True),
        ("KA01 20190012345", ["invoice", "no"], False),
        ("driving licence KA01 20190012345", None, True),
        ("4.18.2.77", ["client", "version"], False),
        ("signed in from ip 49.37.10.8", None, True),
        ("noreply@acme.in", None, False),
        ("asha.rao@gmail.com", None, True),
        ("someone@example.com", None, False),  # a domain reserved for examples
        ("12.9716, 77.5946", ["chart", "point"], False),
        ("3C:5A:B4:11:22:33", None, True),
        ("3C:5A:B4:11:22:33:44:55", None, False),  # part of a longer fingerprint
    ],
)
def test_context_decides_what_counts_as_proof(text, context, certain):
    assert [h[5] for h in detect_all(text, context)][:1] in ([certain], [] if not certain else None)


def test_uncertain_matches_are_still_masked():
    from dpdp_guard.masking import mask_text

    assert "77.5946" not in mask_text("at 12.9716, 77.5946") and "noreply@acme.in" not in mask_text(
        "by noreply@acme.in"
    )
