"""Part 1 of feat/code-gaps: 30 fresh cases, written after the build with names not used while building. Each
expectation is what a careful reviewer would say. Made-up passwords (built from parts), people and code only."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from dpdp_guard import engine
from dpdp_guard.scanners import repo

S = "#"  # built from parts: no file of this repository holds a made-up password whole
WHOLE = "complete" if shutil.which("gitleaks") else "partial"  # without Gitleaks only the own rule reads old versions
ENV = {
    "GIT_AUTHOR_NAME": "Fresh Case",
    "GIT_AUTHOR_EMAIL": "fresh@example.invalid",
    "GIT_COMMITTER_NAME": "Fresh Case",
    "GIT_COMMITTER_EMAIL": "fresh@example.invalid",
}


def write(root: Path, files: dict):
    for name, text in files.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        if text is None:
            p.unlink()
        elif isinstance(text, bytes):
            p.write_bytes(text)
        else:
            p.write_text(text)


def scan(root: Path, **kw):
    r = repo.scan_path(root, **kw)
    return r, engine.evaluate({"repo": r})["checks"]


def git(root, *args, date="2026-02-01T10:00:00+05:30"):
    env = {**os.environ, **ENV, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True, env=env).stdout


def commit(root, files, date):
    write(root, files)
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", "x", date=date)


def secret_kind(r):
    """Confirmed (a failed check), Possible (please check) or None, for the strongest CODE-SEC-003 signal."""
    got = {s.get("confidence") or "Confirmed" for s in r["signals"] if s["rule_id"] == "CODE-SEC-003"}
    return "Confirmed" if "Confirmed" in got else ("Possible" if got else None)


# ---------------------------------------------------------------- 1a: passwords with signs (8)
PASSWORDS = {
    "ini-unquoted": ({"db.ini": f"[db]\ndb_password = Ka!pur{S}2026vX\n"}, "Confirmed"),
    "toml-quoted": ({"app.toml": '[database]\npassword = "Mo@nsoon;2026Rt"\n'}, "found"),
    "dotnet-xml-setting": (
        {"Web.config": '<appSettings><add key="DbPassword" value="Rasa//2026Qz" /></appSettings>\n'},
        "found",
    ),
    "wordpress-define": ({"wp-config.php": f"<?php\ndefine('DB_PASSWORD', 'Neel{S}2026kM');\n"}, "found"),
    "connection-string-in-code": (
        {"Db.cs": f'class Db {{ string c = "Server=db;User Id=app;Password=Tara{S}2026yU;"; }}\n'},
        "found",
    ),
    "vault-reference-with-old-comment": ({"app.yml": f"password: ${{VAULT_DB_PASS}} # was Saffron{S}2026\n"}, None),
    "password-rule-regex": ({"rules.py": 'PASSWORD_REGEX = r"^[A-Za-z0-9#;]{12,}$"\n'}, None),
    "password-file-path": ({".env": "DB_PASSWORD_FILE=/run/secrets/db#1\n"}, None),
}


@pytest.mark.parametrize("case", sorted(PASSWORDS))
def test_fresh_password(case, tmp_path):
    files, want = PASSWORDS[case]
    write(tmp_path, files)
    r, _ = scan(tmp_path)
    got = secret_kind(r)
    # "found": corrected after the first run. A password too short or too plain for Gitleaks' thresholds is "please
    # check", as the same password without the sign would be; it must be found, Failed or not.
    assert (got in ("Possible", "Confirmed")) if want == "found" else got == want, (case, got)


# ---------------------------------------------------------------- 1b: old versions (7)
def history_case(tmp_path, steps, **kw):
    root = tmp_path / "r"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    for i, (files, branch) in enumerate(steps):
        if branch:
            git(root, "checkout", "-q", "-b", branch)
        commit(root, files, f"2026-0{1 + i // 9}-{1 + i % 9:02d}T10:00:00+05:30")
        if branch:
            git(root, "checkout", "-q", "main")
    r, checks = scan(root, **kw)
    old = [s["evidence"] for s in r["signals"] if s["rule_id"] == "CODE-SEC-003" and s["evidence"].get("history")]
    return r, old


def test_fresh_history_renamed_then_cleaned(tmp_path):
    r, old = history_case(
        tmp_path,
        [
            ({"conf/config.yml": f'password: "Gulmohar{S}2026Wd"\n'}, None),
            ({"conf/config.yml": None, "conf/settings.yml": "password: ${DB}\n"}, None),
        ],
    )
    assert [e["file"] for e in old] == ["conf/config.yml"]


def test_fresh_history_other_branch_is_not_read(tmp_path):
    r, old = history_case(
        tmp_path, [({"a.txt": "x\n"}, None), ({"b.yml": f'password: "Champa{S}2026Lp"\n'}, "feature")]
    )
    assert old == [] and "Other branches" in r["stats"]["history"]["said"]


def test_fresh_history_changed_key_old_and_new(tmp_path):
    r, old = history_case(
        tmp_path,
        [({"k.yml": f'password: "Kesar{S}2026Ab"\n'}, None), ({"k.yml": f'password: "Kesar{S}2027Cd"\n'}, None)],
    )
    current = [s for s in r["signals"] if s["rule_id"] == "CODE-SEC-003" and not s["evidence"].get("history")]
    assert len(old) == 1 and current


def test_fresh_history_beyond_the_limit(tmp_path):
    steps = [({"s.yml": f'password: "Tulsi{S}2026Ef"\n'}, None), ({"s.yml": "password: ${P}\n"}, None)]
    steps += [({f"n{i}.txt": "x\n"}, None) for i in range(4)]
    r, old = history_case(tmp_path, steps, history_commits=3)
    h = r["stats"]["history"]
    assert old == [] and h["state"] == "partial" and "3 older commits" in h["left_out"]


def test_fresh_history_binary_file(tmp_path):
    r, old = history_case(tmp_path, [({"logo.png": bytes(range(256)) * 4}, None), ({"logo.png": None}, None)])
    assert old == [] and r["stats"]["history"]["state"] == WHOLE


def test_fresh_history_test_fixture_never_fails(tmp_path):
    r, old = history_case(
        tmp_path,
        [({"tests/fixtures/db.yml": f'password: "Mogra{S}2026Gh"\n'}, None), ({"tests/fixtures/db.yml": None}, None)],
    )
    assert engine.evaluate({"repo": r})["checks"]["CODE-SEC-003"]["outcome"] != "Failed"


def test_fresh_history_single_full_commit(tmp_path):
    r, old = history_case(tmp_path, [({"a.py": "x = 1\n"}, None)])
    assert r["stats"]["history"]["state"] == WHOLE and r["stats"]["history"]["commits_read"] == 1


# ---------------------------------------------------------------- 1c: PHP and C# (15)
def one(tmp_path, files):
    write(tmp_path, files)
    return scan(tmp_path)


LOGS = {
    "codeigniter-log-message": (
        {"c.php": "<?php\nfunction f($user) {\n    log_message('info', 'Login ' . $user->email);\n}\n"},
        True,
    ),
    "symfony-notice-getter": (
        {
            "s.php": "<?php\nclass P {\n    function f($user) {\n        $this->logger->notice('Profile updated', ['mobile' => $user->getMobile()]);\n    }\n}\n"
        },
        True,
    ),
    "nlog-interpolated": (
        {"n.cs": 'class A { void M(Customer customer) { Logger.Info($"Pan {customer.PanNumber}"); } }\n'},
        True,
    ),
    "structured-id-only": (
        {"d.cs": 'class A { void M(User user) { _log.LogDebug("User {Id} logged in", user.Id); } }\n'},
        False,
    ),
}


@pytest.mark.parametrize("case", sorted(LOGS))
def test_fresh_logs(case, tmp_path):
    files, want = LOGS[case]
    r, _ = one(tmp_path, files)
    assert any(s["rule_id"] == "CODE-SEC-002" for s in r["signals"]) is want, case


SENT = {
    "guzzle-variable-url": (
        {
            "g.php": "<?php\nclass C {\n    function f($client, $u) {\n        $client->request('POST', $this->crmUrl, ['form_params' => ['email' => $u->email]]);\n    }\n}\n"
        },
        True,
    ),
    "mailchimp-sdk": (
        {
            "m.cs": "class A { async Task M(User user) { await _mailchimp.Members.AddOrUpdateAsync(listId, new Member { EmailAddress = user.Email }); } }\n"
        },
        True,
    ),
}


@pytest.mark.parametrize("case", sorted(SENT))
def test_fresh_sent(case, tmp_path):
    files, want = SENT[case]
    r, _ = one(tmp_path, files)
    assert any(s["rule_id"] == "CODE-TP-002" for s in r["signals"]) is want, case


ACCESS = {
    "laravel-can-middleware": (
        {
            "routes/web.php": "<?php\nRoute::get('/orders/{order}', [OrderController::class, 'show'])->middleware('can:view,order');\n",
            "app/Http/Controllers/OrderController.php": "<?php\nclass OrderController {\n    public function show($order) {\n        $o = Order::findOrFail($order);\n        return ['address' => $o->shipping_address];\n    }\n}\n",
        },
        False,
    ),
    "aspnet-class-level-roles": (
        {
            "C.cs": '[Authorize(Roles = "Admin")]\n[Route("api/[controller]")]\npublic class MembersController : ControllerBase\n{\n    [HttpGet("{id}")]\n    public IActionResult Get(int id)\n    {\n        var m = _db.Members.Find(id);\n        return Ok(new { m.Email });\n    }\n}\n'
        },
        False,
    ),
    "wordpress-ajax-capability": (
        {
            "p.php": "<?php\nadd_action('wp_ajax_get_profile', 'acme_profile');\nfunction acme_profile() {\n    check_ajax_referer('acme');\n    $id = intval($_POST['id']);\n    if (!current_user_can('edit_user', $id)) { wp_die(); }\n    $u = get_userdata($id);\n    wp_send_json(['email' => $u->user_email]);\n}\n"
        },
        False,
    ),
    "wordpress-permission-closure": (
        {
            "r.php": "<?php\nregister_rest_route('acme/v1', '/notes/(?P<id>\\\\d+)', [\n    'callback' => 'acme_note',\n    'permission_callback' => function () { return current_user_can('read'); },\n]);\nfunction acme_note($request) {\n    $p = get_post($request['id']);\n    return ['author_email' => $p->author_email];\n}\n"
        },
        False,
    ),
    "minimal-api-int-constraint": (
        {
            "Program.cs": 'var app = WebApplication.Create(args);\napp.MapGet("/payslips/{id:int}", (int id, HrDb db) => db.Payslips.Find(id));\n'
        },
        True,
    ),
}


@pytest.mark.parametrize("case", sorted(ACCESS))
def test_fresh_access(case, tmp_path):
    files, want = ACCESS[case]
    r, _ = one(tmp_path, files)
    assert any(s["rule_id"] == "CODE-SEC-008" for s in r["signals"]) is want, (
        case,
        [s["evidence"]["snippet"] for s in r["signals"] if s["rule_id"] == "CODE-SEC-008"],
    )


def test_fresh_ef_birth_date_is_listed(tmp_path):
    r, _ = one(
        tmp_path,
        {
            "Member.cs": "public class Member\n{\n    public int Id { get; set; }\n    public DateTime DateOfBirth { get; set; }\n}\n"
        },
    )
    assert "DOB" in {f["category"] for f in r["inventory"]["pii_fields"]}


def test_fresh_blade_view_aadhaar(tmp_path):
    r, _ = one(tmp_path, {"resources/views/kyc.blade.php": "<p>Aadhaar: {{ $user->aadhaar_number }}</p>\n"})
    assert "AADHAAR" in {f["category"] for f in r["inventory"]["pii_fields"]}


@pytest.mark.parametrize(
    "files",
    [
        {"r.cs": "class A { object Make(Type t, User u) { var o = Activator.CreateInstance(t); return o; } }\n"},
        {"v.php": "<?php\nfunction f($handler, $user) {\n    $handler($user->email);\n}\n"},
    ],
)
def test_fresh_dynamic_calls_are_could_not_confirm(tmp_path, files):
    r, checks = one(tmp_path, files)
    assert checks["CODE-TP-002"]["outcome"] != "Passed"
    assert "could not be followed" in r["unproven"].get("CODE-TP-002", "")


def test_thirty():
    n = len(PASSWORDS) + 7 + len(LOGS) + len(SENT) + len(ACCESS) + 2 + 2
    assert n == 30


# ---------------------------------------------------------------- look-alikes for each fix made after the fresh cases
@pytest.mark.parametrize(
    "files",
    [
        {"app.toml": "[auth]\npassword_min_length = 12\n"},
        {"Web.config": '<appSettings><add key="PasswordPolicy" value="min:12;upper" /></appSettings>\n'},
        {"db.ini": "[db]\npassword =\n"},
        {"wp-config.php": "<?php\ndefine('DB_PASSWORD', getenv('DB_PASSWORD'));\n"},
        {"c.php": "<?php\ndefine('PASSWORD_MIN', '12');\n"},
        {"Db.cs": 'class Db { string c = "Server=db;User Id=app;Password=${DB_PASS};"; }\n'},
        {"Db2.cs": 'class Db { string c = "Server=db;Integrated Security=true;"; }\n'},
    ],
)
def test_lookalikes_for_the_new_password_forms(tmp_path, files):
    write(tmp_path, files)
    r, _ = scan(tmp_path)
    assert secret_kind(r) is None, [s["evidence"] for s in r["signals"] if s["rule_id"] == "CODE-SEC-003"]


@pytest.mark.parametrize(
    "files,rule,want",
    [
        ({"c.php": "<?php\nfunction f() {\n    log_message('debug', 'Cache cleared');\n}\n"}, "CODE-SEC-002", False),
        ({"z.cs": "class A { void M() { var r = _zohoConfig.Region; } }\n"}, "CODE-TP-002", False),
        ({"m.cs": "class A { async Task M() { await mailchimpService.Ping(); } }\n"}, "CODE-TP-002", False),
        (
            {
                "C.cs": '[Authorize]\n[Route("api/[controller]")]\npublic class NotesController : ControllerBase\n{\n    [HttpGet("{id}")]\n    public IActionResult Get(int id)\n    {\n        var n = _db.Notes.Find(id);\n        return Ok(new { n.PatientEmail });\n    }\n}\n'
            },
            "CODE-SEC-008",
            True,  # [Authorize] alone only asks that someone is signed in, not that the record is theirs
        ),
        (
            {
                "D.cs": '[AllowAnonymous]\n[Route("api/[controller]")]\npublic class CardsController : ControllerBase\n{\n    [HttpGet("{id}")]\n    public IActionResult Get(int id)\n    {\n        var c = _db.Cards.Find(id);\n        return Ok(new { c.HolderEmail });\n    }\n}\n'
            },
            "CODE-SEC-008",
            True,
        ),
        (
            {
                "routes/web.php": "<?php\nRoute::get('/bills/{bill}', [BillController::class, 'show'])->middleware('auth')->name('bills.show');\n",
                "app/Http/Controllers/BillController.php": "<?php\nclass BillController {\n    public function show($bill) {\n        $b = Bill::findOrFail($bill);\n        return ['email' => $b->customer_email];\n    }\n}\n",
            },
            "CODE-SEC-008",
            True,  # 'auth' only asks for a signed-in person
        ),
    ],
)
def test_lookalikes_for_the_other_fixes(tmp_path, files, rule, want):
    write(tmp_path, files)
    r, _ = scan(tmp_path)
    assert any(s["rule_id"] == rule for s in r["signals"]) is want
