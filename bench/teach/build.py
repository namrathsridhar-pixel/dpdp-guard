"""Teach the optional open model (docs/user/models.md): made-up texts in, small tables of numbers out.

    python -m bench.teach.build [--notices FILE] [--facts FILE] [--out FILE]

The model itself is not changed. It turns a text into 384 numbers; for each kind of data one row of weights is learned
from the made-up texts in this folder (a logistic regression, solved exactly, so that two runs give the same numbers).
--notices and --facts: more texts with their answers, in the form of the practice exams. They are not kept here."""

from __future__ import annotations

import argparse
import base64
import json
import random
from collections import defaultdict
from pathlib import Path

import numpy as np

from dpdp_guard import local_models, model_hints, model_reader

HERE = Path(__file__).parent
OUT = Path(model_hints.__file__).with_name("model_lessons.json")
# how much the model may trust its lessons, and how sure it must be before it says something
TRUST = {"notices": 10, "facts": 5, "columns": 10, "names": 10}
CUT = {"notices": 0.8, "facts": 0.85, "columns": 0.85, "names": 0.92}


def fit(seen: np.ndarray, yes: np.ndarray, trust: float) -> np.ndarray:
    """One yes/no question for every label. A rare yes counts as much as the many no together."""
    x = np.hstack([seen.astype(float), np.ones((len(seen), 1))])
    calm = np.diag([1.0] * seen.shape[1] + [1e-6])
    out = []
    for y in yes.T.astype(float):
        n = max(y.sum(), 1)
        w = trust * np.where(y == 1, len(y) / (2 * n), len(y) / (2 * max(len(y) - n, 1)))
        q = np.zeros(x.shape[1])
        loss = lambda q, y=y, w=w: (w * (np.logaddexp(0, x @ q) - y * (x @ q))).sum() + 0.5 * q @ calm @ q
        for _ in range(60):
            p = 1 / (1 + np.exp(-(x @ q)))
            g = x.T @ (w * (p - y)) + calm @ q
            if np.abs(g).max() < 1e-7:
                break
            step = np.linalg.solve((x * (w * p * (1 - p))[:, None]).T @ x + calm, g)
            size = 1.0
            while loss(q - size * step) > loss(q) and size > 1e-6:
                size /= 2
            q = q - size * step
        out.append(q)
    return np.array(out).T


def lines(name: str) -> list[str]:
    return [x for x in (HERE / name).read_text(encoding="utf-8").split("\n") if x.strip()]


def texts(name: str, more: str | None, key: str) -> tuple[list[str], list[set]]:
    """notices.txt and facts.txt: language|labels|text."""
    rows = [x.split("|", 2) for x in lines(name)]
    things, labels = [t for _, _, t in rows], [set(filter(None, k.split(","))) for _, k, _ in rows]
    for x in json.loads(Path(more).read_text(encoding="utf-8")) if more else []:
        things.append(x["text"])
        labels.append({str(k) for k in x[key]})
    return things, labels


def lists() -> list[tuple[str, list[str]]]:
    """columns.txt: KIND|value|value ...; columns_ordinary.txt: lists that are about things."""
    own = [x.split("|") for x in lines("columns.txt")]
    return [(x[0], x[1:]) for x in own] + [("-", x.split("|")) for x in lines("columns_ordinary.txt")]


def made_up_columns() -> tuple[list[list[str]], list[set]]:
    """Several small columns from every list, and columns that mix lists of one kind, as in a real table."""
    rnd, things, labels, by_kind = random.Random(0), [], [], defaultdict(list)
    for kind, values in lists():
        by_kind[kind].append(values)
        for _ in range(5 if len(values) > 4 else 2):
            things.append(rnd.sample(values, min(len(values), rnd.choice((3, 4, 6, 8, 10)))))
            labels.append({kind})
    rnd = random.Random(1)
    for kind in ("NAME", "ADDRESS", "ILLNESS", "JOB_TITLE", "CASTE"):
        for _ in range(25):
            things.append([rnd.choice(rnd.choice(by_kind[kind])) for _ in range(model_hints.FIRST)])
            labels.append({kind})
    return things, labels


def names() -> tuple[list[tuple[str, str]], list[set]]:
    """names.txt: KIND: table.column table.column ..."""
    rows = [(k, w) for x in lines("names.txt") for k, all_ in [x.split(": ", 1)] for w in all_.split()]
    same = {"MENTAL_HEALTH": "HEALTH"}
    return [tuple(w.split(".", 1)) for _, w in rows], [{same.get(k, k)} for k, _ in rows]  # type: ignore[misc]


def examples(notices: str | None = None, facts: str | None = None) -> dict:
    """{job: (things, their labels, all labels)}"""
    n, f, c, m = texts("notices.txt", notices, "says"), texts("facts.txt", facts, "facts"), made_up_columns(), names()
    f = (f[0], [x | ({"any"} if x else set()) for x in f[1]])
    return {
        "notices": (*n, list(model_hints.STATEMENTS)),
        "facts": (*f, [*model_hints.FACTS, "any"]),
        "columns": (*c, list(model_hints.COLUMN_KINDS)),
        "names": (*m, sorted(set().union(*m[1]) - {"-"})),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--notices")
    ap.add_argument("--facts")
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()
    reader, name = model_reader.get(), model_reader.name()
    if reader is None or name is None:
        raise SystemExit("Install the model first: dpdp-guard models install indic-e5-small")
    jobs = {}
    for job, (things, own, labels) in examples(a.notices, a.facts).items():
        yes = np.array([[k in x for k in labels] for x in own])
        table = fit(np.asarray(model_hints.views(job, things, reader.vectors)), yes, TRUST[job])
        numbers = base64.b64encode(table.astype("<f2").tobytes()).decode()
        jobs[job] = {"labels": labels, "cut": CUT[job], "taught_with": len(things), "numbers": numbers}
        print(f"{job}: {len(things)} examples, {len(labels)} labels")
    head = {"model": name, "revision": local_models.catalogue()[name]["revision"]}
    Path(a.out).write_text(json.dumps({**head, "jobs": jobs}, indent=1) + "\n", encoding="utf-8")
    print(f"{a.out}: {Path(a.out).stat().st_size // 1000} KB")


if __name__ == "__main__":
    main()
