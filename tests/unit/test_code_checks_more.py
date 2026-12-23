"""Stage B of feat/more-checks: three code checks. Each is "please check" (Needs Review) or "could not confirm"
(Not Tested with the reason); never Failed and never Passed. Made-up code only.

CODE-SEC-008: a record opened by its number with no check that it belongs to the signed-in person.
CODE-SEC-009: personal data printed, downloaded or exported with no access log.
CODE-CON-003: a message or a session link sent before consent is saved."""

import pytest

from dpdp_guard import engine, rulepack
from dpdp_guard.scanners import repo

PROPOSED = ("CODE-SEC-008", "CODE-SEC-009", "CODE-CON-003")


@pytest.fixture
def proposed(monkeypatch):
    rules = rulepack.load()["rules"]
    for rid in PROPOSED:
        monkeypatch.setitem(
            rules,
            rid,
            {
                "id": rid,
                "target": "repo",
                "title": rid,
                "severity": "MAJOR",
                "confidence": "Possible",
                "obligations": [],
                "ref": ["s.8(5)"],
                "rationale": "",
                "remediation": "",
            },
        )


def run(tmp_path, files: dict):
    for name, text in files.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    r = repo.scan_path(tmp_path)
    out = {k: v["outcome"] for k, v in engine.evaluate({"repo": r})["checks"].items()}
    return r, out


def hits(r, rid):
    return [s["evidence"] for s in r["signals"] if s["rule_id"] == rid]


def at(r, rid):
    """The handler names a check points at."""
    return sorted({e.get("function") for e in hits(r, rid)})


FLASK = """from flask import Flask, abort, request, Response
from flask_login import login_required, current_user
import csv, io, logging

app = Flask(__name__)
log = logging.getLogger(__name__)


@app.get("/orders/<int:order_id>")
@login_required
def order_detail(order_id):
    order = Order.query.get_or_404(order_id)
    return {"address": order.shipping_address, "phone": order.phone}


@app.get("/my/orders/<int:order_id>")
@login_required
def my_order(order_id):
    order = Order.query.filter_by(id=order_id, user_id=current_user.id).first_or_404()
    return {"address": order.shipping_address}


@app.get("/orders/<int:order_id>/status")
@login_required
def order_status(order_id):
    order = Order.query.get_or_404(order_id)
    if order.user_id != current_user.id:
        abort(403)
    return {"status": order.status, "phone": order.phone}


@app.get("/products/<int:product_id>")
def product(product_id):
    p = Product.query.get_or_404(product_id)
    return {"title": p.title, "price": p.price}


@app.get("/me")
@login_required
def me():
    u = User.query.get(current_user.id)
    return {"email": u.email}


@app.get("/admin/users/<int:user_id>")
@admin_required
def admin_user(user_id):
    u = User.query.get_or_404(user_id)
    return {"email": u.email}


@app.get("/invoices/<int:invoice_id>")
@login_required
def invoice(invoice_id):
    return render_invoice(invoice_id)


@app.get("/admin/customers/export")
@login_required
def export_customers():
    buf = io.StringIO()
    w = csv.writer(buf)
    for u in User.query.all():
        w.writerow([u.full_name, u.email, u.phone])
    return Response(buf.getvalue(), mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=c.csv"})


@app.get("/admin/customers/export-logged")
@login_required
def export_customers_logged():
    log.info("customer export by %s", current_user.id)
    buf = io.StringIO()
    csv.writer(buf).writerows([[u.full_name, u.email] for u in User.query.all()])
    return Response(buf.getvalue(), mimetype="text/csv")


@app.get("/admin/customers/export-audited")
@login_required
def export_customers_audited():
    audit_log.create(actor=current_user.id, action="export customers")
    buf = io.StringIO()
    csv.writer(buf).writerows([[u.full_name, u.mobile] for u in User.query.all()])
    return Response(buf.getvalue(), mimetype="text/csv")


@app.get("/catalogue.csv")
def catalogue():
    buf = io.StringIO()
    csv.writer(buf).writerows([[p.title, p.price] for p in Product.query.all()])
    return Response(buf.getvalue(), mimetype="text/csv")


@app.post("/signup")
def signup():
    data = request.get_json()
    user = User(email=data["email"], phone=data["phone"])
    db.session.add(user)
    db.session.commit()
    send_sms(user.phone, "Welcome to Acme! See this week's offers")
    Consent.create(user_id=user.id, purpose="marketing", given_at=now())
    return {"ok": True}


@app.post("/signup-in-order")
def signup_in_order():
    data = request.get_json()
    user = User(email=data["email"], phone=data["phone"])
    db.session.add(user)
    db.session.commit()
    Consent.create(user_id=user.id, purpose="marketing", given_at=now())
    send_sms(user.phone, "Welcome to Acme! See this week's offers")
    return {"ok": True}


@app.post("/signup-otp")
def signup_otp():
    data = request.get_json()
    code = make_code()
    send_sms(data["phone"], f"Your OTP is {code}")
    save_consent(data["phone"], data["consent"])
    return {"ok": True}


@app.post("/signup-elsewhere")
def signup_elsewhere():
    data = request.get_json()
    send_mail("Welcome", "Thanks for joining", "hello@acme.example", [data["email"]])
    finish_signup(data["email"], data["marketing_consent"])
    return {"ok": True}
"""


