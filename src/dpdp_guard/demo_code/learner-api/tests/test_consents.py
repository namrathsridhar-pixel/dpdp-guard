import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from learner_api import sign_in
from learner_api.database import Base, get_session
from learner_api.main import app
from learner_api.models import ConsentRecord, Learner


@pytest.fixture
def session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(engine)()
    session.add(Learner(id=1, full_name="Learner One", email="learner.one@example.org"))
    session.commit()
    yield session
    session.close()


@pytest.fixture
def client(session, monkeypatch):
    sent = []
    monkeypatch.setattr(sign_in, "send_code", lambda to, code: sent.append(code))
    app.dependency_overrides[get_session] = lambda: session
    client = TestClient(app, base_url="https://testserver")
    client.post("/api/sign-in", json={"email": "learner.one@example.org"})
    assert client.post("/api/sign-in/code", json={"code": sent[0]}).json() == {"signed_in": True}
    yield client
    app.dependency_overrides.clear()


def test_a_consent_is_recorded_and_taken_back(client, session):
    assert client.post("/api/consents", json={"purpose": "recommendations"}).status_code == 201
    assert [row["purpose"] for row in client.get("/api/consents").json()] == ["recommendations"]
    client.post("/api/consents/withdraw", json={"purpose": "recommendations"})
    assert client.get("/api/consents").json() == []
    record = session.query(ConsentRecord).one()
    assert record.notice_version and record.given_at <= record.withdrawn_at


def test_nobody_reads_consents_without_signing_in(client):
    client.cookies.clear()
    assert client.get("/api/consents").status_code == 401


def test_an_address_without_an_account_gets_the_same_answer(client):
    assert client.post("/api/sign-in", json={"email": "nobody@example.org"}).json() == {"sent": True}
