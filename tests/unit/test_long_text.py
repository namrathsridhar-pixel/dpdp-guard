"""A long text without a space, such as a picture stored as text, must not hold up a scan."""

import random
import re
import time

from dpdp_guard.scanners import database

OLD = re.compile(r"[^\W\d_][^\s\d]+\s+[^\W\d_]")  # what the search for a sentence meant before it was made fast


def test_a_long_word_is_read_at_once():
    t0 = time.perf_counter()
    for text in ("x" * 60_000, "a." * 30_000, "-" * 60_000, "ab-" * 20_000):
        assert not database._SENTENCE.search(text)
    assert time.perf_counter() - t0 < 1


def test_a_sentence_means_what_it_meant_before():
    r = random.Random(7)
    for _ in range(20_000):
        text = "".join(r.choices("aé-_.7 \n", k=r.randint(1, 9)))
        assert bool(database._SENTENCE.search(text)) == bool(OLD.search(text)), repr(text)
