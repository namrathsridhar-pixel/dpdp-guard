"""The scripts that let the optional model sit an exam: an answer in the file never reaches the model."""

import json

import pytest

from bench import exams
from bench.exams import facts, names, notices, values
from dpdp_guard import model_hints as H


@pytest.fixture
def model(monkeypatch):
    """A stand-in for the model that says NAME, health or 1 for a text with a made-up word, and remembers what it saw."""
    seen = []
    words = {"notices": ("Zzback", "1"), "facts": ("zzsugar", "health"), "columns": ("Zzname", "NAME")}

    def marks(job, things):
        seen.extend(things)
        word, label = words.get(job, ("kin_", "PHONE"))
        yes = [word in " ".join(x if isinstance(x, (list, tuple)) else [x]) for x in things]
        return [{label: 0.99, "any": 0.99} if y and job == "facts" else {label: 0.99} if y else {} for y in yes]

    monkeypatch.setattr(H, "_marks", marks)
    monkeypatch.setattr(H.model_reader, "name", lambda: "small")
    return seen


def sit(job, tmp_path, monkeypatch, questions):
    (tmp_path / "q.json").write_text(json.dumps(questions), encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["exam", str(tmp_path / "q.json"), str(tmp_path / "a.json")])
    job.main()
    return json.loads((tmp_path / "a.json").read_text(encoding="utf-8"))


def test_notices(tmp_path, monkeypatch, model):
    asked = [
        {"id": "p1", "lang": "en", "text": "Zzback your yes in the app.", "says": ["ANSWER"]},
        {"id": "p2", "lang": "hi", "text": "Our shop opens at nine.", "says": ["ANSWER"]},
    ]
    assert sit(notices, tmp_path, monkeypatch, asked) == {"p1": [1], "p2": []}
    assert "ANSWER" not in str(model)


def test_delicate_facts(tmp_path, monkeypatch, model):
    asked = [
        {"id": "P1", "lang": "en", "text": "He has zzsugar.", "facts": ["ANSWER"]},
        {"id": "P2", "lang": "en", "text": "He has a bicycle.", "facts": ["ANSWER"]},
    ]
    assert sit(facts, tmp_path, monkeypatch, asked) == {"P1": {"kinds": ["health"]}, "P2": {"kinds": []}}
    assert "ANSWER" not in str(model)


def test_values_are_read_without_the_name_of_the_column(tmp_path, monkeypatch, model):
    asked = [
        {"id": 1, "kind": "ANSWER", "clear": "ANSWER", "blank": "f_1", "values": ["Zzname A", "Zzname B", "NA", ""]},
        {"id": 2, "kind": "ANSWER", "clear": "ANSWER", "blank": "f_2", "values": ["steel", "copper"]},
        {"id": 3, "kind": "ANSWER", "clear": "ANSWER", "blank": "f_3", "values": ["12", "13"]},
        {
            "id": 4,
            "kind": "ANSWER",
            "clear": "ANSWER",
            "blank": "f_4",
            "values": [f"He says he has zzsugar since {i}" for i in range(4)],
        },
    ]
    got = sit(values, tmp_path, monkeypatch, asked)
    assert got == {"1": "NAME", "2": None, "3": None, "4": "ILLNESS_IN_TEXT"}
    assert "ANSWER" not in str(model)


def test_names_are_asked_of_the_rules_first(tmp_path, monkeypatch, model):
    asked = [
        {"system": "s", "table": "people", "column": "email", "answer": "ANSWER"},
        {"system": "s", "table": "people", "column": "kin_9", "answer": "ANSWER", "neighbours": ["ANSWER"]},
        {"system": "s", "table": "bolts", "column": "thread", "answer": "ANSWER"},
    ]
    got = sit(names, tmp_path, monkeypatch, asked)
    assert [x["kind"] for x in got] == ["EMAIL", "PHONE", None] and [x["column"] for x in got] == [
        "email",
        "kin_9",
        "thread",
    ]
    assert [(x["rules"], x["model"]) for x in got] == [("EMAIL", None), (None, "PHONE"), (None, None)]
    assert "ANSWER" not in str(model)


def test_without_the_model_the_way_to_it_is_said(tmp_path, monkeypatch):
    monkeypatch.setattr(H.model_reader, "name", lambda: None)
    with pytest.raises(SystemExit, match="dpdp-guard models install"):
        sit(notices, tmp_path, monkeypatch, [])
    assert not (tmp_path / "a.json").exists()


def test_every_answer_that_an_exam_can_hold_is_left_out(tmp_path):
    (tmp_path / "q.json").write_text(json.dumps([{"id": 1, "text": "a", "says": [1], "facts": [2], "kind": "x"}]))
    assert exams.questions(str(tmp_path / "q.json"), ("id", "text")) == [{"id": 1, "text": "a"}]
