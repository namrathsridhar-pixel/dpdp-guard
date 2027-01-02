"""Stage C of feat/more-checks: 30 fresh cases, written after the build with names not used while building. Each
expectation is what a careful reviewer would say: "hit" (please check), "quiet" or "could" (could not confirm).
Made-up names, addresses and settings only."""

import copy
import json
from pathlib import Path

import pytest

from dpdp_guard import rulepack
from dpdp_guard.scanners import repo
from dpdp_guard.scanners import website_rules as wr
from dpdp_guard.scanners.website import age_question

CODE_IDS = ("CODE-SEC-010", "CODE-SEC-011", "CODE-XB-001", "CODE-TP-003")
WEB_IDS = ("WEB-CHD-001", "WEB-GRV-002", "WEB-NOT-015", "WEB-SEC-003")
BASE = json.loads((Path(__file__).resolve().parents[1] / "fixtures/website/obs_good.json").read_text(encoding="utf-8"))


@pytest.fixture
def proposed(monkeypatch):
    rules = rulepack.load()["rules"]
    for rid in CODE_IDS + WEB_IDS:
        target = "repo" if rid.startswith("CODE") else "website"
        monkeypatch.setitem(
            rules,
            rid,
            {
                "id": rid,
                "target": target,
                "title": rid,
                "severity": "MINOR",
                "confidence": "Possible",
                "obligations": [],
                "ref": [],
                "rationale": "",
                "remediation": "",
            },
        )


CODE = {
    "sms-dlt-yaml": (
        {
            "config/sms_templates.yaml": 'templates:\n  loan_disbursed: "Rs {amount} credited to A/c {account_number} for loan {loan_id}"\n'
        },
        "CODE-SEC-010",
        "hit",
    ),
    "mjml-first-name": (
        {"emails/welcome.mjml": "<mj-text>Hi {{ first_name }}, welcome aboard!</mj-text>"},
        "CODE-SEC-010",
        "quiet",
    ),
    "push-medicine-condition": (
        {"notifications/reminder.hbs": "Time to take {{ medicine_name }} for your {{ condition }}."},
        "CODE-SEC-010",
        "hit",
    ),
    "mail-card-ending": (
        {"mail/payment_failed.txt": "Your card ending {{ card_last4 }} was declined."},
        "CODE-SEC-010",
        "quiet",
    ),
    "whatsapp-account-in-code": (
        {
            "notify.js": "async function activate(user, phone) {\n  await whatsapp.sendText(phone, `Your account ${user.bankAccountNumber} is now active`);\n}\n"
        },
        "CODE-SEC-010",
        "hit",
    ),
    "email-birthday-dob": (
        {
            "templates/email/birthday.html": "<p>Happy birthday {{ user.first_name }}! Born {{ user.date_of_birth }}.</p>"
        },
        "CODE-SEC-010",
        "hit",
    ),
    "sqs-cfn-json": (
        {
            "stack.json": json.dumps(
                {
                    "AWSTemplateFormatVersion": "2010-09-09",
                    "Resources": {
                        "KycQueue": {"Type": "AWS::SQS::Queue", "Properties": {"SqsManagedSseEnabled": False}}
                    },
                }
            )
        },
        "CODE-SEC-011",
        "hit",
    ),
    "sns-with-kms": (
        {
            "sns.tf": 'resource "aws_sns_topic" "receipts" {\n  name              = "receipts"\n  kms_master_key_id = aws_kms_key.k.arn\n}\n'
        },
        "CODE-SEC-011",
        "quiet",
    ),
    "msk-plaintext": (
        {
            "msk.tf": 'resource "aws_msk_cluster" "events" {\n  cluster_name = "events"\n  encryption_info {\n    encryption_in_transit {\n      client_broker = "PLAINTEXT"\n    }\n  }\n}\n'
        },
        "CODE-SEC-011",
        "hit",
    ),
    "pubsub-topic": (
        {"pubsub.tf": 'resource "google_pubsub_topic" "signups" {\n  name = "signups"\n}\n'},
        "CODE-SEC-011",
        "quiet",
    ),
    "tfvars-region": (
        {"main.tf": 'provider "aws" {\n  region = var.region\n}\n', "prod.tfvars": 'region = "eu-central-1"\n'},
        "CODE-XB-001",
        "hit",
    ),
    "azure-south-india": (
        {"rg.tf": 'resource "azurerm_resource_group" "rg" {\n  name     = "acme"\n  location = "South India"\n}\n'},
        "CODE-XB-001",
        "quiet",
    ),
    "gcs-asia-multi": (
        {"gcs.tf": 'resource "google_storage_bucket" "scans" {\n  name     = "acme-scans"\n  location = "ASIA"\n}\n'},
        "CODE-XB-001",
        "hit",
    ),
    "aws-hyderabad": ({"p.tf": 'provider "aws" {\n  region = "ap-south-2"\n}\n'}, "CODE-XB-001", "quiet"),
    "sentry-next-media": (
        {
            "sentry.client.config.ts": "Sentry.init({\n  dsn: process.env.NEXT_PUBLIC_SENTRY_DSN,\n  replaysSessionSampleRate: 0.1,\n  integrations: [Sentry.replayIntegration({ maskAllText: true, blockAllMedia: false })],\n});\n"
        },
        "CODE-TP-003",
        "hit",
    ),
    "sentry-pii-with-scrubber": (
        {
            "monitor.js": "Sentry.init({ dsn: window.DSN, sendDefaultPii: true, beforeSend(e) { delete e.user; return e; } });\n"
        },
        "CODE-TP-003",
        "hit",
    ),
    "datadog-mask": (
        {
            "rum.ts": "datadogRum.init({ applicationId: 'a', clientToken: 'b', site: 'datadoghq.com', defaultPrivacyLevel: 'mask' });\n"
        },
        "CODE-TP-003",
        "quiet",
    ),
    "sentry-vue-default": (
        {"main.js": "Sentry.init({ app, dsn: import.meta.env.VITE_SENTRY_DSN });\n"},
        "CODE-TP-003",
        "quiet",
    ),
}


