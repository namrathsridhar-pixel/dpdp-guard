"""A number in the code that is there as an example for a reader is never "Failed", and a link that cannot work is
never shown. Every number here is made up."""

import pytest

from dpdp_guard import report
from dpdp_guard.report import run_scan

PHONES = ["9812345670", "9723456781", "8867512340", "7012345698"]
AADHAAR = "6242 1594 0673"
HINTS = {  # file, line with {n}: an example for whoever reads the form, the comment, the API or the message
    "html placeholder": ("src/form.html", '<input name="mobile" placeholder="{n}">'),
    "html placeholder with words": ("src/form.html", '<input name="mobile" placeholder="Mobile, e.g. {n}">'),
    "jsx placeholder": ("src/Form.tsx", 'export const F = () => <input name="mobile" placeholder="{n}" />;'),
    "jsx expression": ("src/Form.tsx", "export const F = () => <input name=\"mobile\" placeholder={{'{n}'}} />;"),
    "flutter hint": ("lib/form.dart", "TextField(decoration: InputDecoration(labelText: 'Phone', hintText: '{n}'))"),
    "android hint": ("res/layout/a.xml", '<EditText android:id="@+id/phone" android:hint="{n}" />'),
    "help text": ("src/models.py", 'phone = CharField(help_text="{n}")'),
    "helper text": ("src/Form.jsx", 'const a = <TextField label="Phone" helperText="Like {n}" />;'),
    "comment e.g.": ("src/phone.py", "# phone, e.g. {n}\nx = 1"),
    "comment eg": ("src/phone.js", "// mobile number eg: {n}\nconst x = 1;"),
    "docstring": ("src/phone.py", 'def clean(p):\n    """Clean a phone number, for example {n}."""\n    return p'),
    "such as": ("src/phone.py", "# a mobile number such as {n}\nx = 1"),
    "looks like": ("src/phone.py", "# a phone looks like {n}\nx = 1"),
    "error text": ("src/v.js", 'if (!phone) throw new Error("Enter a valid mobile number like {n}");'),
    "pydantic example": ("src/s.py", 'phone: str = Field(..., example="{n}")'),
    "pydantic examples": ("src/s.py", 'phone: str = Field(..., examples=["{n}"])'),
    "json schema": ("src/schema.json", '{{"phone": {{"type": "string", "example": "{n}"}}}}'),
    "translation": ("src/en.json", '{{"phone_hint": "Example: {n}"}}'),
    "translation key": ("src/en.json", '{{"phone_placeholder": "{n}"}}'),
    "story": ("src/Card.stories.tsx", 'export const A = {{ args: {{ phone: "{n}" }} }};'),
    "mock file": ("src/mockUsers.js", 'export default [{{ phone: "{n}" }}];'),
    "mock ending": ("src/users.mock.ts", 'export default [{{ phone: "{n}" }}];'),
    "dummy file": ("src/dummy-data.js", 'export default [{{ phone: "{n}" }}];'),
    "telephone link": ("src/footer.html", '<p>Phone: <a href="tel:+91{n}">+91 {n}</a></p>'),
}
REAL = {  # looks alike, but nothing says that it is an example: still found
    "constant": ("src/users.py", 'ADMIN = {{"name": "Meena Iyer", "phone": "{n}"}}'),
    "assignment": ("src/users.py", 'owner_phone = "{n}"'),
    "comment about a person": ("src/users.py", "# Meena's mobile is {n}\nx = 1"),
    "json record": ("src/people.json", '{{"name": "Meena Iyer", "phone": "{n}"}}'),
    "settings to copy": (".env.example", "OWNER_PHONE={n}"),
    "sample of a laboratory": ("src/blood_sample.py", 'patient_phone = "{n}"'),
    "a hint before another value": ("src/a.html", '<input placeholder="Name" value="{n}" name="mobile">'),
    "example elsewhere in the line": ("src/a.py", 'phone = "{n}"  # not an example'),
    "a person who likes": ("src/a.py", 'note = "phone {n}, likes tea"'),
}


def scan(tmp_path, file, text):
    f = tmp_path / file
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text + "\n", encoding="utf-8")
    return run_scan(repo_url=str(tmp_path), allow_local=True)


def numbers(r, key="findings"):
    return [f for f in r[key] if f["rule_id"] == "CODE-SEC-001"]


@pytest.mark.parametrize("name", HINTS)
def test_an_example_for_a_reader_is_not_an_issue_and_not_hidden(tmp_path, name):
    file, line = HINTS[name]
    n = PHONES[len(name) % len(PHONES)]
    r = scan(tmp_path, file, line.format(n=n))
    assert not numbers(r), numbers(r)[0]["evidence"]
    seen = numbers(r, "sample_findings")
    assert seen and seen[0]["evidence"]["reason"] and seen[0]["outcome"] == "Needs Review"
    assert n not in str(r)  # never the value


