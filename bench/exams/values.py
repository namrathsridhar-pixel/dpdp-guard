"""Job 3: which kind of data does a column hold? Only its values are read: the column gets a name that says nothing.

Question: {"id", "values": [texts]}. Answers: {id: kind or null}, a kind of model_hints.COLUMN_KINDS, or ILLNESS_IN_TEXT
when at least two of its texts speak about health. Columns of plain numbers get no answer: the model leaves them out."""

from bench import exams
from dpdp_guard import model_hints
from dpdp_guard.scanners import linkage


def answer(asked: list[dict]) -> dict:
    out = {}
    for q in asked:
        column = {"table": "t_1", "column": "f_1", "state": linkage.STATE_UNCHECKED, "type": None, "reason": ""}
        waiting = model_hints.basket()
        model_hints.keep(waiting, "t_1", "f_1", q["values"])
        model_hints.columns({"columns": [column], "questions": []}, waiting)
        hint = column.get("suggestion") or {"kinds": [], "from": ""}
        kinds = [k for k in hint["kinds"] if hint["from"] == "values"]
        kinds += ["ILLNESS_IN_TEXT"] if hint["from"] == "texts" and "health" in hint["kinds"] else []
        out[q["id"]] = kinds[0] if kinds else None
    return out


def main() -> None:
    exams.sit(__doc__, ("id", "values"), answer)


if __name__ == "__main__":
    main()
