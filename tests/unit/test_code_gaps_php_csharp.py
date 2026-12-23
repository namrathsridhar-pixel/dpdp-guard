"""Part 1c of feat/code-gaps: PHP and C# are read by syntax tree, like JavaScript, Java and Go: models and forms,
personal data in logs, data sent to other companies, routes, consent, and access checks. Laravel, Symfony, WordPress,
ASP.NET Core and Entity Framework first. What cannot be followed is "could not confirm", never passed. Made-up code."""

import pytest

from dpdp_guard import engine
from dpdp_guard.scanners import repo, syntax


def run(tmp_path, files: dict):
    for name, text in files.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    r = repo.scan_path(tmp_path)
    return r, {k: v["outcome"] for k, v in engine.evaluate({"repo": r})["checks"].items()}


def hits(r, rid):
    return [s["evidence"] for s in r["signals"] if s["rule_id"] == rid]


def test_both_languages_have_a_parser():
    assert syntax.supported(".php") and syntax.supported(".cs")


# ---------------------------------------------------------------- personal data in logs
@pytest.mark.parametrize(
    "name,text",
    [
        ("a.php", "<?php\nfunction f($user) {\n    Log::info('signup', ['email' => $user->email]);\n}\n"),
        (
            "b.php",
            '<?php\nclass S {\n    function f($user) {\n        $this->logger->info("new {$user->phone}");\n    }\n}\n',
        ),
        ("c.php", "<?php\nfunction f($user) {\n    error_log($user->email);\n}\n"),
        ("d.php", "<?php\nfunction f($user) {\n    \\Log::warning('kyc', ['pan' => $user->pan_number]);\n}\n"),
        ("e.cs", 'class A { void M(User user) { _logger.LogInformation("Signup {Email}", user.Email); } }\n'),
        ("f.cs", 'class A { void M(Customer c) { Log.Information("{Phone}", c.Phone); } }\n'),
        ("g.cs", "class A { void M(User u) { Console.WriteLine(u.Email); } }\n"),
        ("h.cs", 'class A { void M(User u) { logger.LogWarning($"Pan {u.PanNumber}"); } }\n'),
    ],
)
def test_personal_data_in_a_log(tmp_path, name, text):
    r, out = run(tmp_path, {name: text})
    assert hits(r, "CODE-SEC-002"), r["signals"]
    assert out["CODE-SEC-002"] == "Needs Review"


@pytest.mark.parametrize(
    "name,text",
    [
        ("a.php", "<?php\nfunction f() {\n    Log::info('cache cleared');\n}\n"),
        ("b.php", "<?php\nfunction f($request) {\n    Log::info('login', ['ip' => $request->ip()]);\n}\n"),
        ("c.cs", 'class A { void M() { _logger.LogInformation("Started at {T}", DateTime.UtcNow); } }\n'),
        ("d.cs", 'class A { void M(Order o) { _logger.LogInformation("Order {Id} paid", o.OrderId); } }\n'),
    ],
)
def test_logs_without_personal_data_stay_quiet(tmp_path, name, text):
    r, _ = run(tmp_path, {name: text})
    assert not hits(r, "CODE-SEC-002"), hits(r, "CODE-SEC-002")


def test_php_and_csharp_are_no_longer_unread(tmp_path):
    r, _ = run(tmp_path, {"l.php": "<?php\nLog::info($user->email);\n", "l.cs": "class A { }\n"})
    for rule in ("CODE-SEC-002", "CODE-TP-002", "CODE-SEC-004"):
        said = r["unproven"].get(rule, "")
        assert "PHP" not in said and "C#" not in said, (rule, said)


