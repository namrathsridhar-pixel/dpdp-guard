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
    _, quiet = run(tmp_path / "q", {"app.py": "def add(a, b):\n    return a + b\n"})
    assert {quiet[r] for r in PROPOSED} == {"Not Tested"}  # nothing to check is not a pass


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


def test_without_the_proposed_ids_nothing_is_said(tmp_path):
    r, out = run(tmp_path, {"app.py": FLASK})
    assert not any(hits(r, rid) for rid in PROPOSED)
    assert not set(PROPOSED) & set(r.get("unproven", {}))
