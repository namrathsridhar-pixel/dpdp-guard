"""Stage C of feat/more-checks, code: private details in message templates, cloud files (queue encryption, data
region) and error-report settings for JavaScript. "Please check" (Needs Review) or "could not confirm" (Not Tested
with the reason); never Failed, never Passed. Made-up code only.

CODE-SEC-010: an SMS, e-mail, WhatsApp or push message carries a private detail (Aadhaar, PAN, account, health ...).
CODE-SEC-011: a queue, topic or stream in a cloud file is not encrypted.
CODE-XB-001: a cloud file keeps data in a region outside India.
CODE-TP-003: browser error reports or session replays can carry personal data (Sentry, Datadog RUM, LogRocket)."""

import json

import pytest

from dpdp_guard import engine, rulepack
from dpdp_guard.scanners import repo

PROPOSED = ("CODE-SEC-010", "CODE-SEC-011", "CODE-XB-001", "CODE-TP-003")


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


def run(tmp_path, files: dict):
    for name, text in files.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    r = repo.scan_path(tmp_path)
    return r, {k: v["outcome"] for k, v in engine.evaluate({"repo": r})["checks"].items()}


def hits(r, rid):
    return [s["evidence"] for s in r["signals"] if s["rule_id"] == rid]


def places(r, rid):
    return sorted(f"{e['file']}:{e.get('what', '')}" for e in hits(r, rid))


def could(r, rid):
    return (r["stats"].get("more_checks") or {}).get(rid, {}).get("could_not_confirm", [])


# ---------------------------------------------------------------- message templates
TEMPLATES = {
    "templates/sms/loan_approved.txt": "Dear {{ name }}, your loan for PAN {{ pan_number }} is approved.",
    "templates/email/welcome.html": "<p>Hi {{ user.first_name }}, welcome to Acme!</p>",
    "templates/sms/otp.txt": "{{ otp }} is your OTP. Do not share it.",
    "templates/whatsapp/kyc.json": json.dumps(
        {"name": "kyc_done", "components": [{"type": "BODY", "text": "Aadhaar ending {{ aadhaar_last4 }} verified"}]}
    ),
    "templates/whatsapp/statement.json": json.dumps(
        {"name": "statement", "components": [{"type": "BODY", "text": "Your statement for account {{1}} is ready"}]}
    ),
    "templates/pages/profile.html": "<p>PAN: {{ user.pan_number }}</p>",
    "templates/email/salary_revision.txt": "Your revised CTC is {{ ctc }} from April.",
    "templates/email/account_created.txt": "Your password is {{ password }}",
    "notify.py": (
        "def linked(user):\n"
        '    send_sms(user.phone, f"Your Aadhaar {user.aadhaar_number} is now linked")\n\n\n'
        'PUSH_TEMPLATES = {"lab_ready": "Your report says: {diagnosis}", "hello": "Hi {first_name}"}\n'
    ),
}


def test_private_details_in_message_templates(tmp_path, proposed):
    r, out = run(tmp_path, TEMPLATES)
    got = {e["file"] for e in hits(r, "CODE-SEC-010")}
    assert got == {
        "templates/sms/loan_approved.txt",
        "templates/email/salary_revision.txt",
        "templates/email/account_created.txt",
        "notify.py",
    }
    assert len([e for e in hits(r, "CODE-SEC-010") if e["file"] == "notify.py"]) == 2  # the SMS and the push template
    assert could(r, "CODE-SEC-010") == ["templates/whatsapp/statement.json"]  # numbered placeholders: set elsewhere
    assert out["CODE-SEC-010"] == "Needs Review"
    text = json.dumps(r, default=str)
    assert "{{ pan_number }}" not in text  # names of fields only, never the template text


# ---------------------------------------------------------------- cloud files
MAIN_TF = """provider "aws" {
  region = "us-east-1"
}

resource "aws_sqs_queue" "orders" {
  name                    = "orders"
  sqs_managed_sse_enabled = false
}

resource "aws_sqs_queue" "events" {
  name              = "events"
  kms_master_key_id = "alias/events"
}

resource "aws_sqs_queue" "jobs" {
  name = "jobs"
}

resource "aws_sns_topic" "alerts" {
  name = "alerts"
}

resource "aws_kinesis_stream" "clicks" {
  name            = "clicks"
  shard_count     = 1
  encryption_type = "KMS"
}

resource "google_storage_bucket" "uploads" {
  name     = "acme-uploads"
  location = "US"
}
"""

CFN = """AWSTemplateFormatVersion: "2010-09-09"
Resources:
  SignupQueue:
    Type: AWS::SQS::Queue
    Properties:
      SqsManagedSseEnabled: false
  SignupTopic:
    Type: AWS::SNS::Topic
    Properties:
      TopicName: signups
  SafeTopic:
    Type: AWS::SNS::Topic
    Properties:
      KmsMasterKeyId: alias/aws/sns
"""

SERVERLESS = """service: acme
provider:
  name: aws
  region: eu-west-1
"""


