"""Job 4: what does a column hold, from its name and the name of its table?

Question: {"system", "table", "column"}, and "id" if there is one. Answers: the same list in the same order, with
"rules" (what the word lists of the product say), "model" (what the model says where the lists say nothing) and "kind"
(the one that spoke). The kinds are those of rulepack/dictionaries/pii_fields.yaml, and PERSONAL for another detail about
a person."""

from bench import exams
from dpdp_guard import datatypes, model_hints


def answer(asked: list[dict]) -> list[dict]:
    lists, out = datatypes.ColumnClassifier(), []
    cut = model_hints._cut("names")
    for a in range(0, len(asked), 200):
        some = asked[a : a + 200]
        marks = model_hints._marks("names", [(q["table"], q["column"]) for q in some])
        for q, m in zip(some, marks, strict=True):
            rules = lists.classify(q["column"], q["table"])
            model = None if rules else model_hints._best(m, cut)
            out.append({**q, "rules": rules, "model": model, "kind": rules or model})
    return out


def main() -> None:
    exams.sit(__doc__, ("id", "system", "table", "column"), answer)


if __name__ == "__main__":
    main()
