from api.models import Learner


def sign_up(client):
    client.post("/app/learners", json={"full_name": "Learner Two", "email": "learner.two@example.org", "mobile": ""})


def test_nobody_sees_data_without_signing_in(client):
    assert client.get("/app/me/data").status_code == 401


def test_see_correct_and_delete(client, session):
    sign_up(client)
    assert client.patch("/app/me", json={"full_name": "Learner Two B"}).json() == {"updated": True}
    assert client.get("/app/me/data").json()["full_name"] == "Learner Two B"
    assert client.delete("/app/me").json() == {"erased": True}
    assert session.query(Learner).count() == 0