# ---------------------------------------------------------------- data sent to other companies
@pytest.mark.parametrize(
    "name,text",
    [
        (
            "a.php",
            "<?php\nfunction f($user) {\n    Http::post('https://api.vendor.example/track', ['email' => $user->email]);\n}\n",
        ),
        (
            "b.php",
            "<?php\nfunction f($client, $u) {\n    $client->post('https://api.vendor.example/c', ['json' => ['phone' => $u->phone]]);\n}\n",
        ),
        (
            "c.php",
            "<?php\nfunction f($user) {\n    wp_remote_post('https://api.vendor.example', ['body' => ['email' => $user->user_email]]);\n}\n",
        ),
        (
            "d.cs",
            'class A { async Task M(User user) { await _http.PostAsJsonAsync("https://api.vendor.example/c", new { user.Email }); } }\n',
        ),
        (
            "e.cs",
            'class A { async Task M(Customer c) { await httpClient.PostAsync("https://api.vendor.example", JsonContent.Create(new { Phone = c.Phone })); } }\n',
        ),
    ],
)
def test_personal_data_sent_to_another_company(tmp_path, name, text):
    r, out = run(tmp_path, {name: text})
    assert hits(r, "CODE-TP-002"), r["signals"]


@pytest.mark.parametrize(
    "name,text",
    [
        ("a.php", "<?php\nfunction f($user) {\n    Http::post('/internal/sync', ['email' => $user->email]);\n}\n"),
        ("b.cs", 'class A { async Task M() { await _http.GetAsync("https://api.vendor.example/rates"); } }\n'),
    ],
)
def test_own_calls_and_calls_without_personal_data_stay_quiet(tmp_path, name, text):
    r, _ = run(tmp_path, {name: text})
    assert not hits(r, "CODE-TP-002"), hits(r, "CODE-TP-002")


# ---------------------------------------------------------------- routes and access checks (CODE-SEC-008)
LARAVEL_ROUTES = """<?php
use Illuminate\\Support\\Facades\\Route;
use App\\Http\\Controllers\\InvoiceController;

Route::get('/orders/{id}', function ($id) {
    $order = Order::findOrFail($id);
    return ['address' => $order->shipping_address, 'phone' => $order->phone];
});

Route::get('/my/orders/{id}', function ($id) {
    return Order::where('user_id', auth()->id())->findOrFail($id);
});

Route::get('/invoices/{invoice}', [InvoiceController::class, 'show']);
"""

LARAVEL_CONTROLLER = """<?php
namespace App\\Http\\Controllers;

class InvoiceController extends Controller
{
    public function show($invoice)
    {
        $inv = Invoice::findOrFail($invoice);
        return view('invoice', ['email' => $inv->customer_email]);
    }
}
"""

SYMFONY = """<?php
namespace App\\Controller;

use Symfony\\Component\\Routing\\Attribute\\Route;

#[Route('/patients')]
class PatientController extends AbstractController
{
    #[Route('/{id}', methods: ['GET'])]
    public function show(int $id): Response
    {
        $patient = $this->repo->find($id);
        return $this->json(['name' => $patient->getFullName(), 'mobile' => $patient->getMobile()]);
    }

    #[Route('/{id}/notes', methods: ['GET'])]
    public function notes(int $id): Response
    {
        $patient = $this->repo->find($id);
        $this->denyAccessUnlessGranted('view', $patient);
        return $this->json(['diagnosis' => $patient->getDiagnosis()]);
    }
}
"""

WORDPRESS = """<?php
add_action('rest_api_init', function () {
    register_rest_route('acme/v1', '/members/(?P<id>\\\\d+)', [
        'methods' => 'GET',
        'callback' => 'acme_get_member',
        'permission_callback' => '__return_true',
    ]);
});

function acme_get_member($request) {
    $member = get_userdata($request['id']);
    return ['email' => $member->user_email, 'phone' => get_user_meta($member->ID, 'phone', true)];
}
"""

