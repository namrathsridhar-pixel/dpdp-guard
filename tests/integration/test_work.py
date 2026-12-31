"""What helps to plan a repair: law or good practice, effort, the order and the plan to download, and the question "Whose
number is this?" (SPEC 5, point 12 and the two additions for the page of an issue). Every number here is made up."""

import csv
import io
import json
import random
import re

import pytest
from test_systems import KIND, Org, _text, reports  # noqa: F401

from dpdp_guard import issues, register, rulepack, work
from dpdp_guard import policy as policy_mod
from dpdp_guard.report import run_scan
from dpdp_guard.scanners.repo import written_as


@pytest.fixture
def org(env):
    return Org(env)


def phone(n: int) -> str:
    return "98" + "".join(random.Random(n).choice("0123456789") for _ in range(8))


@pytest.fixture
def code(org, tmp_path):
    """scan(files): the next scan of one repository. Returns its open and closed issues by location."""
    sid, n, days = org.system("repo", "Course app"), iter(range(50)), iter(range(40, 0, -1))

    def scan(files: dict):
        root = tmp_path / str(next(n)) / "repo"
        for name, text in files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text, encoding="utf-8")
        r = run_scan(repo_url=str(root), mode="standard", allow_local=True)
        org.scan(sid, json.dumps(r, default=list), ago=next(days))
        return numbers()

    def numbers():
        user = org.storage.get_user(org.ids["priya"])
        return {i["where"]: i for i in issues.every("default", user) if i["phone"]}

    scan.now, scan.sid = numbers, sid
    return scan


def answer(org, i, say, who="priya"):
    return org.as_(who).post(f"/issues/{i['id']}/whose", data={"answer": say}, follow_redirects=False)


# ---------------------------------------------------------------- law or good practice, and effort
def test_every_check_has_an_effort_with_a_reason_and_never_hours():
    known = {rid for rid, r in rulepack.load()["rules"].items() if r["severity"] != "INFO"}
    known |= set(register.CHECKS) | set(policy_mod.CHECKS)
    w = work.words()
    assert known <= set(w["effort"])
    for size, why in [*w["effort"].values(), *w["files"].values()]:
        assert size in work.SIZES and why
        assert not re.search(r"\b(hours?|days?|weeks?|minutes?)\b", why)
    assert set(w["files"]) | set(w["practice"]) | set(w["other_law"]) <= set(w["effort"])


def test_the_law_is_named_only_where_it_asks_for_the_step():
    assert work.basis("DB-SEC-001") == {
        "required": True, "label": "Required by law", "short": "Rule 6", "name": "Rule 6(1)(a)", "note": "",
    }  # fmt: skip
    for rule in ("DB-INV-003", "DB-INV-004", "CODE-XB-001"):  # the law has no such list, and does not forbid it
        b = work.basis(rule)
        assert (b["required"], b["short"]) == (False, "Good practice") and not b["name"]
    assert work.basis("DB-UID-001")["short"] == "Another law"  # UIDAI's rule, not the DPDP Act's


def test_a_file_is_less_work_than_a_table():
    assert work.effort("DB-SEC-001")["size"] == "Medium" and work.effort("DB-SEC-001", True)["size"] == "Small"


def test_the_order_is_result_severity_people_effort():
    def issue(result="fix", severity="MAJOR", people=0, size="Small", system="A", where="x"):
        effort = {"rank": work.SIZES.index(size)}
        return {"open": True, "result": result, "severity": severity, "people": people, "effort": effort, "system": system, "where": where}  # fmt: skip

    wanted = [
        issue(severity="CRITICAL"),
        issue(people=900, size="Large"),
        issue(people=5),
        issue(size="Small"),
        issue(size="Medium"),
        issue("review", "BLOCKER", 10_000),
    ]
    for seed in range(20):
        mixed = random.Random(seed).sample(wanted, len(wanted))
        assert sorted(mixed, key=issues.order) == wanted


