"""`dpdp-guard demo seed` prints safely when its output goes to a file in a Windows code page (cp1252)."""

import io
import re
import sys
from pathlib import Path

from dpdp_guard import cli, demo


def test_seed_messages_encode_in_the_windows_code_page():
    src = Path(demo.__file__).read_text(encoding="utf-8")
    found = re.findall(r'say\(\s*f?"([^"]*)"', src)
    assert len(found) > 5
    for text in found:
        text.encode("cp1252")  # raises if a message cannot be written to a redirected file on Windows


def test_demo_output_replaces_what_the_code_page_cannot_print(monkeypatch):
    raw = io.BytesIO()
    out = io.TextIOWrapper(raw, encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", out)
    cli._printable_stdout()
    print("Settings → Password · done")
    out.flush()
    assert raw.getvalue().decode("cp1252").strip() == "Settings ? Password · done"