ASPNET = """using Microsoft.AspNetCore.Mvc;

[ApiController]
[Route("api/[controller]")]
public class PatientsController : ControllerBase
{
    [HttpGet("{id}")]
    public async Task<IActionResult> Get(int id)
    {
        var patient = await _db.Patients.FindAsync(id);
        return Ok(new { patient.FullName, patient.Mobile });
    }

    [HttpGet("{id}/visits")]
    [Authorize(Policy = "SamePatient")]
    public async Task<IActionResult> Visits(int id)
    {
        var patient = await _db.Patients.FindAsync(id);
        return Ok(new { patient.Diagnosis });
    }
}
"""

MINIMAL = """var app = WebApplication.Create(args);
app.MapGet("/invoices/{id}", async (int id, AppDb db) => await db.Invoices.FindAsync(id));
app.MapGet("/my/invoices/{id}", async (int id, ClaimsPrincipal user, AppDb db) =>
    await db.Invoices.FirstOrDefaultAsync(i => i.Id == id && i.CustomerId == user.FindFirstValue(ClaimTypes.NameIdentifier)));
app.Run();
"""


def test_records_opened_by_their_number(tmp_path):
    r, out = run(
        tmp_path,
        {
            "routes/web.php": LARAVEL_ROUTES,
            "app/Http/Controllers/InvoiceController.php": LARAVEL_CONTROLLER,
            "src/Controller/PatientController.php": SYMFONY,
            "wp-content/plugins/acme/acme.php": WORDPRESS,
            "Controllers/PatientsController.cs": ASPNET,
            "Program.cs": MINIMAL,
        },
    )
    said = " ".join(e["snippet"] for e in hits(r, "CODE-SEC-008"))
    for path in (
        "/orders/{id}",
        "/invoices/{invoice}",
        "/patients/{id}",
        "/members/",
        "api/patients/{id}",
        "/invoices/{id}",
    ):
        assert path.lower() in said.lower(), (path, said)
    for quiet in ("/my/orders/{id}", "/notes", "/visits", "/my/invoices/{id}"):
        assert quiet not in said, (quiet, said)
    assert out["CODE-SEC-008"] == "Needs Review"


# ---------------------------------------------------------------- models and forms
def test_models_and_forms_are_listed(tmp_path):
    files = {
        "app/Models/Customer.php": "<?php\nclass Customer extends Model\n{\n    protected $fillable = ['full_name', 'email', 'aadhaar_number'];\n}\n",
        "app/Http/Requests/Kyc.php": "<?php\nfunction rules() {\n    return ['pan_number' => 'required', 'mobile' => 'required|digits:10'];\n}\n",
        "src/Form/SignupType.php": "<?php\nclass SignupType {\n    function buildForm($b) {\n        $b->add('passport_no', TextType::class);\n    }\n}\n",
        "Models/Patient.cs": "public class Patient\n{\n    public int Id { get; set; }\n    [Required] public string AbhaNumber { get; set; }\n    public string VoterId { get; set; }\n}\n",
    }
    r, _ = run(tmp_path, files)
    cats = {f["category"] for f in r["inventory"]["pii_fields"]}
    assert {"AADHAAR", "EMAIL", "PAN", "PHONE", "PASSPORT", "HEALTH", "VOTER_ID"} <= cats, cats


CONSENT_EF = """public class ConsentRecord
{
    public int Id { get; set; }
    public int UserId { get; set; }
    public string Purpose { get; set; }
    public string NoticeVersion { get; set; }
    public DateTime GivenAt { get; set; }
    public DateTime? WithdrawnAt { get; set; }
}

public class AppDb : DbContext
{
    public DbSet<ConsentRecord> Consents { get; set; }
}

public class ConsentService
{
    public void Give(int userId, string purpose)
    {
        _db.Consents.Add(new ConsentRecord { UserId = userId, Purpose = purpose, NoticeVersion = "v3", GivenAt = DateTime.UtcNow });
        _db.SaveChanges();
    }
}
"""

