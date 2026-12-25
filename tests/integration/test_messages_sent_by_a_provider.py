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
