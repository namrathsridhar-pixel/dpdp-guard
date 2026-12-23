"""The lines of code beside a finding: the structure stays, everything that could be a real value goes."""

import pytest

from dpdp_guard.scanners import excerpt

KNOWN = {"aadhaar", "mobile", "full_name", "email"}
classify = lambda n: "X" if n.lower() in KNOWN else None
SECRETS = ["Ravi", "Kumar", "9845012345", "4987", "hunter2", "Kerala", "ravi@", "Mother", "ABCPE1234F", "Pr0d"]

PY = '''import logging
"""Ravi Kumar 9845012345
wrote this"""
@app.post("/learners")
def register(full_name: str, aadhaar: str):  # ask Ravi Kumar, 9845012345
    log.info(f"Registering Ravi {full_name} aadhaar={aadhaar!r} {'Kumar'}")
    note = """
    Ravi Kumar
    """; other = 4987563210
    DB_PASSWORD = "Pr0d-Kerala#Rain77"
    connect(host="x", password='hunter2', mobile = "9845012345")
    return {"status": "ok", "Ravi": rb"ABCPE1234F"}
'''
JS = """// Ravi Kumar
const re = /"/g, who = "Ravi"; /* Kumar
9845012345 */
app.post("/learners", (req, res) => {
  const quote = s.replace(/[`'"]/g, 'Kumar');
  console.log(`Registering Ravi ${req.body.aadhaar} ${mobile}`);
  const q = `line one
  Ravi Kumar ${"Mother"}
  `;
  save({ email: "ravi@x.in", n: 9845012345 });
});
"""
TSX = """export function Card() {
  console.log("Ravi", email);
  return <p title="Kumar">Call Ravi (Mother) 9845012345</p>;
}
"""
JAVA = '''class A {
  // Ravi Kumar
  @PostMapping("/learners")
  void save(String mobile) {
    String t = """
      Ravi Kumar 9845012345
      """;
    log.info("Saved Ravi {}", mobile); char c = 'R'; long n = 9845012345L;
  }
}
'''
GO = """package main
func save(mobile string) {
	raw := `Ravi "Kumar"
	9845012345`
	log.Printf("Ravi %s", mobile) // Kumar
}
"""


def show(tmp_path, name, source, line, flows=()):
    (tmp_path / name).write_bytes(source.encode())
    e = {"file": name, "line": line}
    excerpt.attach(tmp_path, [{"evidence": e}], classify, flows)
    return e


@pytest.mark.parametrize(
    "name, source", [("a.py", PY), ("a.js", JS), ("a.ts", JS), ("a.tsx", TSX), ("a.java", JAVA), ("a.go", GO)]
)
def test_no_value_is_ever_shown(tmp_path, name, source):
    for line in range(1, source.count("\n") + 1):
        text = str(show(tmp_path, name, source, line))
        assert not [s for s in SECRETS if s in text], (line, text)


@pytest.mark.parametrize("end", ["\n", "\r\n"])
def test_the_structure_stays(tmp_path, end):
    flows = [{"file": "a.py", "line": 6, "field": f, "call": "log.info"} for f in ("aadhaar", "full_name")]
    e = show(tmp_path, "a.py", PY.replace("\n", end), 6, flows)
    code = {x["n"]: x["text"] for x in e["code"]}
    assert code[4] == '@app.post("/learners")' and code[5] == "def register(full_name: str, aadhaar: str):"
    assert code[6].startswith('    log.info(f"…') and "{full_name}" in code[6] and "{aadhaar}" in code[6]
    assert e["names"] == ["aadhaar", "full_name"] and e["call"] == "log.info"
    assert [(p["kind"], p["text"]) for p in e["path"]] == [("route", "POST /learners"), ("function", "register()")]


def test_javascript_shows_the_route_and_the_names(tmp_path):
    e = show(tmp_path, "a.js", JS, 6)
    line = next(x["text"] for x in e["code"] if x["n"] == 6)
    assert "console.log(`…" in line and "{req.body.aadhaar}" in line and "{mobile}" in line
    assert e["path"][0] == {"kind": "route", "text": "POST /learners", "line": 4}


def test_page_text_is_never_shown_only_the_marked_line(tmp_path):
    assert [x["n"] for x in show(tmp_path, "a.tsx", TSX, 2)["code"]] == [2]


@pytest.mark.parametrize("source", ["def f(:\n  x = 'Ravi'\n", 'x = """Ravi\n'])
def test_a_file_that_cannot_be_read_has_no_lines(tmp_path, source):
    assert "code" not in show(tmp_path, "a.py", source, 2 if "def" in source else 1)


def test_settings_show_the_name_only(tmp_path):
    assert show(tmp_path, ".env", "SMTP_PASSWORD=hunter2\n", 1)["code"] == [{"n": 1, "text": "SMTP_PASSWORD= …"}]
    assert "code" not in show(tmp_path, "people.csv", "password,name\nhunter2,Ravi\n", 2)
    assert "code" not in show(tmp_path, "b.yml", "contact: Ravi Kumar\n", 1)