def test_flask_record_opened_by_number(tmp_path, proposed):
    r, out = run(tmp_path, {"app.py": FLASK})
    assert at(r, "CODE-SEC-008") == ["order_detail"]  # not my_order, order_status, product, me or the admin route
    assert out["CODE-SEC-008"] == "Needs Review"
    assert "invoice" in r["stats"]["more_checks"]["CODE-SEC-008"]["could_not_confirm"]


def test_flask_export_without_an_access_log(tmp_path, proposed):
    r, out = run(tmp_path, {"app.py": FLASK})
    assert at(r, "CODE-SEC-009") == ["export_customers"]  # not the logged, audited or product exports
    assert out["CODE-SEC-009"] == "Needs Review"


def test_flask_message_before_consent(tmp_path, proposed):
    r, out = run(tmp_path, {"app.py": FLASK})
    assert at(r, "CODE-CON-003") == ["signup"]  # not the right order, not an OTP
    assert out["CODE-CON-003"] == "Needs Review"
    assert "signup_elsewhere" in r["stats"]["more_checks"]["CODE-CON-003"]["could_not_confirm"]


FASTAPI = """from fastapi import FastAPI, Depends, HTTPException

app = FastAPI()


@app.get("/claims/{claim_id}")
def read_claim(claim_id: int, db=Depends(get_db)):
    claim = db.get(Claim, claim_id)
    return {"policyholder": claim.full_name, "diagnosis": claim.diagnosis}


@app.get("/me/claims/{claim_id}")
def read_my_claim(claim_id: int, db=Depends(get_db), user=Depends(get_current_user)):
    claim = db.query(Claim).filter(Claim.id == claim_id, Claim.user_id == user.id).first()
    if claim is None:
        raise HTTPException(404)
    return {"diagnosis": claim.diagnosis}
"""

DJANGO_URLS = """from django.urls import path
from . import views

urlpatterns = [
    path("patients/<int:pk>/", views.patient_detail),
    path("my/patients/<int:pk>/", views.my_patient),
    path("patients/export/", views.export_patients),
]
"""

DJANGO_VIEWS = """import csv
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404


def patient_detail(request, pk):
    patient = get_object_or_404(Patient, pk=pk)
    return JsonResponse({"name": patient.full_name, "mobile": patient.mobile})


def my_patient(request, pk):
    patient = get_object_or_404(Patient, pk=pk, doctor=request.user)
    return JsonResponse({"name": patient.full_name})


def export_patients(request):
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="patients.csv"'
    writer = csv.writer(response)
    for p in Patient.objects.all():
        writer.writerow([p.full_name, p.mobile, p.date_of_birth])
    return response
"""


def test_fastapi_and_django(tmp_path, proposed):
    r, out = run(
        tmp_path,
        {"api.py": FASTAPI, "clinic/urls.py": DJANGO_URLS, "clinic/views.py": DJANGO_VIEWS},
    )
    assert at(r, "CODE-SEC-008") == ["patient_detail", "read_claim"]
    assert at(r, "CODE-SEC-009") == ["export_patients"]


