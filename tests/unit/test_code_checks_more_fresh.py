"""Stage B of feat/more-checks: 30 fresh cases, written after the build with names not used while building.

Each expectation is what a careful reviewer would say: "hit" (please check), "quiet" (nothing to say) or "could"
(could not confirm). Made-up code only."""

import pytest

from dpdp_guard import rulepack
from dpdp_guard.scanners import repo

PROPOSED = ("CODE-SEC-008", "CODE-SEC-009", "CODE-CON-003")

CASES = {
    # ---- CODE-SEC-008: a record opened by its number
    "flask-blueprint-payslip": (
        {
            "hr.py": 'from flask import Blueprint\nbp = Blueprint("hr", __name__)\n\n\n@bp.route("/payslips/<payslip_id>")\n@login_required\ndef payslip(payslip_id):\n    slip = Payslip.query.get(payslip_id)\n    return {"net": slip.net_pay, "pan": slip.pan_number}\n'
        },
        "CODE-SEC-008",
        "hit",
        "payslip",
    ),
    "fastapi-marksheet-own-student": (
        {
            "school.py": 'from fastapi import FastAPI, Depends\napp = FastAPI()\n\n\n@app.get("/marksheets/{sheet_id}")\ndef marksheet(sheet_id: int, student=Depends(current_student), db=Depends(get_db)):\n    m = db.query(Marksheet).filter(Marksheet.id == sheet_id, Marksheet.student_id == student.id).first()\n    return {"name": m.student_name, "marks": m.total}\n'
        },
        "CODE-SEC-008",
        "quiet",
        "marksheet",
    ),
    "express-ride-history-owned": (
        {
            "rides.js": "const app = require('express')();\napp.get('/rides/:rideId', auth, async (req, res) => {\n  const ride = await Ride.findAll({ where: { id: req.params.rideId, riderId: req.user.id } });\n  res.json({ pickup: ride.pickup_address, phone: ride.rider_phone });\n});\n"
        },
        "CODE-SEC-008",
        "quiet",
        "/rides/:rideId",
    ),
    "express-statement-raw-sql": (
        {
            "bank.js": "const app = require('express')();\napp.get('/statements/:statementId', auth, async (req, res) => {\n  const st = await db.query('SELECT * FROM statements WHERE id = $1', [req.params.statementId]);\n  res.json({ account: st.rows[0].account_number, holder: st.rows[0].holder_name });\n});\n"
        },
        "CODE-SEC-008",
        "hit",
        "/statements/:statementId",
    ),
    "nest-ticket-service": (
        {
            "tickets.controller.ts": "@Controller('tickets')\nexport class TicketsController {\n  constructor(private readonly ticketsService: TicketsService) {}\n\n  @Get(':id')\n  findOne(@Param('id') id: string) {\n    return this.ticketsService.findOne(+id);\n  }\n}\n"
        },
        "CODE-SEC-008",
        # corrected after the first run: the service gets the number and nobody's identity, so nothing can
        # tie the ticket to the person; "please check" is the right answer, not "could not confirm"
        "hit",
        "/tickets/:id",
    ),
    "spring-account-owner-service": (
        {
            "AccountController.java": 'public class AccountController {\n  @GetMapping("/bank-accounts/{id}")\n  public BankAccount get(@PathVariable Long id, Principal principal) {\n    return accountService.getForOwner(id, principal.getName());\n  }\n}\n'
        },
        "CODE-SEC-008",
        "quiet",
        "/bank-accounts/{id}",
    ),
    "gin-loan": (
        {
            "loans.go": 'package main\n\nfunc routes(r *gin.Engine) {\n\tr.GET("/loans/:id", getLoan)\n}\n\nfunc getLoan(c *gin.Context) {\n\tid := c.Param("id")\n\tloan, _ := repo.FindLoan(id)\n\tc.JSON(200, gin.H{"borrower": loan.BorrowerName, "pan": loan.Pan})\n}\n'
        },
        "CODE-SEC-008",
        "hit",
        "/loans/:id",
    ),
    "drf-viewset-all-orders": (
        {
            "views.py": "from rest_framework import viewsets\n\n\nclass OrderViewSet(viewsets.ModelViewSet):\n    queryset = Order.objects.all()\n    serializer_class = OrderSerializer\n"
        },
        "CODE-SEC-008",
        "could",
        "OrderViewSet",
    ),
    "flask-admin-role": (
        {
            "admin.py": '@app.get("/staff/<int:staff_id>")\n@login_required\ndef staff_profile(staff_id):\n    if not current_user.is_admin:\n        abort(403)\n    s = Staff.query.get_or_404(staff_id)\n    return {"email": s.email}\n'
        },
        "CODE-SEC-008",
        "quiet",
        "staff_profile",
    ),
    "product-by-slug": (
        {
            "shop.py": '@app.get("/products/<slug>")\ndef product_page(slug):\n    p = Product.query.filter_by(slug=slug).first_or_404()\n    return {"title": p.title, "price": p.price}\n'
        },
        "CODE-SEC-008",
        "quiet",
        "product_page",
    ),
    # ---- CODE-SEC-009: an export with no access log
    "pandas-employee-export": (
        {
            "jobs.py": "import pandas as pd\n\n\ndef export_employees(path):\n    rows = [(e.full_name, e.email, e.salary) for e in Employee.query.all()]\n    pd.DataFrame(rows).to_excel(path)\n"
        },
        "CODE-SEC-009",
        "hit",
        "export_employees",
    ),
    "pandas-export-logged-by-name": (
        {
            "jobs.py": 'import logging\nimport pandas as pd\nlogger = logging.getLogger(__name__)\n\n\ndef export_staff(path, requested_by):\n    rows = [(e.full_name, e.email) for e in Employee.query.all()]\n    pd.DataFrame(rows).to_excel(path)\n    logger.info("staff export to %s by %s", path, requested_by.email)\n'
        },
        "CODE-SEC-009",
        "quiet",
        "export_staff",
    ),
    "react-print-prescription": (
        {
            "Prescription.jsx": "export function PrescriptionView({ patient, rx }) {\n  const onPrint = () => {\n    document.title = patient.full_name;\n    window.print();\n  };\n  return null;\n}\n"
        },
        "CODE-SEC-009",
        "hit",
        "onPrint",
    ),
    "spring-kyc-pdf": (
        {
            "KycController.java": 'public class KycController {\n  @GetMapping("/kyc/{customerId}/pdf")\n  public ResponseEntity<byte[]> pdf(@PathVariable Long customerId) {\n    byte[] body = kycService.pdfFor(customerId);\n    return ResponseEntity.ok().header(HttpHeaders.CONTENT_DISPOSITION, "attachment; filename=kyc.pdf").body(body);\n  }\n}\n'
        },
        "CODE-SEC-009",
        "hit",
        "/kyc/{customerId}/pdf",
    ),
    "express-morgan-export": (
        {
            "app.js": "const morgan = require('morgan');\napp.use(morgan('combined'));\n",
            "export.js": "router.get('/members/export', auth, async (req, res) => {\n  const members = await Member.find();\n  res.attachment('members.csv');\n  res.send(toCsv(members.map(m => [m.full_name, m.phone])));\n});\n",
        },
        "CODE-SEC-009",
        "could",
        "/members/export",
    ),
    "product-price-csv": (
        {
            "prices.py": "import csv\n\n\ndef write_price_list(out):\n    w = csv.writer(out)\n    for p in Product.query.all():\n        w.writerow([p.sku_code, p.title, p.price])\n"
        },
        "CODE-SEC-009",
        "quiet",
        "write_price_list",
    ),
    "express-audit-trail": (
        {
            "export.js": "router.get('/donors/export', auth, async (req, res) => {\n  await auditTrail.record({ actor: req.user.id, action: 'export donors' });\n  const donors = await Donor.find();\n  res.attachment('donors.csv');\n  res.send(toCsv(donors.map(d => [d.full_name, d.email])));\n});\n"
        },
        "CODE-SEC-009",
        "quiet",
        "/donors/export",
    ),
    "flask-lab-report-download": (
        {
            "lab.py": 'from flask import send_file\n\n\n@app.get("/lab-reports/<int:report_id>/download")\n@login_required\ndef lab_report(report_id):\n    rep = LabReport.query.get_or_404(report_id)\n    return send_file(rep.pdf_path, as_attachment=True)\n'
        },
        "CODE-SEC-009",
        "hit",
        "lab_report",
    ),
    "go-users-csv": (
        {
            "export.go": 'package main\n\nfunc exportUsers(w http.ResponseWriter, r *http.Request) {\n\tw.Header().Set("Content-Disposition", "attachment; filename=users.csv")\n\tcw := csv.NewWriter(w)\n\tfor _, u := range store.AllUsers() {\n\t\tcw.Write([]string{u.Name, u.Email})\n\t}\n}\n'
        },
        "CODE-SEC-009",
        "hit",
        "exportUsers",
    ),
    "city-counts-csv": (
        {
            "stats.py": "import csv\n\n\ndef write_city_counts(out, counts):\n    w = csv.writer(out)\n    for city, n in counts.items():\n        w.writerow([city, n])\n"
        },
        "CODE-SEC-009",
        "quiet",
        "write_city_counts",
    ),
    # ---- CODE-CON-003: a message or a link before consent is saved
    "django-welcome-mail-first": (
        {
            "accounts.py": 'from django.core.mail import send_mail\n\n\ndef register(request):\n    user = User.objects.create(email=request.POST["email"])\n    send_mail("Welcome", "Offers inside", "hi@shop.example", [user.email])\n    ConsentRecord.objects.create(user=user, purpose="marketing")\n    return redirect("/")\n'
        },
        "CODE-CON-003",
        "hit",
        "register",
    ),
    "whatsapp-promo-first": (
        {
            "onboard.js": "async function onboard(user) {\n  await whatsapp.sendTemplate(user.phone, 'promo_offer');\n  await saveConsent(user.id, 'marketing');\n}\n"
        },
        "CODE-CON-003",
        "hit",
        "onboard",
    ),
    "fastapi-consent-then-background-mail": (
        {
            "signup.py": '@app.post("/join")\ndef join(body: JoinIn, background: BackgroundTasks, db=Depends(get_db)):\n    user = crud.create_user(db, body)\n    crud.create_consent(db, user.id, body.purposes)\n    background.add_task(send_welcome_email, user.email)\n    return {"ok": True}\n'
        },
        "CODE-CON-003",
        "quiet",
        "join",
    ),
    "magic-link-first": (
        {
            "auth.py": 'def start_trial(user):\n    link = generate_magic_link(user)\n    email_service.send(user.email, link)\n    record_consent(user, "trial terms")\n'
        },
        "CODE-CON-003",
        "hit",
        "start_trial",
    ),
    "verification-code-first": (
        {
            "verify.py": 'def begin(phone):\n    code = make_code()\n    sms_client.send(phone, f"{code} is your verification code")\n    save_consent(phone, "service")\n'
        },
        "CODE-CON-003",
        "quiet",
        "begin",
    ),
    "session-replay-link-first": (
        {
            "support.js": "async function openTicket(user) {\n  const url = getSessionURL();\n  await notifier.send(user.email, url);\n  await recordConsent(user.id, 'support');\n}\n"
        },
        "CODE-CON-003",
        "hit",
        "openTicket",
    ),
    "send-after-checking-consent": (
        {
            "offers.js": "async function sendOffer(user) {\n  if (!user.marketingConsent) return;\n  await sendSms(user.phone, 'Diwali offer: 20% off');\n}\n"
        },
        "CODE-CON-003",
        "quiet",
        "sendOffer",
    ),
    "celery-task-first": (
        {
            "tasks.py": '@shared_task\ndef send_offer_sms(user_id):\n    u = User.objects.get(id=user_id)\n    sms.send(u.phone, "New offers for you")\n',
            "views.py": 'def signup(request):\n    user = User.objects.create(phone=request.POST["phone"])\n    send_offer_sms.delay(user.id)\n    Consent.objects.create(user=user, purpose="offers")\n    return redirect("/")\n',
        },
        "CODE-CON-003",
        "hit",
        "signup",
    ),
    "spring-mail-before-consent": (
        {
            "SignupService.java": 'public class SignupService {\n  public void signUp(User user) {\n    mailSender.send(welcomeMessage(user));\n    consentRepository.save(new Consent(user, "marketing"));\n  }\n}\n'
        },
        "CODE-CON-003",
        "hit",
        "signUp",
    ),
    "go-consent-first": (
        {
            "signup.go": 'package main\n\nfunc signUp(ctx context.Context, u User) error {\n\tif err := db.SaveConsent(ctx, u.ID, "marketing"); err != nil {\n\t\treturn err\n\t}\n\treturn smsClient.Send(u.Phone, "Welcome! Offers inside")\n}\n'
        },
        "CODE-CON-003",
        "quiet",
        "signUp",
    ),
}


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
                "ref": [],
                "rationale": "",
                "remediation": "",
            },
        )


def test_thirty():
    assert len(CASES) == 30 and {c[1] for c in CASES.values()} == set(PROPOSED)


@pytest.mark.parametrize("case", sorted(CASES))
def test_fresh(case, tmp_path, proposed):
    files, rid, want, target = CASES[case]
    for name, text in files.items():
        (tmp_path / name).write_text(text)
    r = repo.scan_path(tmp_path)
    hit = [s["evidence"] for s in r["signals"] if s["rule_id"] == rid]
    named = [e for e in hit if target == e.get("function") or target in e.get("snippet", "")]
    could = (r["stats"].get("more_checks") or {}).get(rid, {}).get("could_not_confirm", [])
    got = "hit" if named else "could" if any(target in c for c in could) else "quiet"
    assert got == want, (case, got, [e["snippet"] for e in hit], could)
