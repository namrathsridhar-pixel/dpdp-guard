"""Stage C2: an answer about one column suggests the same answer for columns that look the same. A suggestion is only that:
no column is ever cleared by itself, and a person ticks every one."""

import pytest

from dpdp_guard.scanners import linkage


def col(
    table, column, state="About a person, type not known", shape="1 letter, 3 digits", ty="TEXT", to="", question=None
):
    return {
        "table": table,
        "column": column,
        "state": state,
        "type": None,
        "question": question,
        "data_type": ty,
        "fingerprint": f"{ty}|{shape}|{to}",
    }


def answer(table, column, said="not", of=None):
    return {
        "table": table,
        "column": column,
        "answer": said,
        "reason": "a batch of the print job",
        "fingerprint": of or "TEXT|1 letter, 3 digits|",
    }


GIVEN = col("orders", "print_batch", state="Not personal")


def found(*columns, given=GIVEN, said="not", answers=None):
    got = linkage.suggestions([given, *columns], answers or [answer(given["table"], given["column"], said)])
    return [(c["table"], c["column"]) for s in got for c in s["columns"]]


def test_the_same_last_words_type_shape_and_kind_of_table():
    assert found(col("returns", "print_batch"), col("invoices", "old_print_batch")) == [
        ("invoices", "old_print_batch"),
        ("returns", "print_batch"),
    ]


@pytest.mark.parametrize(
    "other",
    [
        col("returns", "exam_batch"),  # only the last word is the same
        col("returns", "print_batch", shape="4 digits"),
        col("returns", "print_batch", ty="INTEGER"),
        col("returns", "print_batch", state="Not checked", question="bulk"),  # another kind of table
        col("returns", "print_batch", state="Proven"),  # its values already say what it is
        col("returns", "print_batch", state="Not personal"),
        col("returns", "print_batch", shape="mixed", to="customers"),  # it points at a person
    ],
)
def test_what_does_not_look_the_same_is_never_suggested(other):
    assert not found(other)


def test_one_word_names_need_the_whole_name():
    assert found(col("b", "batch"), col("c", "exam_batch"), given=col("a", "batch", state="Not personal")) == [
        ("b", "batch")
    ]


def test_a_name_that_may_hurt_someone_is_never_suggested_as_not_personal():
    g = col("a", "health_code", state="Not personal")
    assert not found(col("b", "health_code"), given=g)
    assert found(col("b", "health_code"), given=col("a", "health_code"), said="about") == [("b", "health_code")]


def test_mixed_shapes_say_nothing_and_answered_columns_are_left_out():
    g = col("a", "print_note", state="Not personal", shape="mixed")
    assert not found(
        col("b", "print_note", shape="mixed"), given=g, answers=[answer("a", "print_note", of="TEXT|mixed|")]
    )
    both = [answer("orders", "print_batch"), answer("returns", "print_batch", "about")]
    assert not found(col("returns", "print_batch"), answers=both)


def test_an_answer_that_went_stale_suggests_nothing():
    assert not found(col("returns", "print_batch"), answers=[answer("orders", "print_batch", of="INTEGER|4 digits|")])
