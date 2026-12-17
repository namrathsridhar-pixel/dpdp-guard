"""India-specific identifier validators (FR-2.3)."""
import re

_D = [[0,1,2,3,4,5,6,7,8,9],[1,2,3,4,0,6,7,8,9,5],[2,3,4,0,1,7,8,9,5,6],[3,4,0,1,2,8,9,5,6,7],
      [4,0,1,2,3,9,5,6,7,8],[5,9,8,7,6,0,4,3,2,1],[6,5,9,8,7,1,0,4,3,2],[7,6,5,9,8,2,1,0,4,3],
      [8,7,6,5,9,3,2,1,0,4],[9,8,7,6,5,4,3,2,1,0]]
_P = [[0,1,2,3,4,5,6,7,8,9],[1,5,7,6,2,8,3,0,9,4],[5,8,0,3,7,9,6,1,4,2],[8,9,1,6,0,4,3,5,2,7],
      [9,4,5,3,1,2,6,8,7,0],[4,2,8,6,5,7,3,9,0,1],[2,7,9,3,8,0,6,4,1,5],[7,0,4,6,9,1,3,2,5,8]]


def verhoeff_valid(num: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(num)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


def is_aadhaar(s: str) -> bool:
    d = re.sub(r"[\s-]", "", s)
    return bool(re.fullmatch(r"[2-9]\d{11}", d)) and verhoeff_valid(d)


def is_pan(s: str) -> bool:
    # 4th char = holder type (P person, C company, H HUF, F firm, A AOP, T trust, B BOI, L local, J AJP, G govt)
    return bool(re.fullmatch(r"[A-Z]{3}[PCHFATBLJG][A-Z]\d{4}[A-Z]", s))


def luhn_valid(num: str) -> bool:
    d = [int(x) for x in num][::-1]
    total = sum(d[0::2]) + sum(sum(divmod(2 * x, 10)) for x in d[1::2])
    return total % 10 == 0


def is_card(s: str) -> bool:
    d = re.sub(r"[\s-]", "", s)
    return 13 <= len(d) <= 19 and d.isdigit() and d[0] in "3456" and luhn_valid(d)


def is_indian_mobile(s: str) -> bool:
    d = re.sub(r"[\s-]", "", s)
    d = re.sub(r"^(\+91|0091|91|0)(?=\d{10}$)", "", d)
    return bool(re.fullmatch(r"[6-9]\d{9}", d)) and len(set(d)) > 2


# Candidate patterns in source text; each candidate is then validated.
CANDIDATES = [
    ("AADHAAR", re.compile(r"(?<![\d])[2-9]\d{3}[\s-]?\d{4}[\s-]?\d{4}(?![\d])"), is_aadhaar),
    ("PAN", re.compile(r"(?<![A-Z0-9])[A-Z]{5}\d{4}[A-Z](?![A-Z0-9])"), is_pan),
    ("CARD", re.compile(r"(?<![\d])(?:\d[\s-]?){12,18}\d(?![\d])"), is_card),
    ("PHONE", re.compile(r"(?<![\d+])(?:\+91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?![\d])"), is_indian_mobile),
]


def find_identifiers(text: str):
    """Yield (category, raw_value) for validated identifiers in text."""
    seen = set()
    for cat, rx, fn in CANDIDATES:
        for m in rx.finditer(text):
            v = m.group(0)
            if v in seen or not fn(v):
                continue
            seen.add(v)
            yield cat, v
