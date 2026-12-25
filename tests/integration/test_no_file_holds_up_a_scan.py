"""One small ordinary JavaScript file stopped a scan for ever: a pattern doubled its time with every backslash, and the time
limit was looked at only after a file had been read."""

import contextlib
import time

import pytest

from dpdp_guard import gazetteer, validators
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


@pytest.mark.parametrize("rule", ["CODE-SEC-002", "CODE-TP-002", "CODE-SEC-004"])
def test_a_code_file_that_was_left_out_is_never_part_of_a_pass(tmp_path, monkeypatch, rule):
    """Only the check for identifiers said that a file was left out. The others passed, whatever stood in that file."""
    left_out = "const md5 = require('md5');\nconsole.log(user.phone);\nsave(md5(user.password));\n"
    root = runaway(tmp_path, monkeypatch, {"a.py": "import os\n\nx = os.sep\n", "slow.js": left_out})
    r = repo.scan_path(root, time_budget_s=200, alone=True)
    assert rule not in r["executed"]
    assert "slow.js" in str(r["unproven"].get(rule)) and "too long" in str(r["unproven"].get(rule))


@pytest.mark.parametrize("rule", ["CODE-SEC-001", "CODE-SEC-002", "CODE-TP-002", "CODE-SEC-004"])
def test_a_file_that_cannot_be_opened_is_never_part_of_a_pass(tmp_path, monkeypatch, rule):
    """Another program can lock a file. It was dropped without a word, and every check passed without it."""
    (tmp_path / "a.py").write_text("import os\n\nx = os.sep\n")
    (tmp_path / "locked.py").write_text("print(user.phone)\n")
    read = repo.Path.read_text

    def locked(self, *a, **k):
        if self.name == "locked.py":
            raise PermissionError("used by another program")
        return read(self, *a, **k)

    monkeypatch.setattr(repo.Path, "read_text", locked)
    r = repo.scan_path(tmp_path)
    assert rule not in r["executed"]
    assert "locked.py" in str(r["unproven"].get(rule)) and "could not be opened" in str(r["unproven"].get(rule))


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


@pytest.mark.parametrize(
    "name,text",
    [
        ("x.py", "x = " + " + ".join(["'a'"] * 6000)),
        (
            "x.py",
            "def f(a):\n    if a == 0:\n        pass\n"
            + "".join(f"    elif a == {i}:\n        pass\n" for i in range(6000)),
        ),
        ("X.java", "class X { String x = " + " + ".join(['"a"'] * 6000) + "; }"),
        ("x.php", "<?php $x = " + " . ".join(["'a'"] * 6000) + ";"),
    ],
    ids=["python sum", "python elif", "java", "php"],
)
def test_one_very_deep_file_does_not_end_the_scan(tmp_path, name, text):
    (tmp_path / name).write_text(text)
    (tmp_path / "z.py").write_text('pan_number = "ABCPK' + '1234F"\n')
    r = repo.scan_path(tmp_path)
    assert [s["evidence"]["file"] for s in r["signals"] if s["rule_id"] == "CODE-SEC-001"] == ["z.py"]
    assert name in str(r["unproven"].get("CODE-SEC-001")) and "nested too deeply" in str(r["unproven"])


@pytest.mark.parametrize(
    "pattern,text",
    [
        (lambda: repo._CS_PROP, "public virtual" + "\n" * 20_000),
        (lambda: repo._PERIOD, "\n" * 50_000),
        (lambda: repo._OBJ_KEY, "\n" * 50_000),
        (lambda: repo._TS_FIELD, "public" + "\n" * 50_000),
        (lambda: syntax._BOUND_USER, "a:" + " " * 20_000),
        (lambda: syntax.AUDIT_CALL, "audit" + "." * 20_000),
        (lambda: syntax.WRITE_CALL, "db" + "." * 20_000),
        (lambda: syntax._CALL, "a" + "_" * 50_000),
        (lambda: gazetteer._HOUSE, "house" + "\n" * 50_000),
        (lambda: validators._ACCOUNT, "ac" + "\n" * 50_000),
    ],
    ids=lambda _: "",  # Windows allows no name of 50,000 characters
)
def test_no_pattern_grows_faster_than_the_text(pattern, text):
    """Empty lines or dots in a row once took four times as long for twice as many of them."""
    quick(lambda: list(pattern().finditer(text)))


def test_what_the_patterns_find_is_unchanged():
    assert repo._CS_PROP.findall("public virtual List<string> Names { get; set; }\npublic int? Age\n{\n  get;") == [
        "Names",
        "Age",
    ]
    assert repo._TS_FIELD.findall(
        "  @Column({ name: 'x' })\n  private readonly email?: string;\n  public: number;"
    ) == ["email", "public"]
    assert repo._PERIOD.findall("daily\n  weekly  \nnot daily") == ["daily", "weekly"]
    assert (
        repo._HISTORY.search("<maxHistory>30</maxHistory>")[1] == "30"
        and repo._HISTORY.search("max_history = 7")[1] == "7"
    )
    assert (
        gazetteer._HOUSE.search("House No. 12")
        and gazetteer._HOUSE.search("Flat no B12")
        and not gazetteer._HOUSE.search("household")
    )
    assert (
        validators._ACCOUNT.search("Account number: 123456789012")[1]
        == validators._ACCOUNT.search("a/c no.123456789012")[1]
    )


def test_a_copy_of_the_code_is_deleted_when_its_files_are_read_only(tmp_path, monkeypatch):
    """Git marks its files read-only, and Windows refuses to delete those: the whole history stayed behind."""
    import os
    import stat

    copy = tmp_path / "copy"
    (copy / ".git" / "objects").mkdir(parents=True)
    pack = copy / ".git" / "objects" / "x.pack"
    pack.write_bytes(b"history")
    pack.chmod(stat.S_IREAD)
    outside = tmp_path / "outside.txt"
    outside.write_text("not ours")
    outside.chmod(stat.S_IREAD)
    with contextlib.suppress(OSError):  # Windows allows links only to some users
        (copy / "link.txt").symlink_to(outside)
    real = os.unlink

    def as_on_windows(path, *a, dir_fd=None, **k):
        if not os.stat(path, dir_fd=dir_fd, follow_symlinks=False).st_mode & stat.S_IWRITE:
            raise PermissionError(13, "Access is denied", path)
        return real(path, *a, dir_fd=dir_fd, **k)

    monkeypatch.setattr(os, "unlink", as_on_windows)
    monkeypatch.setattr(os, "remove", as_on_windows)
    repo.wipe(copy)
    assert not copy.exists()
    assert outside.read_text() == "not ours" and not outside.stat().st_mode & stat.S_IWRITE  # a link is not followed