CONSENT_LARAVEL = {
    "database/migrations/2026_01_01_create_consents_table.php": """<?php
return new class extends Migration {
    public function up(): void
    {
        Schema::create('consents', function (Blueprint $table) {
            $table->id();
            $table->foreignId('user_id');
            $table->string('purpose');
            $table->string('notice_version');
            $table->timestamp('given_at');
            $table->timestamp('withdrawn_at')->nullable();
        });
    }
};
""",
    "app/Http/Controllers/ConsentController.php": """<?php
class ConsentController extends Controller
{
    public function store($request)
    {
        Consent::create(['user_id' => auth()->id(), 'purpose' => $request->input('purpose'), 'notice_version' => 'v3', 'given_at' => now()]);
    }
}
""",
}


PEOPLE = {
    "Models/Customer.cs": "public class Customer\n{\n    public int Id { get; set; }\n    public string Email { get; set; }\n    public string Phone { get; set; }\n}\n",
    "app/Models/Member.php": "<?php\nclass Member extends Model\n{\n    protected $fillable = ['email', 'mobile'];\n}\n",
}


@pytest.mark.parametrize("files", [{"Data/Consent.cs": CONSENT_EF}, CONSENT_LARAVEL])
def test_a_consent_record_that_is_written_is_recognised(tmp_path, files):
    r, out = run(tmp_path, {**PEOPLE, **files})
    ev = engine.evaluate({"repo": r})["checks"]["CODE-CON-001"]
    assert ev["outcome"] == "Needs Review" and ev.get("found"), (
        ev
    )  # found in the code; whether it works is for a person


def test_a_consent_table_nobody_writes_to_is_not_found(tmp_path):
    files = {**PEOPLE, "Data/Consent.cs": CONSENT_EF.split("public class ConsentService")[0]}
    r, _ = run(tmp_path, files)
    ev = engine.evaluate({"repo": r})["checks"]["CODE-CON-001"]
    assert not ev.get("found"), ev


# ---------------------------------------------------------------- a message before consent is saved (CODE-CON-003)
def test_a_message_before_consent_in_php_and_csharp(tmp_path):
    php = "<?php\nfunction register($request) {\n    $user = User::create($request->all());\n    Mail::to($user)->send(new Welcome($user));\n    Consent::create(['user_id' => $user->id, 'purpose' => 'offers']);\n}\n"
    cs = 'class S { async Task Register(User u) {\n    await _emailSender.SendEmailAsync(u.Email, "Welcome", "Offers inside");\n    _db.Consents.Add(new ConsentRecord { UserId = u.Id, Purpose = "offers" });\n} }\n'
    r, out = run(tmp_path, {"reg.php": php, "Reg.cs": cs})
    assert {e["function"] for e in hits(r, "CODE-CON-003")} == {"register", "Register"}


# ---------------------------------------------------------------- what cannot be followed
def test_calls_by_a_name_built_while_running_are_could_not_confirm(tmp_path):
    php = "<?php\nfunction f($obj, $action, $user) {\n    call_user_func([$obj, $action], $user->email);\n}\n"
    cs = "class A { void M(object svc, string name, User u) { svc.GetType().GetMethod(name).Invoke(svc, new object[] { u.Email }); } }\n"
    r, out = run(tmp_path, {"d.php": php, "D.cs": cs})
    for rule in ("CODE-SEC-002", "CODE-TP-002"):
        assert out[rule] != "Passed"
        assert "could not be followed" in r["unproven"].get(rule, ""), (rule, r["unproven"].get(rule))


def test_twenty_runs_give_the_same_answer(tmp_path):
    first = None
    for i in range(20):
        r, out = run(tmp_path / str(i), {"routes/web.php": LARAVEL_ROUTES, "Program.cs": MINIMAL})
        got = (out["CODE-SEC-008"], sorted(e["snippet"] for e in hits(r, "CODE-SEC-008")))
        assert first is None or got == first
        first = got