def test_queues_topics_and_streams(tmp_path, proposed):
    r, out = run(tmp_path, {"infra/main.tf": MAIN_TF, "infra/template.yaml": CFN})
    got = {e["what"] for e in hits(r, "CODE-SEC-011")}
    assert got == {"aws_sqs_queue.orders", "aws_sns_topic.alerts", "SignupQueue", "SignupTopic"}
    assert could(r, "CODE-SEC-011") == ["aws_sqs_queue.jobs"]  # encrypted by default since 2022: we cannot tell
    assert out["CODE-SEC-011"] == "Needs Review"


def test_regions_outside_india(tmp_path, proposed):
    r, out = run(tmp_path, {"infra/main.tf": MAIN_TF, "serverless.yml": SERVERLESS})
    got = {e["what"] for e in hits(r, "CODE-XB-001")}
    assert got == {"aws provider: us-east-1", "google_storage_bucket.uploads: US", "provider: eu-west-1"}
    assert out["CODE-XB-001"] == "Needs Review"


def test_regions_in_india_and_unknown_regions(tmp_path, proposed):
    india = (
        'provider "aws" {\n  region = "ap-south-1"\n}\n\n'
        'provider "google" {\n  region = var.region\n}\n\n'
        'variable "region" {\n  default = "asia-south1"\n}\n\n'
        'resource "azurerm_resource_group" "rg" {\n  name     = "acme"\n  location = "centralindia"\n}\n'
    )
    r, out = run(tmp_path, {"infra/india.tf": india})
    assert not hits(r, "CODE-XB-001") and out["CODE-XB-001"] == "Not Tested"
    r2, out2 = run(tmp_path / "b", {"infra/main.tf": 'provider "aws" {\n  region = var.aws_region\n}\n'})
    assert could(r2, "CODE-XB-001") == ["var.aws_region"] and out2["CODE-XB-001"] == "Not Tested"


# ---------------------------------------------------------------- error reports from the browser
JS = {
    "web/sentry.client.js": "Sentry.init({ dsn: process.env.SENTRY_DSN, sendDefaultPii: true });\n",
    "web/replay.js": "Sentry.init({\n  dsn: process.env.SENTRY_DSN,\n  integrations: [Sentry.replayIntegration({ maskAllText: false })],\n});\n",
    "web/safe.js": "Sentry.init({ dsn: process.env.SENTRY_DSN, integrations: [Sentry.replayIntegration()] });\n",
    "web/indirect.js": "import config from './sentry.config';\nSentry.init(config);\n",
    "web/rum.js": "datadogRum.init({ applicationId: 'app', clientToken: 'pub', defaultPrivacyLevel: 'allow' });\n",
    "web/rum-safe.js": "datadogRum.init({ applicationId: 'app', clientToken: 'pub', defaultPrivacyLevel: 'mask-user-input' });\n",
    "web/lr.js": "LogRocket.init('acme/app');\n",
    "web/lr-safe.js": "LogRocket.init('acme/app', { dom: { inputSanitizer: true, textSanitizer: true } });\n",
}


def test_error_reports_from_the_browser(tmp_path, proposed):
    r, out = run(tmp_path, JS)
    got = {e["file"] for e in hits(r, "CODE-TP-003")}
    assert got == {"web/sentry.client.js", "web/replay.js", "web/rum.js", "web/lr.js"}
    assert could(r, "CODE-TP-003") == ["web/indirect.js"]
    assert out["CODE-TP-003"] == "Needs Review"


def test_never_failed_never_passed_and_off_without_the_ids(tmp_path, proposed, monkeypatch):
    r, out = run(tmp_path, {**TEMPLATES, "infra/main.tf": MAIN_TF, **JS})
    assert {out[x] for x in PROPOSED} <= {"Needs Review", "Not Tested"}
    _, empty = run(tmp_path / "e", {"a.py": "x = 1\n"})
    assert {empty[x] for x in PROPOSED} == {"Not Tested"}
    for rid in PROPOSED:
        monkeypatch.delitem(rulepack.load()["rules"], rid)
    r3, _ = run(tmp_path / "off", {**TEMPLATES, "infra/main.tf": MAIN_TF, **JS})
    assert not any(hits(r3, rid) for rid in PROPOSED) and not set(PROPOSED) & set(r3["unproven"])


# ---------------------------------------------------------------- look-alikes for each fix made after the fresh cases
@pytest.mark.parametrize(
    "files,want",
    [
        ({"templates/push/dose.hbs": "Time for your {{ medication }}"}, True),
        ({"templates/sms/listing.txt": "Your phone in {{ product_condition }} condition is listed"}, False),
        ({"templates/email/terms.html": "Read the {{ conditions_url }} before you buy"}, False),
        ({"config/sms_templates.yml": 'kyc: "PAN {pan_number} verified"\n'}, True),
        ({"config/notifications.yaml": 'shipped: "Order {order_id} shipped to {city}"\n'}, False),
        ({"locales/en/sms.yml": 'ask_pan: "Enter your {pan_number}"\n'}, False),
        ({"config/sms.yml": 'otp: "{otp} is your code"\n'}, False),
    ],
)
def test_template_lookalikes(tmp_path, proposed, files, want):
    r, _ = run(tmp_path, files)
    assert bool(hits(r, "CODE-SEC-010")) is want, [e["snippet"] for e in hits(r, "CODE-SEC-010")]
