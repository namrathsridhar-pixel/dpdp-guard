"""Regression gate on the labelled corpus (owner brief §8). Fails if accuracy or privacy regress."""
from bench.accuracy import metrics, run, summary


def test_corpus_meets_targets_with_no_leaks_false_passes_or_duplicates():
    rows = run("all", ("standard",))
    s = summary(rows)
    o = s["overall"]
    assert o["TP"] + o["FN"] >= 100 and o["TN"] >= 100  # 40 web, 35 repo, 25 DB positives; 100+ clean
    assert o["precision"] >= 0.95 and o["recall"] >= 0.90, o
    assert o["leaks"] == 0 and o["false_pass"] == 0 and o["duplicates"] == 0
    for split in ("dev", "heldout"):
        assert s["split"][split]["precision"] >= 0.95, (split, s["split"][split])


def test_quick_mode_never_confirms_a_database_value_finding():
    rows = [r for r in run("all", ("quick",)) if r["source"] == "database"]
    assert rows and all(r["got"] != "Failed" for r in rows if r["rule"] in ("DB-SEC-001", "DB-SEC-003"))
    assert metrics(rows)["leaks"] == 0
