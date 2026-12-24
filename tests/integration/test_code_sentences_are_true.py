"""What a code scan says about a project is true: a person's own account is found under the usual addresses of every
framework, a word with two meanings is judged by the file it stands in, and a line number exists. Made-up projects."""

import pytest

from dpdp_guard import engine
from dpdp_guard.scanners import repo, syntax

EMAIL = {"src/m.py": "email = None\n"}
WHO = "const express=require('express');const router=express.Router();\n"
GET_ME = "async (req, res) => { res.json(await User.findById(req.user.id)); }"
DELETE_ME = "async (req, res) => { await User.deleteOne({ _id: req.user.id }); res.sendStatus(204); }"
SPRING = 'public String gone(@AuthenticationPrincipal User me) { userRepository.delete(me); return "ok"; }\n}\n'


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(repo, "run_gitleaks", lambda root, **_: [])
    monkeypatch.setenv("DPDP_REPO_WORKERS", "1")


def scan(tmp_path, files):
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    raw = repo.scan_path(tmp_path)
    return engine.evaluate({"repo": raw}, {"repo": "x"}), raw


def says(tmp_path, rule, files):
    r, _ = scan(tmp_path, files)
    return " ".join(str(e) for e in r["checks"][rule]["evidence"])


@pytest.mark.parametrize(
    "files,route",
    [
        ({"a.js": f"{WHO}router.delete('/me', {DELETE_ME});\n"}, "DELETE /me"),
        ({"a.js": f"{WHO}router.delete('/api/v1/users/me', {DELETE_ME});\n"}, "DELETE /api/v1/users/me"),
        ({"a.js": f"{WHO}router.route('/me').get({GET_ME}).delete({DELETE_ME});\n"}, "DELETE /me"),
        ({"A.java": '@RestController\n@RequestMapping("/me")\npublic class A {\n  @DeleteMapping\n  ' + SPRING}, "DELETE /me"),
        (
            {"A.java": '@RestController\n@RequestMapping("/member")\npublic class A {\n  @RequestMapping(value = "/deleteAccount", method = RequestMethod.POST)\n  ' + SPRING},
            "POST /member/deleteAccount",
        ),
        ({"u.py": "from django.urls import path\nurlpatterns=[path('accounts/close/', close_account)]\n",
          "v.py": "def close_account(request):\n    request.user.delete()\n"}, "ANY /accounts/close/"),
        ({"routes/web.php": "<?php\nRoute::delete('/account', function () { auth()->user()->delete(); });\n"}, "DELETE /account"),
        ({"app/api/me/route.ts": "export async function DELETE(req: Request) { const user = await getCurrentUser(); await prisma.user.delete({ where: { id: user.id } }); }\n"},
         "DELETE /api/me"),
        ({"pages/api/me.ts": "export default async function handler(req, res) { const user = await getCurrentUser(req); await prisma.user.delete({ where: { id: user.id } }); }\n"},
         "ANY /api/me"),
        ({"a.py": "router = APIRouter(prefix='/me')\n@router.delete('')\ndef gone(user=Depends(get_current_user)):\n    db.query(User).filter(User.id == user.id).delete()\n    db.commit()\n"},
         "DELETE /me"),
        ({"A.cs": '[ApiController]\n[Route("api/users")]\npublic class A : ControllerBase {\n  [HttpDelete("me")]\n  public async Task<IActionResult> Remove() { var u = await _users.GetUserAsync(User); _db.Users.Remove(u); await _db.SaveChangesAsync(); return NoContent(); }\n}\n'},
         "DELETE /api/users/me"),
    ],
    ids=["express", "prefix", "router.route", "spring", "RequestMethod", "django", "laravel", "next app", "next pages", "fastapi", "asp.net"],
)  # fmt: skip
def test_a_person_can_erase_the_own_account(tmp_path, files, route):
    said = says(tmp_path, "CODE-DPR-002", {**EMAIL, **files})
    assert f"The route {route} (" in said and "looks like it changes or erases" in said


def test_a_bank_account_is_not_the_own_account(tmp_path):
    js = (
        WHO + "router.delete('/account', async (req, res) => { await BankAccount.deleteOne({ _id: req.body.id }); });\n"
    )
    assert (
        "BankAccount" not in (said := says(tmp_path, "CODE-DPR-002", {**EMAIL, "a.js": js})) and "/account" not in said
    )


def test_nothing_recognised_is_said_as_such(tmp_path):
    js = WHO + "router.get('/prices', async (req, res) => { res.json([]); });\n"
    assert "No address for this was recognised" in says(tmp_path, "CODE-DPR-001", {**EMAIL, "a.js": js})