def test_the_page_and_the_lists_say_the_same(org, reports):  # noqa: F811
    for name, kind in KIND.items():
        org.scan(org.system(kind, name.title()), reports[name])
    c, user = org.as_("priya"), org.storage.get_user(org.ids["priya"])
    rows = [i for i in issues.every("default", user) if i["open"]]
    assert {i["effort"]["size"] for i in rows} == set(work.SIZES)
    top = next(i for i in rows if i["people"] > 1)
    page = _text(c.get(f"/issues/{top['id']}").text)
    assert f"Required by law : {top['basis']['name']}" in page
    assert f"{top['effort']['size']} effort: {top['effort']['why']}" in page and "Up to" in page and "people" in page
    advice = next(i for i in rows if not i["basis"]["required"])
    page = _text(c.get(f"/issues/{advice['id']}").text)
    assert "Good practice , not asked by the law" in page and "Open the official text" not in page
    got = c.get("/issues/plan.csv")
    plan = list(csv.DictReader(io.StringIO(got.text.lstrip("\ufeff"))))
    assert [r["What we found"] for r in plan] == [i["title"] for i in rows]
    assert [r["Effort"] for r in plan] == [i["effort"]["size"] for i in rows]
    assert {r["Asked by"] for r in plan} == {"Required by law", "Good practice"}
    assert all(r["How to fix it"] for r in plan) and {r["System"] for r in plan} == {i["system"] for i in rows}
    assert [r["People at most"] for r in plan] == [str(i["people"] or "") for i in rows]
    for i in {i["scan"]: i for i in rows if i["scan"]}.values():  # the plan of one system: the same columns and order
        mine = [x for x in rows if x["target"] == i["target"]]
        text = c.get(f"/scan/{i['scan']}/plan.csv").text.lstrip("\ufeff")
        one = list(csv.DictReader(io.StringIO(text)))
        assert list(one[0]) == list(plan[0])
        assert sorted(r["What we found"] for r in one) == sorted(x["title"] for x in mine)
        assert [r["Effort"] for r in one] == [x["effort"]["size"] for x in mine]
    only = list(csv.DictReader(io.StringIO(c.get("/issues/plan.csv?show=fix").text.lstrip("\ufeff"))))
    assert {r["Status"] for r in only} == {"Fix"} and 0 < len(only) < len(plan)
    assert org.as_("vic").get("/issues/plan.csv").status_code == 403


# ---------------------------------------------------------------- whose number is this?
@pytest.mark.parametrize(
    "line, name",
    [
        ("const WHATSAPP_NUMBER = '{}';", "WHATSAPP_NUMBER"),
        ('export const SUPPORT_PHONE = "+91{}";', "SUPPORT_PHONE"),
        ("const c = {{ name: 'x', phone: '{}' }};", "phone"),
        ('  "whatsapp": "{}",', "whatsapp"),
        ("CONTACT_NUMBER={}", "CONTACT_NUMBER"),
        ("phone: str = '{}'", "phone"),
        ("$config['owner_mobile'] = '{}';", "owner_mobile"),
        ("    'mobile' => '{}',", "mobile"),
        ("send_sms('{}', 'hello')", "send_sms()"),
        ("# call {} for help", ""),
        ("['9876501234'] = '{}'", ""),
    ],
)
def test_the_name_that_a_number_is_written_under(line, name):
    number = phone(1)
    assert written_as(line.format(number), number) == name


FILES = {
    "src/config.js": "const WHATSAPP_NUMBER = '{0}';\n\n\nconst OWNER_MOBILE = '{1}';\n",
    "src/other.js": "const WHATSAPP_NUMBER = '{2}';\n",
}


def files(a=1, b=2, c=3, before=""):
    return {k: before + v.format(phone(a), phone(b), phone(c)) for k, v in FILES.items()}


def test_our_business_number_closes_this_issue_only(org, code):
    seen = code(files())
    assert len(seen) == 3 and all(i["open"] for i in seen.values())
    mine = seen["src/config.js, line 1"]
    page = org.as_("priya").get(f"/issues/{mine['id']}").text
    assert "Whose number is this?" in page and "Our business number" in page and "A person&#39;s number" in page.replace("'", "&#39;")  # fmt: skip
    assert answer(org, mine, "ours").status_code == 303
    now = code.now()
    assert {k: i["open"] for k, i in now.items()} == {
        "src/config.js, line 1": False,
        "src/config.js, line 4": True,
        "src/other.js, line 1": True,
    }
    text = _text(org.as_("priya").get(f"/issues/{mine['id']}").text)
    assert "Closed: our business number" in text and "by priya" in text.lower() and "Whose number is this?" not in text
    # a closed page asks for nothing any more
    assert not [x for x in ("To fix", "What should be there", "Another decision", "effort:") if x in text]
    assert "Take the decision back" in text
    # the number is nowhere in what the app keeps about the answer
    kept = json.dumps([dict(r) for t in ("issue_notes", "issue_events", "audit") for r in org.storage._all(f"SELECT * FROM {t}")], default=str)  # fmt: skip
    assert "WHATSAPP_NUMBER" in kept and not any(phone(n)[:-4] in kept for n in (1, 2, 3))