@pytest.mark.parametrize("name", REAL)
def test_a_number_that_nothing_calls_an_example_is_still_found(tmp_path, name):
    file, line = REAL[name]
    assert numbers(scan(tmp_path, file, line.format(n=PHONES[len(name) % len(PHONES)])))


@pytest.mark.parametrize(
    "file,line",
    [
        ("src/a.py", f"# Aadhaar looks like {AADHAAR}\nx = 1"),
        ("src/a.html", f'<input name="aadhaar" placeholder="{AADHAAR}">'),
        ("src/a.html", '<input name="pan" placeholder="PCHPU4217V">'),
        ("src/a.py", "# PAN, for example PCHPU4217V\nx = 1"),
    ],
)
def test_the_same_for_aadhaar_and_pan(tmp_path, file, line):
    r = scan(tmp_path, file, line)
    assert not numbers(r) and numbers(r, "sample_findings")


def test_an_example_and_a_real_one_in_one_file(tmp_path):
    r = scan(tmp_path, "src/a.py", f'# phone, e.g. {PHONES[0]}\nowner_phone = "{PHONES[1]}"')
    assert [f["evidence"]["line"] for f in numbers(r)] == [2]
    assert [f["evidence"]["line"] for f in numbers(r, "sample_findings")] == [1]


def test_the_page_names_the_examples_apart_and_says_why_a_link_is_missing(tmp_path):
    import dpdp_guard.app  # noqa: F401  (it gives the page its menu)

    r = scan(tmp_path, "src/a.html", f'<input name="mobile" placeholder="{PHONES[0]}">')
    r["meta"].update(repo_url="https://github.com/acme/portal", repo_commit="a" * 40)
    r["sample_findings"].append(
        {**r["sample_findings"][0], "evidence": {"file": "[redacted]", "line": 2, "example": True}}
    )
    html = report.render_html(r, scan_id="x", user={"name": "A", "roles": ["admin"]}, can=lambda p: True)
    assert (
        "Looks like an example (2)" in html and "Not counted: tests, examples and files that are not shared (2)" in html
    )
    assert "A part of the file name is hidden" in html and "blob/" + "a" * 40 + "/src/a.html#L1" in html
    assert "%5Bredacted%5D" not in html


# ---------------------------------------------------------------- links
SHA, OLD = "a" * 40, "b" * 40
META = {"repo_url": "https://github.com/acme/portal", "repo_commit": SHA}


def test_a_find_in_an_old_version_opens_that_version():
    e = {"file": "src/old.py", "line": 3, "history": True, "commit": OLD[:8], "commit_full": OLD}
    assert report.src_link(META, e) == f"https://github.com/acme/portal/blob/{OLD}/src/old.py#L3"
    # scans from before this change know only a short name: today's file may be gone, so no link
    assert report.src_link(META, {**e, "commit_full": None}) is None
    assert "old version" in report.no_link(META, {**e, "commit_full": None})


@pytest.mark.parametrize("file", ["src/[redacted].py", "[redacted]"])
def test_a_hidden_file_name_has_no_link(file):
    assert report.src_link(META, {"file": file, "line": 3}) is None
    assert "hidden" in report.no_link(META, {"file": file, "line": 3})


def test_square_brackets_of_a_framework_are_no_hidden_name():
    assert report.src_link(META, {"file": "src/app/[id]/page.tsx", "line": 3}).endswith("/src/app/%5Bid%5D/page.tsx#L3")


def test_a_shortened_web_address_has_no_link():
    meta = {"site_url": "https://shop.example/", "cut_links": ["https://shop.example/index.php"]}
    assert report.src_link(meta, {"url": "https://shop.example/index.php"}) is None
    assert "privacy" in report.no_link(meta, {"url": "https://shop.example/index.php"})
    assert report.src_link(meta, {"url": "https://shop.example/about"}) == "https://shop.example/about"
    assert report.src_link(meta, {"url": "https://shop.example/[redacted]"}) is None


def test_the_history_of_a_repository_keeps_the_whole_name_of_the_commit(tmp_path):
    import subprocess

    git = lambda *a: subprocess.run(
        ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.com", *a],
        check=True,
        capture_output=True,
    )
    git("init", "-q")
    (tmp_path / "gone.py").write_text('db_password = "Tr0ub4dor-Horse-77"\n')
    git("add", "."), git("commit", "-qm", "one")
    git("rm", "-q", "gone.py")
    (tmp_path / "a.py").write_text("x = 1\n")
    git("add", "."), git("commit", "-qm", "two")
    r = run_scan(repo_url=str(tmp_path), allow_local=True)
    old = [f["evidence"] for f in r["findings"] if f["evidence"].get("history")]
    assert old and len(old[0]["commit_full"]) == 40 and old[0]["commit_full"].startswith(old[0]["commit"])