EXPRESS = """const express = require('express');
const router = express.Router();

router.get('/patients/:id', requireLogin, async (req, res) => {
  const patient = await Patient.findById(req.params.id);
  res.json({ name: patient.full_name, phone: patient.phone });
});

router.get('/my/appointments/:id', requireLogin, async (req, res) => {
  const appt = await Appointment.findOne({ _id: req.params.id, patientId: req.user.id });
  res.json({ when: appt.slot, phone: appt.phone });
});

router.get('/patients/:id/records.pdf', requireLogin, async (req, res) => {
  const patient = await Patient.findOne({ _id: req.params.id, doctorId: req.user.id });
  res.download(patient.recordsPath, 'records.pdf');
});

router.post('/register', async (req, res) => {
  const user = await User.create({ email: req.body.email, mobile: req.body.mobile });
  await sendSms(user.mobile, 'Thanks for joining! Offers inside');
  await Consent.create({ userId: user.id, purpose: 'marketing', givenAt: new Date() });
  res.json({ ok: true });
});

router.post('/register-in-order', async (req, res) => {
  const user = await User.create({ email: req.body.email, mobile: req.body.mobile });
  await Consent.create({ userId: user.id, purpose: 'marketing', givenAt: new Date() });
  await sendSms(user.mobile, 'Thanks for joining! Offers inside');
  res.json({ ok: true });
});

module.exports = router;
"""


def test_express(tmp_path, proposed):
    r, out = run(tmp_path, {"routes.js": EXPRESS})
    assert len(hits(r, "CODE-SEC-008")) == 1 and "/patients/:id" in hits(r, "CODE-SEC-008")[0]["snippet"]
    assert len(hits(r, "CODE-SEC-009")) == 1 and "records.pdf" in hits(r, "CODE-SEC-009")[0]["snippet"]
    assert len(hits(r, "CODE-CON-003")) == 1 and "/register" in hits(r, "CODE-CON-003")[0]["snippet"]


SPRING = """package acme;

@RestController
public class CustomerController {
  @GetMapping("/customers/{id}")
  public Customer get(@PathVariable Long id) {
    return repo.findById(id).orElseThrow();
  }

  @GetMapping("/accounts/{id}")
  @PreAuthorize("@guard.owns(#id)")
  public Account account(@PathVariable Long id) {
    return accounts.findById(id).orElseThrow();
  }
}
"""

GO = """package main

import (
	"encoding/json"
	"net/http"

	"github.com/gorilla/mux"
)

func main() {
	r := mux.NewRouter()
	r.HandleFunc("/orders/{id}", getOrder)
	r.HandleFunc("/products/{id}", getProduct)
	http.ListenAndServe(":8080", r)
}

func getOrder(w http.ResponseWriter, r *http.Request) {
	id := mux.Vars(r)["id"]
	order, _ := store.GetOrder(id)
	json.NewEncoder(w).Encode(map[string]string{"address": order.Address, "phone": order.Phone})
}

func getProduct(w http.ResponseWriter, r *http.Request) {
	id := mux.Vars(r)["id"]
	p, _ := store.GetProduct(id)
	json.NewEncoder(w).Encode(map[string]string{"title": p.Title})
}
"""


def test_spring_and_go(tmp_path, proposed):
    r, out = run(tmp_path, {"CustomerController.java": SPRING, "main.go": GO})
    snippets = " ".join(e["snippet"] for e in hits(r, "CODE-SEC-008"))
    assert "/customers/{id}" in snippets and "/orders/{id}" in snippets
    assert "/accounts/{id}" not in snippets and "/products/{id}" not in snippets


def test_never_failed_never_passed(tmp_path, proposed):
    _, out = run(tmp_path, {"app.py": FLASK, "routes.js": EXPRESS})
    assert {out[r] for r in PROPOSED} <= {"Needs Review", "Not Tested"}
    r, quiet = run(tmp_path / "q", {"app.py": "def add(a, b):\n    return a + b\n"})
    assert {quiet[r] for r in PROPOSED} == {"Not Tested"}  # nothing to check is not a pass
    said = engine.evaluate({"repo": r})["checks"]["CODE-CON-003"]["evidence"][0]
    assert said.startswith("No function was seen") and "not proof that there is none" in said


