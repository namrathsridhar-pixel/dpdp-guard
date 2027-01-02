"""Several repositories of one product (SPEC 5, point 1): a web app and its API, two APIs with different data, and one that
nobody scanned. Everything is made up."""

import shutil
import uuid

import pytest
from helpers import as_user, member

from dpdp_guard import issues, linked, report, storage

WEB = {"package.json": '{"name":"web","dependencies":{"react":"18.0.0","axios":"1.7.0"}}', "src/Signup.jsx": """
import axios from "axios";
export function Signup() {
  const send = async (form) => { await axios.post("/api/signup", { email: form.email, mobile: form.mobile, fullName: form.fullName }); };
  return <form onSubmit={send}><input name="email"/><input name="mobile"/></form>;
}
"""}  # fmt: skip
API = {"package.json": '{"name":"api","dependencies":{"express":"4.19.2"}}', "src/server.js": """
const app = require("express")();
app.post("/api/signup", async (req, res) => { await db.users.create({ email: req.body.email, mobile: req.body.mobile }); res.json({}); });
app.post("/api/grievance", requireLogin, async (req, res) => { await db.grievances.create({ userId: req.user.id, text: req.body.text }); res.json({}); });
app.listen(3000);
"""}  # fmt: skip
LOGS = {"ops/logrotate.conf": "/var/log/app/*.log {\n  daily\n  rotate 400\n  maxage 400\n}\n"}
ORDERS = {"package.json": '{"name":"orders","dependencies":{"express":"4.19.2"}}', "src/server.js": """
const app = require("express")();
app.get("/api/signup", async (req, res) => { res.json(await fetch("http://localhost:3000/api/grievance")); });
app.post("/api/orders", async (req, res) => { await db.orders.create({ email: req.body.email, mobile: req.body.mobile }); res.json({}); });
app.listen(3001);
"""}  # fmt: skip


@pytest.fixture
def client(env):
    """An Admin, who may put systems into a product."""
    return as_user(env, member(storage, "asha", ["admin"])["id"])


@pytest.fixture
def shop(client, tmp_path):
    """Makes systems: shop(name, files, product) gives the ID of a repository that was scanned. files None: never scanned."""

    def make(name, files, product="", state="complete"):
        sid = storage.save_source(None, "repo", name, f"https://git.example/shop/{name}", {}, "Asha")
        if product:
            have = {p["name"]: p["id"] for p in storage.products()}
            storage.source_meta(
                sid, "Asha", product_id=have.get(product) or storage.product_save(product, "", "", "Asha")
            )
        return scan(sid, name, files, state) if files is not None else sid

    def scan(sid, name, files, state="complete"):
        at = tmp_path / name
        shutil.rmtree(at, ignore_errors=True)
        for path, text in files.items():
            (at / path).parent.mkdir(parents=True, exist_ok=True)
            (at / path).write_text(text, encoding="utf-8")
        r = report.run_scan(repo_url=str(at), mode="standard", allow_local=True)
        r["meta"]["run_state"] = state
        no = uuid.uuid4().hex[:12]
        storage.create_scan(no, f"https://git.example/shop/{name}", "", name, source_id=sid)
        storage.update_scan(no, status="done", report=r)
        return sid

    make.scan = scan
    return make


def found(sid, rid):
    return next((i for i in issues.every() if i["source_id"] == sid and i["place"] == rid), None)


LOG, CONSENT = "CODE-SEC-007", "CODE-CON-001"


def test_the_sign_up_example(shop):
    """The web app calls the API, and the API keeps its logs long enough. So the web app is not asked for it."""
    web, api = shop("web", WEB, "Shop"), shop("api", API | LOGS, "Shop")
    i = found(web, LOG)
    assert i["life"] == "elsewhere" and not i["open"] and i["linked"]["say"].startswith("Handled in api")
    assert found(api, LOG) is None
    # nobody has a record of consent: asked once for the product, at the API
    assert found(api, CONSENT)["open"] and not found(web, CONSENT)["open"]
    assert found(web, CONSENT)["linked"]["say"] == "Asked once for the whole product, at api"


