"""Job 2: which delicate facts about a person does a text speak of?

Question: {"id", "text"}. Answers: {id: {"kinds": [health, caste_tribe, ...]}}.
A report is stricter: it speaks of a column only when at least two of its texts surely name the same kind of fact."""

from bench import exams
from dpdp_guard import model_hints


def answer(asked: list[dict]) -> dict:
    said = exams.sure("facts", [q["text"] for q in asked])
    kinds = [[k for k in model_hints.FACTS if k in s and "any" in s] for s in said]
    return {q["id"]: {"kinds": k} for q, k in zip(asked, kinds, strict=True)}


def main() -> None:
    exams.sit(__doc__, ("id", "text"), answer)


if __name__ == "__main__":
    main()