def test_clean_code_is_could_not_confirm_never_passed(tmp_path, proposed):
    clean = (
        FLASK.split('\n\n@app.get("/orders/<int:order_id>")')[0]
        + """

@app.get("/my/orders/<int:order_id>")
@login_required
def my_order(order_id):
    order = Order.query.filter_by(id=order_id, user_id=current_user.id).first_or_404()
    return {"address": order.shipping_address}
"""
    )
    r, out = run(tmp_path, {"app.py": clean})
    assert out["CODE-SEC-008"] == "Not Tested" and not hits(r, "CODE-SEC-008")
    said = engine.evaluate({"repo": r})["checks"]["CODE-SEC-008"]["evidence"][0]
    assert "1 route" in said and "a person confirms" in said


def test_test_files_are_not_counted(tmp_path, proposed):
    r, out = run(tmp_path, {"tests/test_app.py": FLASK})
    assert not any(hits(r, rid) for rid in PROPOSED)


def test_without_the_proposed_ids_nothing_is_said(tmp_path, monkeypatch):
    for rid in PROPOSED:
        monkeypatch.delitem(rulepack.load()["rules"], rid)
    r, out = run(tmp_path, {"app.py": FLASK})
    assert not any(hits(r, rid) for rid in PROPOSED)
    assert not set(PROPOSED) & set(r.get("unproven", {}))


