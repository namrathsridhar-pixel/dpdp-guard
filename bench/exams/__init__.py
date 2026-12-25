"""The optional open model (docs/user/models.md) sits an exam: one script for each of its four jobs.

    python -m bench.exams.notices QUESTIONS.json ANSWERS.json
    python -m bench.exams.facts   QUESTIONS.json ANSWERS.json
    python -m bench.exams.values  QUESTIONS.json ANSWERS.json
    python -m bench.exams.names   QUESTIONS.json ANSWERS.json

An exam is a JSON list of made-up questions. Only the fields that belong to the question are read: an answer in the file
is thrown away before the model is asked. The answers come from the code and the levels of certainty of the product.
Exams are kept outside this repository, and nothing here marks them."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from dpdp_guard import model_hints


def questions(path: str, fields: tuple[str, ...]) -> list[dict]:
    asked = json.loads(Path(path).read_text(encoding="utf-8"))
    return [{k: x[k] for k in fields if k in x} for x in asked]


def sit(about: str, fields: tuple[str, ...], answer) -> None:
    """answer(questions) -> what the judge reads."""
    ap = argparse.ArgumentParser(description=about, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("questions", help="the exam, a JSON list")
    ap.add_argument("answers", help="the file to write")
    a = ap.parse_args()
    if not model_hints.model_reader.name():
        raise SystemExit("Install the model first: dpdp-guard models install indic-e5-small")
    asked, t0 = questions(a.questions, fields), time.monotonic()
    given = answer(asked)
    Path(a.answers).write_text(json.dumps(given, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    print(f"{len(asked)} questions in {time.monotonic() - t0:.0f} s. The answers are in {a.answers}")


def sure(job: str, texts: list[str]) -> list[set]:
    """The labels of each text that the model is sure enough of to say them in a report."""
    cut = model_hints.lessons()["jobs"][job]["cut"]
    out: list = []
    for a in range(0, len(texts), 200):
        out += [{k for k, x in m.items() if x >= cut} for m in model_hints._marks(job, texts[a : a + 200])]
    return out
