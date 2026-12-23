"""The picture on the Data map: which tables are about a person, and which ones lead to a person, step by step."""

from __future__ import annotations

ROWS = 12  # tables drawn in one column; the others are counted, never dropped without a word
WIDTH, HEIGHT, GAP_X, GAP_Y, TOP = 210, 34, 74, 12, 34
LETTERS = 25  # of a name that fit in a box
TITLES = ["About a person", "Lead to a person", "Two steps away", "Three steps away"]


def short(name: str, most: int = LETTERS) -> str:
    return name if len(name) <= most else name[: most - 1] + "…"


def picture(tables: list[dict]) -> dict | None:
    """Boxes and lines for the tables that lead to a person, and the names of those that do not.

    tables: the Data map's tables, in the order of the fix list. None when no structure is known (an older report)."""
    known = [t for t in tables if "steps" in t]
    if not known:
        return None
    step_of = {t["name"]: t["steps"] for t in known}
    layers = [[t for t in known if t["steps"] == n] for n in range(len(TITLES))]
    layers = [x for x in layers if x]
    uses: dict[str, int] = {}
    for t in known:
        for x in t["links"]:
            uses[x["to"]] = uses.get(x["to"], 0) + 1
    boxes, at, more = [], {}, []
    for n, layer in enumerate(layers):
        rank = lambda t: (-t["counts"]["fix"], -t["counts"]["check"], -uses.get(t["name"], 0), t["name"])  # noqa: E731
        shown = sorted(layer, key=rank)[:ROWS]
        x = n * (WIDTH + GAP_X)
        for i, t in enumerate(shown):
            y = TOP + i * (HEIGHT + GAP_Y)
            status = "fix" if t["counts"]["fix"] else "check" if t["counts"]["check"] else "ok"
            boxes.append({"x": x, "y": y, "name": t["name"], "text": short(t["short"]), "status": status})
            at[t["name"]] = (x, y)
        if len(layer) > ROWS:
            more.append({"x": x, "y": TOP + ROWS * (HEIGHT + GAP_Y) + 16, "n": len(layer) - ROWS})
    lines = []
    for t in known:
        if t["name"] not in at:
            continue
        drawn = set()
        for link in t["links"]:
            to = link["to"]
            if to not in at or to in drawn or step_of[to] is None or step_of[to] >= (t["steps"] or 0):
                continue  # only the way to a person: every other link is listed with its table
            drawn.add(to)
            (x1, y1), (x2, y2) = at[t["name"]], at[to]
            lines.append(
                {
                    "x1": x1,
                    "y1": y1 + HEIGHT / 2,
                    "x2": x2 + WIDTH,
                    "y2": y2 + HEIGHT / 2,
                    "sure": link["how"] == "declared",
                    "from": t["name"],
                    "to": to,
                }
            )
    rows = max((min(len(x), ROWS) for x in layers), default=0)
    return {
        "boxes": boxes,
        "lines": lines,
        "more": more,
        "titles": [
            {"x": n * (WIDTH + GAP_X), "text": TITLES[x[0]["steps"]], "n": len(x)} for n, x in enumerate(layers)
        ],
        "width": max(1, len(layers)) * (WIDTH + GAP_X) - GAP_X,
        "height": TOP + rows * (HEIGHT + GAP_Y) + (24 if more else 0),
        "box": {"w": WIDTH, "h": HEIGHT},
        "beside": any(
            step_of.get(x["to"]) == t["steps"] is not None and x["to"] != t["name"] for t in known for x in t["links"]
        ),
        "guessed": any(not x["sure"] for x in lines),
        "alone": [{"name": t["name"], "short": t["short"]} for t in known if t["steps"] is None],
    }
