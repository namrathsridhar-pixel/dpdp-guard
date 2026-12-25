"""Job 1: which of twelve statements does a text of a privacy notice make?

Question: {"id", "text"}. Answers: {id: [numbers from 1 to 12]}.
Statement 9 (what the data is used for) is answered here, but a report never shows it: in English it is wrong too often."""

from bench import exams


def answer(asked: list[dict]) -> dict:
    said = exams.sure("notices", [q["text"] for q in asked])
    return {q["id"]: sorted(map(int, s)) for q, s in zip(asked, said, strict=True)}


def main() -> None:
    exams.sit(__doc__, ("id", "text"), answer)


if __name__ == "__main__":
    main()