@pytest.mark.parametrize("case", sorted(CODE))
def test_fresh_code(case, tmp_path, proposed):
    files, rid, want = CODE[case]
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    r = repo.scan_path(tmp_path)
    hit = [s for s in r["signals"] if s["rule_id"] == rid]
    could = (r["stats"].get("more_checks") or {}).get(rid, {}).get("could_not_confirm", [])
    got = "hit" if hit else "could" if could else "quiet"
    assert got == want, (case, got, [s["evidence"]["snippet"] for s in hit], could)


def ask(name="", label="", required=False):
    return {"name": name, "auto": "", "label": label, "group": "", "required": required}


AGE = {
    "year-of-birth": ([ask("birth_year", "Year of birth")], [], "hit"),
    "age-group-required": ([ask("age_group", "Age group", True)], [], "quiet"),
    "over-18-or-parent": (
        [],
        [
            {
                "label": "I am over 18 or have my parent's permission",
                "kind": "checkbox",
                "checked": False,
                "required": False,
            }
        ],
        "hit",
    ),
    "page-size": ([ask("page_size", "Results per page")], [], "quiet"),
}


@pytest.mark.parametrize("case", sorted(AGE))
def test_fresh_age(case, proposed):
    asks, boxes, want = AGE[case]
    o = copy.deepcopy(BASE)
    page = next(p for p in o["pages"] if p.get("forms"))
    page["forms"][0]["age"] = age_question(asks, boxes, lambda x: None)
    got = wr.evaluate(o)["rules"]["WEB-CHD-001"]["summary"]["outcome"]
    assert got == {"hit": "Needs Review", "quiet": "Not Tested"}[want], (case, got)


def notice(text, contact=""):
    o = copy.deepcopy(BASE)
    o["notice_docs"][0]["text"] = text
    if contact:
        next(p for p in o["pages"] if "contact" in p["url"])["text"] = contact
    return o


INBOX = {
    "hello-dpo": (notice("Data Protection Officer: hello@acme.example"), "hit"),
    "own-privacy-inbox": (notice("For privacy questions write to privacy@acme.example."), "quiet"),
    "hindi-grievance-support": (notice("शिकायत के लिए support@acme.example पर लिखें।"), "hit"),
    "dpo-shared-with-sales": (
        notice("DPO: Ravi Kumar (ravi.kumar@acme.example)", contact="Bulk orders and sales: ravi.kumar@acme.example"),
        "hit",
    ),
}


@pytest.mark.parametrize("case", sorted(INBOX))
def test_fresh_inbox(case, proposed):
    o, want = INBOX[case]
    r = wr.evaluate(o)["rules"]["WEB-GRV-002"]
    assert r["summary"]["outcome"] == {"hit": "Needs Review", "quiet": "Not Tested"}[want], (case, r["instances"])
    assert "ravi" not in json.dumps(r["instances"]).lower()


def scriptless(text_len, chars):
    o = copy.deepcopy(BASE)
    o["notice_docs"][0]["text"] = "We collect your name and phone number to deliver orders. " * (text_len // 57 + 1)
    o["notice_docs"][0]["text"] = o["notice_docs"][0]["text"][:text_len]
    o["notice_docs"][0]["scriptless_chars"] = chars
    return o


NOTICE = {"long-notice-empty": (scriptless(3000, 0), "hit"), "short-notice-empty": (scriptless(300, 0), "hit")}


@pytest.mark.parametrize("case", sorted(NOTICE))
def test_fresh_scriptless(case, proposed):
    o, want = NOTICE[case]
    got = wr.evaluate(o)["rules"]["WEB-NOT-015"]["summary"]["outcome"]
    assert got == {"hit": "Needs Review", "quiet": "Not Tested"}[want], (case, got)


def reporting(tools, hosts=()):
    o = copy.deepcopy(BASE)
    o["pages"][0]["error_reporting"] = tools
    o["journeys"]["before_choice"]["third_party_hosts"] = list(hosts)
    return o


REPORTS = {
    "sentry7-replay-masked": (
        reporting(
            [
                {
                    "tool": "Sentry",
                    "version": "7.120.0",
                    "read": True,
                    "send_default_pii": False,
                    "replay": True,
                    "replay_unmasked": False,
                }
            ]
        ),
        "quiet",
    ),
    "datadog-unreadable": (reporting([{"tool": "Datadog RUM", "read": False, "privacy": None}]), "could"),
    "bugsnag-host-only": (reporting([], hosts=["sessions.bugsnag.com"]), "could"),
}


@pytest.mark.parametrize("case", sorted(REPORTS))
def test_fresh_browser_reports(case, proposed):
    o, want = REPORTS[case]
    r = wr.evaluate(o)["rules"]["WEB-SEC-003"]
    got = (
        "hit"
        if r["summary"]["outcome"] == "Needs Review"
        else "could"
        if "could not" in r["instances"][0]["observed"]
        else "quiet"
    )
    assert got == want, (case, got, r["instances"][0]["observed"])


def test_count():
    assert len(CODE) + len(AGE) + len(INBOX) + len(NOTICE) + len(REPORTS) == 31  # 31 written, all kept
