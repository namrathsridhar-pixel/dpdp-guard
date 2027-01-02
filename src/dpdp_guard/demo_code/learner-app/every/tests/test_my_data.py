from api.models import Learner


def sign_up(client):
    body = {"full_name": "Learner Two", "employee_code": "EMP-0002", "email": "learner.two@example.org", "mobile": ""}
    client.post("/app/learners", json=body)


def test_nobody_sees_data_without_signing_in(client):
    assert client.get("/app/me/data").status_code == 401


def test_see_correct_and_delete(client, session):
    sign_up(client)
    assert client.patch("/app/me", json={"full_name": "Learner Two B"}).json() == {"updated": True}
    mine = client.get("/app/me/data").json()
    assert mine["full_name"] == "Learner Two B" and mine["employee_code"] == "EMP-0002"
    assert client.delete("/app/me").json() == {"erased": True}
    assert session.query(Learner).count() == 0
