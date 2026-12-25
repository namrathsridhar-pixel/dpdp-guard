"""A project that sends SMS or e-mail through a cloud provider gives phone numbers or addresses to another company. The
scan said "No personal data was seen going to outside services" when the client was kept in a class (a wrong "Passed",
found on a real public project and repeated here with made-up code)."""

import pytest

from dpdp_guard import engine
from dpdp_guard.scanners import repo

APP = {"app/main.py": "from fastapi import FastAPI\n\napp = FastAPI()\n"}
CLASS = """import boto3


class Sender:
    _client = None

    @classmethod
    def client(cls):
        if cls._client is None:
            cls._client = boto3.client("%s", region_name="ap-south-1")
        return cls._client

    def send(self, message):
        c = self.client()
        for one in message.to:
            c.%s
"""


def outcome(tmp_path, files):
    root = tmp_path / "shop"
    for name, text in (APP | files).items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    r = engine.evaluate({"repo": repo.scan_path(root)}, {"repo": "x"})
    return r["checks"]["CODE-TP-002"], [f for f in r["findings"] if f["rule_id"] == "CODE-TP-002"]


def test_a_phone_number_given_to_a_message_service_is_a_question(tmp_path):
    check, found = outcome(tmp_path, {"app/sms.py": CLASS % ("sns", "publish(PhoneNumber=one, Message=message.text)")})
    assert check["outcome"] == "Needs Review"
    assert [(f["evidence"]["file"], f["evidence"]["line"]) for f in found] == [("app/sms.py", 16)]
    assert found[0]["evidence"]["categories"] == ["PHONE"]


@pytest.mark.parametrize(
    ("service", "call"),
    [
        ("ses", "send_email(Source=SHOP, Destination={'ToAddresses': [one]}, Message=message.body)"),
        ("sesv2", "send_email(FromEmailAddress=SHOP, Destination={'ToAddresses': [one]}, Content=message.body)"),
        ("pinpoint", "send_messages(ApplicationId=APP, MessageRequest=request_for(one))"),
    ],
)
def test_a_message_service_that_cannot_be_followed_is_never_passed(tmp_path, service, call):
    check, _ = outcome(tmp_path, {"app/mail.py": CLASS % (service, call)})
    assert check["outcome"] != "Passed"


@pytest.mark.parametrize(
    "files",
    [
        {"app/files.py": CLASS % ("s3", "upload_file(one, BUCKET, one)")},  # a store of the organisation's own
        {"app/queue.py": "def tell(bus, order):\n    bus.publish(topic='orders', body=order.id)\n"},
        {"tests/test_sms.py": CLASS % ("sns", "publish(PhoneNumber=one, Message=message.text)")},  # only a test
    ],
)
def test_other_code_still_passes(tmp_path, files):
    check, found = outcome(tmp_path, files)
    assert check["outcome"] == "Passed" and not found


def test_a_client_in_a_simple_name_is_asked_about_once(tmp_path):
    code = 'import boto3\n\nsns = boto3.client("sns")\n\n\ndef tell(user):\n    sns.publish(PhoneNumber=user.phone, Message="hi")\n'
    check, found = outcome(tmp_path, {"app/sms.py": code})
    assert check["outcome"] == "Needs Review" and len(found) == 1


def test_a_message_without_a_person_through_a_followed_client_still_passes(tmp_path):
    code = 'import boto3\n\nsns = boto3.client("sns")\n\n\ndef tell(n):\n    sns.publish(TopicArn=TOPIC, Message=f"{n} orders")\n'
    assert outcome(tmp_path, {"app/sms.py": code})[0]["outcome"] == "Passed"


JS = {"src/app.js": "const express = require('express');\nconst app = express();\n"}
JAVA = {"src/main/java/in/demo/App.java": "package in.demo;\n@SpringBootApplication\npublic class App { }\n"}
GO = {"main.go": 'package main\n\nimport "net/http"\n\nfunc main() { http.ListenAndServe(":80", nil) }\n'}
OTHERS = [  # the same thing in other languages, and with another provider
    {
        **JS,
        "src/sms.js": "const AWS = require('aws-sdk');\nclass Sender {\n  constructor() { this.sns = new AWS.SNS(); }\n"
        "  send(to, text) { return this.sns.publish({ PhoneNumber: to, Message: text }).promise(); }\n}\n"
        "module.exports = Sender;\n",
    },
    {
        **JAVA,
        "src/main/java/in/demo/Sms.java": "package in.demo;\nimport software.amazon.awssdk.services.sns.SnsClient;\n"
        "public class Sms {\n  private final SnsClient sns = SnsClient.create();\n  void send(String to, String text) {\n"
        "    sns.publish(PublishRequest.builder().phoneNumber(to).message(text).build());\n  }\n}\n",
    },
    {
        **GO,
        "sms.go": 'package main\n\nimport (\n\t"errors"\n\t"github.com/aws/aws-sdk-go/service/sns"\n)\n\n'
        "type Sender struct{ svc *sns.SNS }\n\nfunc (s *Sender) Send(to string, text string) error {\n"
        "\t_, err := s.svc.Publish(&sns.PublishInput{PhoneNumber: &to, Message: &text})\n\treturn err\n}\n",
    },
    {
        "app/sms.py": "from twilio.rest import Client\n\n\nclass Sender:\n    _c = None\n\n    @classmethod\n"
        "    def client(cls):\n        cls._c = cls._c or Client(SID, TOKEN)\n        return cls._c\n\n"
        "    def send(self, to, text):\n        c = self.client()\n        c.messages.create(to=to, body=text)\n"
    },
]


@pytest.mark.parametrize("files", OTHERS, ids=["javascript", "java", "go", "twilio"])
def test_the_same_in_other_languages_is_never_passed(tmp_path, files):
    check, _ = outcome(tmp_path, files)
    assert check["outcome"] in ("Not Tested", "Needs Review")
    assert "another company" in str(check["evidence"]) or "third-party" in str(check["evidence"])


@pytest.mark.parametrize(
    "files",
    [
        {
            **JS,
            "src/pay.js": "// twilio was used here before\nconst provider = 'twilio';\nmodule.exports = provider;\n",
        },
        {
            **JAVA,
            "src/main/java/in/demo/Up.java": "package in.demo;\nimport software.amazon.awssdk.services.s3.S3Client;\nclass Up {}\n",
        },
        {**GO, "up.go": 'package main\n\nimport "github.com/aws/aws-sdk-go/service/s3"\n\nvar store *s3.S3\n'},
    ],
    ids=["a word", "java store", "go store"],
)
def test_a_word_or_another_service_changes_nothing(tmp_path, files):
    assert outcome(tmp_path, files)[0]["outcome"] == "Passed"
