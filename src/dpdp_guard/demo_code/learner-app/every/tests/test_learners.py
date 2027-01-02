LEARNER = {
    "full_name": "Learner One",
    "employee_code": "EMP-0001",
    "email": "learner.one@example.org",
    "mobile": "00000 00000",
}


def test_everybody_sees_the_courses(client):
    assert [course["title"] for course in client.get("/app/courses").json()] == ["Digital governance", "Procurement"]
    assert client.get("/app/courses/cooking").status_code == 404


def test_register_enrol_and_pay(client):
    assert client.post("/app/learners", json=LEARNER).status_code == 201
    free = client.post("/app/enrolments", json={"course": "governance"}).json()
    paid = client.post("/app/enrolments", json={"course": "procurement"}).json()
    assert free["pay_at"] is None and "amount=150000" in paid["pay_at"]
    assert [row["state"] for row in client.get("/app/enrolments").json()] == ["enrolled", "waiting for payment"]


def test_one_account_for_one_email(client):
    client.post("/app/learners", json=LEARNER)
    assert client.post("/app/learners", json=LEARNER).status_code == 409
