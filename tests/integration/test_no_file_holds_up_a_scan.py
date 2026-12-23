"""One small ordinary JavaScript file stopped a scan for ever: a pattern doubled its time with every backslash, and the time
limit was looked at only after a file had been read."""

import time

import pytest

from dpdp_guard.scanners import repo, syntax

CHECKS = r"""export function check(kind, value) {
  const rules = {
    email: /^[a-z0-9.!#$%&*+=?^_`{|}~-]+@[a-z0-9-]+$/i,
    phone: /^\+?\d{2}[\s-]?\d{5}[\s-]?\d{5}$/,
    date: /^\d{2}\/\d{2}\/\d{4}$/,
    amount: /^\d+(\.\d{1,2})?$/,
    name: /^\w+\s\w+$/,
    gst: /^\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z]\d$/,
    card: /^\d{4}\s\d{4}\s\d{4}\s\d{4}$/,
  };
  return rules[kind].test(value);
}
"""


def quick(what, seconds=3.0):
    start = time.monotonic()
    result = what()
    assert time.monotonic() - start < seconds
    return result


@pytest.mark.parametrize(
    "text",
    [
        CHECKS,
        "'" + "\\d" * 4000,  # a quote that is never closed
        "const a = `" + "\\\\" * 3000 + "x",
        '"' + "\\'" * 3000,
    ],
)
def test_texts_in_quotes_are_read_in_one_way_only(text):
    quick(lambda: syntax._STRING_TEXT.sub('""', text))


def test_texts_in_quotes_are_still_recognised():
    code = r'''a = "it\"s"; b = 'x\\'; c = """two
lines"""; d = `t\``; e = "never closed'''
    assert syntax._STRING_TEXT.sub("Q", code) == 'a = Q; b = Q; c = Q; d = Q; e = "never closed'


def test_a_picture_written_as_text_is_read_quickly(tmp_path):
    (tmp_path / "logo.json").write_text('{"logo": "' + "iVBORw0KGgoAAAANSUhEUgAA" * 4000 + '"}')
    quick(lambda: repo._analyse_file(tmp_path, tmp_path / "logo.json"), 6)


def test_a_schema_in_a_long_line_is_read_quickly():
    quick(lambda: repo._SCHEMA_OBJ.search("a" * 60_000))


def runaway(tmp_path, monkeypatch, files):
    """A worker that never answers for the file "slow.js": what a runaway pattern looks like from outside."""
    worker = tmp_path / "worker"
    worker.mkdir()
    (worker / "stuck_worker.py").write_text(
        "import json, os, sys, time\nfrom pathlib import Path\nfrom dpdp_guard.scanners.repo import _analyse_file\n"
        "job = json.loads(sys.stdin.read())\n"
        "time.sleep(float(os.environ.get('SLOW_START', '0')))\n"
        "print(json.dumps({'ready': True}), flush=True)\n"
        "for f in job['files']:\n"
        "    if f.endswith('slow.js'):\n        time.sleep(600)\n"
        "    print(json.dumps(_analyse_file(Path(job['root']), Path(f), job['own'])), flush=True)\n"
    )
    monkeypatch.setenv("PYTHONPATH", str(worker))
    monkeypatch.setattr(repo, "WORKER_ARGS", ["-m", "stuck_worker"])
    monkeypatch.setattr(repo, "FILE_SECONDS", 6.0)
    root = tmp_path / "shop"
    root.mkdir()
    for name, text in files.items():
        (root / name).write_text(text)
    return root


def test_a_file_that_never_ends_is_left_out_and_named(tmp_path, monkeypatch):
    pan = "ABCPK" + "1234F"  # made up
    files = {"a.py": "x = 1\n", "slow.js": "let a = 1;\n", "z.py": f'pan_number = "{pan}"\n'}
    root = runaway(tmp_path, monkeypatch, files)
    r = quick(lambda: repo.scan_path(root, time_budget_s=200, alone=True), 150)
    assert [s["evidence"]["file"] for s in r["signals"] if s["rule_id"] == "CODE-SEC-001"] == ["z.py"]  # it went on
    said = str(r["unproven"].get("CODE-SEC-001"))
    assert "slow.js" in said and "too long" in said and pan not in str(r)


def test_the_time_limit_of_the_scan_holds_inside_a_file(tmp_path, monkeypatch):
    root = runaway(tmp_path, monkeypatch, {"slow.js": "let a = 1;\n"})
    monkeypatch.setattr(repo, "FILE_SECONDS", 500.0)
    r = quick(lambda: repo.scan_path(root, time_budget_s=3, alone=True), 90)
    assert r["stats"]["timed_out"] and "CODE-SEC-001" not in r["executed"]  # never a pass


def test_a_worker_that_starts_slowly_costs_no_file(tmp_path, monkeypatch):
    """On a slow computer the start of the helper process was counted as time for its first file, which was left out."""
    root = runaway(tmp_path, monkeypatch, {"z.py": 'pan_number = "ABCPK' + '1234F"\n'})
    monkeypatch.setenv("SLOW_START", "8")
    r = repo.scan_path(root, time_budget_s=200, alone=True)
    assert [s["evidence"]["file"] for s in r["signals"] if s["rule_id"] == "CODE-SEC-001"] == ["z.py"]


def test_a_worker_that_never_starts_is_replaced(tmp_path, monkeypatch):
    root = runaway(tmp_path, monkeypatch, {"z.py": 'pan_number = "ABCPK' + '1234F"\n'})
    monkeypatch.setenv("SLOW_START", "600")
    monkeypatch.setattr(repo, "START_SECONDS", 1.0)
    r = quick(lambda: repo.scan_path(root, time_budget_s=200, alone=True), 60)
    assert [s["evidence"]["file"] for s in r["signals"] if s["rule_id"] == "CODE-SEC-001"] == ["z.py"]