BOX = {"src/ConsentChoices.jsx": """
export default function ConsentChoices() {
  const give = (purpose) => fetch("/api/consents", { method: "POST", body: JSON.stringify({ purpose }) });
  return <input type="checkbox" onChange={() => give("course_updates")} />;
}
"""}  # fmt: skip
RECORD = {"consents.py": """
from sqlalchemy import Column, DateTime, Integer, String
class ConsentRecord(Base):
    __tablename__ = "consent_records"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer)
    purpose = Column(String)
    notice_version = Column(String)
    given_at = Column(DateTime)
    withdrawn_at = Column(DateTime)
@app.post("/api/consents")
def give(body: Choice, session=Depends(get_session), current_user=Depends(get_current_user)):
    session.add(ConsentRecord(user_id=current_user.id, purpose=body.purpose, notice_version="2026-11", given_at=now()))
    session.commit()
"""}  # fmt: skip


def of(sid, rid):
    return next((i for i in issues.every() if i["source_id"] == sid and i["lead"] == rid), None)


def test_a_page_with_the_word_consent_is_asked_like_one_without(shop):
    """A web app that asks for consent has the word in a file, and its API has the record. The file is a hint and no problem
    at one place, so the other repository counts here too."""
    web, api = shop("web", WEB | BOX, "Shop"), shop("api", API | RECORD, "Shop")
    i = of(web, CONSENT)
    assert i["place"] != CONSENT  # the scan names the file
    assert i["life"] == "elsewhere" and i["linked"]["say"].startswith("Handled in api")
    linked.say("default", web, api, "no", "Asha")
    assert of(web, CONSENT)["open"] and of(web, CONSENT)["title"] == "No record of consent was found"


def test_a_hint_in_a_file_is_not_moved_to_another_system(shop):
    """Nobody has a complete record. The file with the hint stays open at its own repository."""
    web = shop("web", WEB | BOX, "Shop")
    shop("api", API, "Shop")
    assert of(web, CONSENT)["open"]


def test_without_a_product_each_repository_stands_alone(shop):
    web, _api = shop("web", WEB), shop("api", API | LOGS)
    assert found(web, LOG)["open"] and "linked" not in found(web, LOG)


def test_two_apis_with_different_data(shop):
    """The second API has tables of its own. What the first one does is a question for it, and never an answer."""
    shop("api", API | LOGS, "Shop")
    orders = shop("orders", ORDERS, "Shop")
    i = found(orders, LOG)
    assert i["open"] and i["result"] == "review" and i["linked"]["how"] == "ask"
    assert i["title"] == "api has a setting for how long logs are kept. Does it cover this code too?"


def test_an_address_that_two_of_them_answer_shows_nothing(shop):
    web = shop("web", WEB, "Shop")
    shop("api", API | LOGS, "Shop"), shop("copy", API, "Shop")
    assert found(web, LOG)["linked"]["how"] == "ask" and found(web, LOG)["open"]


def test_a_repository_that_nobody_scanned(shop):
    web, api = shop("web", WEB, "Shop"), shop("api", None, "Shop")
    i = found(web, LOG)
    assert i["open"] and i["title"] == "Not checked: api may have a setting for how long logs are kept"
    shop.scan(api, "api", API, state="partial")  # read in part: still nobody knows
    assert found(web, LOG)["title"].startswith("Not checked: api")
    shop.scan(api, "api", API | LOGS)
    assert found(web, LOG)["life"] == "elsewhere"


def test_when_the_other_one_loses_it_the_question_comes_back(shop):
    web, api = shop("web", WEB, "Shop"), shop("api", API | LOGS, "Shop")
    assert not found(web, LOG)["open"]
    shop.scan(api, "api", API)
    assert found(api, LOG)["open"] and found(web, LOG)["linked"]["how"] == "once"


