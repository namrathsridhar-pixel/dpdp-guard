"""Stage C2: fresh cases, written after the build with names not used while building. Each is a small made-up database with
one question: may this table be linked to people by its values, or not?"""

import random

import pytest
from every_column_helpers import build, person_name, phone, scan, states

ABOUT, OPEN = "About a person, type not known", "Not checked"
R = random.Random(77)
STATES = "AP AR AS BR CG GA GJ HR HP JH KA KL MP MH MN ML MZ NL OD PB RJ SK TN TS TR UP UK WB AN CH DN DL JK LA LD PY".split()
MEMBERS = [f"SHG{R.randint(10**6, 10**7 - 1)}" for _ in range(80)]
METERS = R.sample(range(10**11, 10**12), 80)
SKUS = [f"SK-{k:05d}" for k in range(80)]
CARDS = [f"{R.getrandbits(48):012x}" for _ in range(80)]


def pick(v):
    return lambda r, i: r.choice(v)


def nth(v):
    return lambda r, i: v[i % len(v)]


def text(r, i):
    return r.choice(["north", "south", "wet", "dry", "mixed soil"])


PEOPLE = {"nm": ("TEXT", lambda r, i: person_name(r)), "ph": ("TEXT", lambda r, i: phone(r))}


def one(parent, child, rows=80):
    """The state of the last column of the table "zx_9", and of its link column."""
    s = states(scan(build({**parent, "zx_9": child}, rows=rows)))
    return s[f"zx_9.{list(child)[-1]}"]


@pytest.mark.parametrize(
    "why, parent, child, expected",
    [
        (
            "a self-help group number",
            {"didi_list": {"grp": ("TEXT PRIMARY KEY", nth(MEMBERS)), **PEOPLE}},
            {"g": ("TEXT", pick(MEMBERS)), "z": ("TEXT", text)},
            ABOUT,
        ),
        (
            "an electricity meter of a household",
            {"grahak": {"meter": ("BIGINT PRIMARY KEY", nth(METERS)), **PEOPLE}},
            {"m": ("BIGINT", pick(METERS)), "z": ("REAL", lambda r, i: r.random())},
            ABOUT,
        ),
        (
            "a gate card",
            {"visitors_x": {"rfid": ("TEXT", nth(CARDS)), **PEOPLE}},
            {"tag": ("TEXT", pick(CARDS)), "z": ("TEXT", text)},
            ABOUT,
        ),
        (
            "state codes: one governor for each state",
            {"rajyapal": {"state_code": ("TEXT PRIMARY KEY", nth(STATES)), **PEOPLE}},
            {"st": ("TEXT", pick(STATES)), "z": ("REAL", lambda r, i: r.random())},
            OPEN,
        ),
        (
            "a product code that no person has",
            {
                "grahak": {"meter": ("BIGINT PRIMARY KEY", nth(METERS)), **PEOPLE},
                "maal": {"sku": ("TEXT PRIMARY KEY", nth(SKUS)), "w": ("TEXT", text)},
            },
            {"s": ("TEXT", pick(SKUS)), "z": ("TEXT", text)},
            OPEN,
        ),
        (
            "row numbers",
            {"grahak": {"id": ("INTEGER PRIMARY KEY", lambda r, i: i + 1), **PEOPLE}},
            {"k": ("INTEGER", lambda r, i: r.randint(1, 80)), "z": ("TEXT", text)},
            OPEN,
        ),
        (
            "six-digit row numbers without gaps",
            {"grahak": {"id": ("INTEGER PRIMARY KEY", lambda r, i: 400_000 + i), **PEOPLE}},
            {"k": ("INTEGER", lambda r, i: 400_000 + r.randint(0, 79)), "z": ("TEXT", text)},
            OPEN,
        ),
        (
            "a code that several people share",
            {"grahak": {"plan": ("TEXT", pick(SKUS[:20])), **PEOPLE}},
            {"p": ("TEXT", pick(SKUS[:20])), "z": ("TEXT", text)},
            OPEN,
        ),
        (
            "nine in ten found",
            {"didi_list": {"grp": ("TEXT PRIMARY KEY", nth(MEMBERS)), **PEOPLE}},
            {"g": ("TEXT", lambda r, i: MEMBERS[i] if i % 10 else f"SHG{i:07d}"), "z": ("TEXT", text)},
            OPEN,
        ),
        (
            "different letters, same shape",
            {"didi_list": {"grp": ("TEXT PRIMARY KEY", nth(MEMBERS)), **PEOPLE}},
            {"g": ("TEXT", lambda r, i: f"ABC{r.randint(10**6, 10**7 - 1)}"), "z": ("TEXT", text)},
            OPEN,
        ),
        (
            "a table about places that names its owner",
            {"didi_list": {"grp": ("TEXT PRIMARY KEY", nth(MEMBERS)), **PEOPLE}},
            {"changed_by": ("TEXT", pick(MEMBERS)), "z": ("TEXT", text)},
            OPEN,
        ),
    ],
    ids=lambda x: x if isinstance(x, str) and " " in x else "",
)
def test_fresh(why, parent, child, expected):
    rows = len(STATES) if "governor" in why else 80  # one row for each state
    assert one(parent, child, rows) == expected, why


def test_a_password_or_token_column_is_never_compared(monkeypatch):
    from dpdp_guard.scanners import value_links

    seen = []
    real = value_links.compare
    monkeypatch.setattr(
        value_links,
        "compare",
        lambda run, q, fq, child, column, parent, key, number, *rest: (
            seen.append((column, key)) or real(run, q, fq, child, column, parent, key, number, *rest)
        ),
    )
    scan(
        build(
            {
                "didi_list": {
                    "grp": ("TEXT PRIMARY KEY", nth(MEMBERS)),
                    "session_token": ("TEXT UNIQUE", nth(CARDS)),
                    **PEOPLE,
                },
                "zx_9": {
                    "g": ("TEXT", pick(MEMBERS)),
                    "auth_token": ("TEXT", pick(CARDS)),
                    "otp": ("TEXT", pick(CARDS)),
                    "z": ("TEXT", text),
                },
            },
            rows=80,
        )
    )
    assert ("g", "grp") in seen and not [x for x in seen if {"session_token", "auth_token", "otp"} & set(x)]


def test_five_hundred_tables_with_links_stay_inside_the_time_limit():
    import time

    tables = {
        f"didi_{k}": {"grp": ("TEXT PRIMARY KEY", nth([f"G{k:03d}{m[3:]}" for m in MEMBERS])), **PEOPLE}
        for k in range(60)
    }
    tables |= {
        f"zx_{k}": {"g": ("TEXT", pick([f"G{k % 60:03d}{m[3:]}" for m in MEMBERS])), "z": ("TEXT", text)}
        for k in range(440)
    }
    url, t0 = build(tables, rows=80), time.monotonic()
    r = scan(url)
    st = r["stats"]["value_links"]
    assert time.monotonic() - t0 < 60 and r["stats"]["complete"]
    assert st["found"] == 440 and st["left"] == 0 and len(r["inventory"]["columns"]) == 60 * 3 + 440 * 2
    print(st, round(time.monotonic() - t0, 1), "seconds")