def test_the_answer_holds_in_later_scans_until_the_number_changes(org, code):
    answer(org, code(files())["src/config.js, line 1"], "ours")
    moved = code(files(before="// a new line\n\n"))
    assert [k for k, i in moved.items() if not i["open"]] == ["src/config.js, line 3"]
    other = code(files(a=7))
    assert other["src/config.js, line 1"]["open"] and not other["src/config.js, line 1"]["answer"]
    assert "Whose number is this?" in org.as_("priya").get(f"/issues/{other['src/config.js, line 1']['id']}").text


def test_the_answer_ends_when_the_name_changes(org, code):
    answer(org, code(files())["src/config.js, line 1"], "ours")
    new = {k: v.replace("WHATSAPP_NUMBER", "DOCTOR_MOBILE") for k, v in files().items()}
    assert code(new)["src/config.js, line 1"]["open"]


def test_a_number_without_a_name_is_asked_about_by_every_scan(org, code):
    text = {"a.py": f"# call the phone {phone(4)} for help\n"}
    ((_, one),) = code(text).items()
    answer(org, one, "ours")
    assert not next(iter(code.now().values()))["open"]
    assert next(iter(code(text).values()))["open"]


def test_a_persons_number_is_a_problem_to_fix_and_stays_one(org, code):
    text = {"a.py": f"def notify():\n    send_sms('{phone(5)}', 'hello')\n"}
    ((_, one),) = code(text).items()
    assert one["result"] == "review"
    answer(org, one, "person")
    for seen in (code.now(), code(text)):
        ((_, i),) = seen.items()
        assert (i["result"], i["open"], i["answer"]) == ("fix", True, "person")
    page = _text(org.as_("priya").get(f"/issues/{one['id']}").text)
    assert "To fix" in page and "Whose number is this?" not in page and "A person's number: needs fixing" in page.replace("&#39;", "'")  # fmt: skip
    plan = csv.DictReader(io.StringIO(org.as_("priya").get("/issues/plan.csv").text.lstrip("\ufeff")))
    assert [r["Status"] for r in plan if r["Place"].startswith("a.py")] == ["Fix"]


def test_the_answer_can_be_taken_back(org, code):
    one = code(files())["src/config.js, line 1"]
    answer(org, one, "ours")
    assert org.as_("priya").post(f"/issues/{one['id']}/back").status_code == 200
    again = code.now()["src/config.js, line 1"]
    assert again["open"] and not again["answer"]


def test_who_may_answer_and_what_can_be_asked(org, code):
    seen = code(files() | {"db.py": f"PASSWORD = 'Sun{'flower'}9134'\n"})
    one = seen["src/config.js, line 1"]
    assert answer(org, one, "ours", "vic").status_code in (403, 404) and code.now()["src/config.js, line 1"]["open"]
    assert answer(org, one, "something").status_code == 409
    user = org.storage.get_user(org.ids["priya"])
    other = next(i for i in issues.every("default", user) if i["open"] and not i["phone"])
    assert answer(org, other, "ours").status_code == 409
    assert "Whose number is this?" not in org.as_("priya").get(f"/issues/{other['id']}").text


def test_the_numbers_on_every_page_follow_the_answer(org, code):
    one = code(files())["src/config.js, line 1"]
    count = lambda: re.search(r"<h1>([\d,]+) open", org.as_("priya").get("/issues").text)[1]  # noqa: E731
    before = int(count())
    answer(org, one, "ours")
    assert int(count()) == before - 1
    scan = one["scan"]
    text = org.as_("priya").get(f"/scan/{scan}/plan.csv").text
    assert "src/config.js:4" in text or "src/config.js, line 4" in text
    assert not re.search(r"src/config\.js(:1|, line 1)\b", text)
    assert "src/config.js, line 1" not in org.as_("priya").get(f"/systems/{code.sid}").text


def test_a_type_of_data_is_never_shown_as_a_code_word():
    assert issues.type_name("FILE", {}) == "Documents or images"
    assert issues.type_name("PAN|PHONE", {"PAN": "PAN", "PHONE": "Phone number"}) == "PAN or Phone number"
    assert issues.type_name("SOME_NEW_TYPE", {}) == "Some New Type"


def test_the_issue_page_never_says_the_same_sentence_twice(org, reports):  # noqa: F811
    org.scan(org.system("database"), reports["database with issues"])
    user = org.storage.get_user(org.ids["priya"])
    for i in [i for i in issues.every("default", user) if i["open"] and not i["basis"]["required"]]:
        page = org.as_("priya").get(f"/issues/{i['id']}").text
        said = re.findall(r"<p[^>]*>([^<]{12,})</p>", page[page.index('id="why"') :].split("</div>")[0])
        assert len({re.sub(r"\bthat \b", "", x) for x in said}) == len(said), said