def test_a_person_decides(shop):
    shop("api", API | LOGS, "Shop")
    orders = shop("orders", ORDERS, "Shop")
    api = next(s["id"] for s in storage.list_sources() if s["name"] == "api")
    linked.say("default", orders, api, "yes", "Asha")
    assert found(orders, LOG)["life"] == "elsewhere"
    linked.say("default", orders, api, "no", "Asha")
    assert found(orders, LOG)["open"] and "linked" not in found(orders, LOG)
    linked.say("default", orders, api, "", "Asha")
    assert found(orders, LOG)["linked"]["how"] == "ask"


def test_two_that_answer_for_each_other_never_hide_an_issue(shop):
    a, b = shop("a", API, "Shop"), shop("b", API, "Shop")
    linked.say("default", a, b, "yes", "Asha"), linked.say("default", b, a, "yes", "Asha")
    assert found(a, LOG)["open"] and found(b, LOG)["open"]


def test_a_chain_never_hides_an_issue(shop):
    """A says B answers, B says C answers, C says A answers, and none of them has it: somebody is still asked."""
    a, b, c = shop("a", API, "Shop"), shop("b", API, "Shop"), shop("c", API, "Shop")
    for x, y in ((a, b), (b, c), (c, a)):
        linked.say("default", x, y, "yes", "Asha")
    assert any(found(x, LOG)["open"] for x in (a, b, c))


def test_a_problem_at_one_place_stays_with_its_repository(shop):
    bad = {"src/log.js": 'export function save(user) { console.log("saved", user.email); }'}
    web = shop("web", WEB | bad, "Shop")
    shop("api", API | LOGS, "Shop")
    assert any(i["open"] and "CODE-SEC-002" in i["rules"] for i in issues.every() if i["source_id"] == web)


# ---------------------------------------------------------------- the pages
def test_the_pages(shop, client):
    web, api = shop("web", WEB), shop("api", API | LOGS)
    page = client.get(f"/systems/{web}").text
    assert "This app calls" in page and "/api/signup" in page and "Which repository answers it?" in page
    client.post(f"/systems/{web}/link", data={"other": api, "state": "yes"})
    assert storage.get_source(web)["product_id"] == storage.get_source(api)["product_id"] != ""
    page = client.get(f"/systems/{web}").text
    assert "You said: it looks after this code too" in page and "Which repository answers it?" not in page
    i = found(web, LOG)
    text = client.get(f"/issues/{i['id']}").text
    assert "Handled in api" in text and "See the product" in text
    assert (
        "<h1>api has a setting for how long logs are kept</h1>" in text
    )  # never "no setting was found" beside "handled"
    assert "part of web" in client.get("/systems").text
    client.post(f"/systems/{web}/product", data={"product_id": "", "name": "Learner portal"})
    assert "Learner portal" in client.get(f"/systems/{web}").text


def test_the_question_on_the_page_of_an_issue(shop, client):
    api, orders = shop("api", API | LOGS, "Shop"), shop("orders", ORDERS, "Shop")
    i = found(orders, LOG)
    assert "Yes, api answers for orders" in client.get(f"/issues/{i['id']}").text
    r = client.post(
        f"/systems/{orders}/link", data={"other": api, "state": "yes", "issue": i["id"]}, follow_redirects=False
    )
    assert r.status_code == 303 and r.headers["location"] == f"/issues/{i['id']}"
    assert found(orders, LOG)["life"] == "elsewhere"


@pytest.mark.parametrize("data, code", [({"other": "nope", "state": "yes"}, 404), ({"state": "maybe"}, 400)])
def test_a_wrong_answer_is_refused(shop, client, data, code):
    web, api = shop("web", None, "Shop"), shop("api", None, "Shop")
    assert client.post(f"/systems/{web}/link", data={"other": api, **data}).status_code == code
    assert linked.said("default") == {}