# ---------------------------------------------------------------- look-alikes for each fix made after the fresh cases
LOOKALIKES = {
    # a task started with .delay() counts as the message it sends
    "task-after-consent": (
        {
            "tasks.py": '@shared_task\ndef send_offer_sms(uid):\n    sms.send(User.objects.get(id=uid).phone, "Offers")\n',
            "views.py": 'def join(request):\n    u = User.objects.create(phone=request.POST["phone"])\n    Consent.objects.create(user=u, purpose="offers")\n    send_offer_sms.delay(u.id)\n',
        },
        "CODE-CON-003",
        "quiet",
        "join",
    ),
    "non-sending-task-first": (
        {
            "tasks.py": "@shared_task\ndef rebuild_index(uid):\n    search.reindex(uid)\n",
            "views.py": 'def join2(request):\n    u = User.objects.create(phone=request.POST["phone"])\n    rebuild_index.delay(u.id)\n    Consent.objects.create(user=u, purpose="offers")\n',
        },
        "CODE-CON-003",
        "quiet",
        "join2",
    ),
    # a number in a name that also names a type is still a record's number; a phone number is not
    "lookup-by-phone": (
        {
            "a.py": '@app.get("/by-phone/<phone_no>")\ndef by_phone(phone_no):\n    u = User.query.filter_by(phone_no=phone_no).first()\n    return {"email": u.email}\n'
        },
        "CODE-SEC-008",
        "quiet",
        "by_phone",
    ),
    "salary-slip-number": (
        {
            "a.py": '@app.get("/salary-slips/<salary_slip_id>")\ndef slip(salary_slip_id):\n    s = SalarySlip.query.get(salary_slip_id)\n    return {"net": s.net_pay}\n'
        },
        "CODE-SEC-008",
        "hit",
        "slip",
    ),
    # SQL written as text
    "sql-owned": (
        {
            "a.js": "app.get('/statements/:id', auth, async (req, res) => {\n  const st = await db.query('SELECT * FROM statements WHERE id = $1 AND user_id = $2', [req.params.id, req.user.id]);\n  res.json({ account: st.rows[0].account_number });\n});\n"
        },
        "CODE-SEC-008",
        "quiet",
        "/statements/:id",
    ),
    "sql-update-counter": (
        {
            "a.js": "app.post('/articles/:id/hit', async (req, res) => {\n  await db.query('UPDATE articles SET hits = hits + 1 WHERE id = $1', [req.params.id]);\n  res.json({ ok: true });\n});\n"
        },
        "CODE-SEC-008",
        "quiet",
        "/articles/:id/hit",
    ),
    # a dependency named current_* is the signed-in person; get_db is not
    "depends-db-only": (
        {
            "a.py": '@app.get("/claims/{claim_id}")\ndef claim(claim_id: int, db=Depends(get_db)):\n    c = db.get(Claim, claim_id)\n    return {"diagnosis": c.diagnosis}\n'
        },
        "CODE-SEC-008",
        "hit",
        "claim",
    ),
    "depends-current-member": (
        {
            "a.py": '@app.get("/cards/{card_id}")\ndef card(card_id: int, member=Depends(current_member), db=Depends(get_db)):\n    c = db.query(Card).filter(Card.id == card_id, Card.member_id == member.id).first()\n    return {"name": c.holder_name}\n'
        },
        "CODE-SEC-008",
        "quiet",
        "card",
    ),
    # places alone are not about a person; a name with a place is
    "names-and-cities": (
        {
            "a.py": "import csv\n\n\ndef write_members(out):\n    w = csv.writer(out)\n    for m in Member.query.all():\n        w.writerow([m.full_name, m.city])\n"
        },
        "CODE-SEC-009",
        "hit",
        "write_members",
    ),
    "pincode-counts": (
        {
            "a.py": "import csv\n\n\ndef write_pin_counts(out, counts):\n    w = csv.writer(out)\n    for pincode, n in counts.items():\n        w.writerow([pincode, n])\n"
        },
        "CODE-SEC-009",
        "quiet",
        "write_pin_counts",
    ),
    # a log line must say who did it
    "log-without-who": (
        {
            "a.py": 'import logging\nimport pandas as pd\nlogger = logging.getLogger(__name__)\n\n\ndef export_members(path):\n    rows = [(m.full_name, m.email) for m in Member.query.all()]\n    pd.DataFrame(rows).to_excel(path)\n    logger.info("exported %d rows", len(rows))\n'
        },
        "CODE-SEC-009",
        "hit",
        "export_members",
    ),
    "log-with-actor": (
        {
            "a.py": 'import logging\nimport pandas as pd\nlogger = logging.getLogger(__name__)\n\n\ndef export_members2(path, actor):\n    rows = [(m.full_name, m.email) for m in Member.query.all()]\n    pd.DataFrame(rows).to_excel(path)\n    logger.info("export by %s", actor)\n'
        },
        "CODE-SEC-009",
        "quiet",
        "export_members2",
    ),
    # consent read before the message: fine; read only after it: cannot tell
    "consent-checked-after": (
        {
            "a.js": "async function promo(user) {\n  await sendSms(user.phone, 'Sale today');\n  if (user.marketingConsent) {\n    await sendEmail(user.email, 'Sale today');\n  }\n}\n"
        },
        "CODE-CON-003",
        "could",
        "promo",
    ),
    "consent-filtered-first": (
        {
            "a.py": 'def blast(users):\n    for u in [x for x in users if x.marketing_consent]:\n        send_sms(u.phone, "Sale today")\n'
        },
        "CODE-CON-003",
        "quiet",
        "blast",
    ),
    # NestJS routes
    "nest-owned": (
        {
            "notes.controller.ts": "@Controller('notes')\nexport class NotesController {\n  @Get(':id')\n  one(@Param('id') id: string, @Req() req) {\n    return this.repo.findOne({ where: { id, ownerId: req.user.id } });\n  }\n}\n"
        },
        "CODE-SEC-008",
        "quiet",
        "/notes/:id",
    ),
    "nest-list-without-number": (
        {
            "notes.controller.ts": "@Controller('notes')\nexport class NotesController {\n  @UseGuards(AuthGuard)\n  @Get()\n  all() {\n    return this.repo.find();\n  }\n}\n"
        },
        "CODE-SEC-008",
        "quiet",
        "/notes",
    ),
    # class-based views
    "viewset-scoped": (
        {
            "v.py": "class InvoiceViewSet(viewsets.ModelViewSet):\n    serializer_class = InvoiceSerializer\n\n    def get_queryset(self):\n        return Invoice.objects.filter(customer=self.request.user)\n"
        },
        "CODE-SEC-008",
        "quiet",
        "InvoiceViewSet",
    ),
    "list-view-only": (
        {"v.py": "class CityList(generics.ListAPIView):\n    queryset = City.objects.all()\n"},
        "CODE-SEC-008",
        "quiet",
        "CityList",
    ),
}


@pytest.mark.parametrize("case", sorted(LOOKALIKES))
def test_lookalikes_for_each_fix(case, tmp_path, proposed):
    files, rid, want, target = LOOKALIKES[case]
    r, _ = run(tmp_path, files)
    named = [e for e in hits(r, rid) if target == e.get("function") or target in e.get("snippet", "")]
    could = (r["stats"].get("more_checks") or {}).get(rid, {}).get("could_not_confirm", [])
    got = "hit" if named else "could" if any(target in c for c in could) else "quiet"
    assert got == want, (case, got, [e["snippet"] for e in hits(r, rid)], could)
