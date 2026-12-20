"""Regression gate on the labelled corpus (owner brief §8). Fails if accuracy or privacy regress."""
import json
from pathlib import Path

from bench.accuracy import metrics, published, run, summary

PUBLISHED = Path(__file__).resolve().parents[1] / "src/dpdp_guard/accuracy.json"


def test_corpus_meets_targets_with_no_leaks_false_passes_or_duplicates():
    rows = run("all", ("standard",))
    s = summary(rows)
    o = s["overall"]
    assert o["n"] >= 300 and o["TP"] + o["FN"] >= 100 and o["TN"] >= 100  # brief §13.4: at least 300 labelled cases
    assert o["precision"] >= 0.97 and o["recall"] >= 0.90, o  # brief §7: precision ≥ 0.97 for Failed results
    for rid, m in s["rule"].items():  # every rule that can fail meets the bar on its own
        if m["TP"] + m["FP"]:
            assert m["precision"] >= 0.97, (rid, m)
    # the report shown in the app ("How we test") is this run, not an older one
    assert json.loads(PUBLISHED.read_text()) == json.loads(json.dumps(published(s))), \
        "Refresh it: python -m bench.accuracy --publish src/dpdp_guard/accuracy.json"
    assert o["leaks"] == 0 and o["false_pass"] == 0 and o["duplicates"] == 0
    for split in ("dev", "heldout"):
        assert s["split"][split]["precision"] >= 0.95, (split, s["split"][split])


def test_quick_mode_never_confirms_a_database_value_finding():
    rows = [r for r in run("all", ("quick",)) if r["source"] == "database"]
    assert rows and all(r["got"] != "Failed" for r in rows if r["rule"] in ("DB-SEC-001", "DB-SEC-003"))
    assert metrics(rows)["leaks"] == 0