def test_the_line_belongs_to_the_file(tmp_path):
    views = (
        "# a long file\n" * 60
        + "def order_detail(request, order_id):\n    email = 1\n    return Order.objects.get(pk=order_id)\n"
    )
    urls = "from django.urls import path\nfrom . import views\nurlpatterns = [\n    path('orders/<int:order_id>/', views.order_detail),\n]\n"
    r, _ = scan(tmp_path, {"shop/urls.py": urls, "shop/views.py": views})
    got = next(f["evidence"] for f in r["findings"] if f["rule_id"] == "CODE-SEC-008")
    assert (got["file"], got["line"]) == ("shop/views.py", 61)


def test_two_views_with_one_name_are_not_mixed_up(tmp_path):
    view = "def detail(request, order_id):\n    email = 1\n    return Order.objects.get(pk=order_id)\n"
    urls = "from django.urls import path\nurlpatterns = [path('orders/<int:order_id>/', views.detail)]\n"
    r, _ = scan(tmp_path, {"site/urls.py": urls, "a/views.py": view, "b/views.py": view})
    assert not [f for f in r["findings"] if f["rule_id"] == "CODE-SEC-008"]
    assert "Could not confirm" in " ".join(r["checks"]["CODE-SEC-008"]["evidence"])


def test_a_count_is_never_below_zero(tmp_path):
    js = WHO + "router.get('/:userId', users.show);\nrouter.get('/orders/:orderId', orders.show);\n"
    said = says(tmp_path, "CODE-SEC-008", {**EMAIL, "a.js": js})
    assert said.startswith("0 routes") and "Could not confirm 2 places" in said


CHILD, PASSPORT, PAN = "Child / guardian data", "Passport number", "PAN (tax ID)"


@pytest.mark.parametrize(
    "file,text,kind,listed",
    [
        ("a.py", "import jwt\ndef key_for(token, keys):\n    kid = jwt.get_unverified_header(token)['kid']\n    return keys[kid]\n", "CHILD", False),
        ("a.py", "left_pupil_size = 3\nright_pupil_light_reaction = 'brisk'\n", "CHILD", False),
        ("a.py", "kid = 1\nschool = 2\nguardian_name = 3\n", "CHILD", True),
        ("a.py", "pupil = 1\npupil_name = 3\n", "CHILD", True),
        ("a.js", "const passport = require('passport');\npassport.use(new Local());\n", "PASSPORT", False),
        ("a.js", "const passport = require('passport');\nconst passport_no = body.passport_no;\n", "PASSPORT", True),
        ("a.js", "const pan = map.pan; const zoom = map.zoom;\n", "PAN", False),
        ("a.js", "const pan = body.pan; const aadhaar = body.aadhaar;\n", "PAN", True),
    ],
)  # fmt: skip
def test_a_word_with_two_meanings(tmp_path, file, text, kind, listed):
    _, raw = scan(tmp_path, {file: text})
    assert (kind in [p["category"] for p in raw["inventory"]["pii_fields"]]) is listed


def test_the_names_behind_a_question_about_children(tmp_path):
    said = says(tmp_path, "CODE-CHD-001", {"a.py": "guardian_name = pupil_name = None\n"})
    assert "guardian_name" in said


@pytest.mark.parametrize(
    "name,told", [("sendEmailToOwner", False), ("hasPhone", False), ("email", True), ("customerPhone", True)]
)
def test_a_setting_is_not_an_address(name, told):
    in_log = repo._names_in_code()[2]
    assert bool(in_log(name)) is told


@pytest.mark.parametrize(
    "line,target",
    [
        ("handlers.remove(h)", None),
        ("cache.delete(key)", None),
        ("await user.remove();", "user"),
        ("Customer.objects.filter(a=1).delete()", "Customer"),
        ("session.delete(row)", ""),
        ("DELETE FROM patients WHERE id = 1", "patients"),
    ],
)
def test_what_a_line_deletes(line, target):
    assert syntax._delete_target(line) == target


def test_a_commented_setting_switches_nothing_off(tmp_path):
    env = "# Default: False\n# AUDIT_LOG_ENABLED=False\nAUDIT_LOG_ENABLED=True\n"
    for name in (".env", ".env.example"):
        assert "switched off" not in says(tmp_path, "CODE-SEC-006", {name: env, "a.py": "email = None\n"})


def test_a_web_view_is_no_table_of_consents(tmp_path):
    view = "class ConsentViewSet(ModelViewSet):\n    queryset = Consent.objects.all()\n    serializer_class = X\n    email = 1\n"
    assert "ConsentViewSet" not in says(tmp_path, "CODE-CON-001", {"app/views.py": view})


@pytest.mark.parametrize(
    "text,found",
    [
        ("jacocoTestCoverageVerification", False),
        ("is_minor_version", False),
        ("userAgeVerification", True),
        ("verify_age", True),
        ("AGE_GATE", True),
    ],
)
def test_words_about_age(text, found):
    assert bool(repo._file_rules()[0]["age_gate"].search(text)) is found
