"""v3 §2.8: the data register and policy profile start empty. "Load demo data" fills the Academy values after a
confirm dialog, never replaces what is already saved without a second confirmation, and saving keeps the audit log
and the policy version history."""

from helpers import as_user, member, older

from dpdp_guard import demo, policy


def test_pages_start_empty_and_offer_load_demo_data(env, monkeypatch):
    monkeypatch.setenv("DPDP_DEMO_SITE", "1")  # the button is there only where the demo is switched on
    _, _, storage = env
    member(storage, "owner", [])  # the first sign-in is the admin
    cm = member(storage, "cm", ["compliance_manager"])
    c = as_user(env, cm["id"])
    assert storage.register_rows() == [] and set(storage.policy_get()) == {"_meta"}
    for page, action in (("/register", "/register/demo"), ("/policy", "/policy/demo")):
        html = c.get(page).text
        assert "Load demo data" in html and f'action="{action}"' in html
        assert "data-confirm=" in html and "confirm(b.dataset.confirm)" in html  # asks before filling


def test_load_demo_data_fills_and_save_persists(env):
    _, _, storage = env
    member(storage, "owner", [])  # the first sign-in is the admin
    cm = member(storage, "cm", ["compliance_manager"])
    c = as_user(env, cm["id"])
    r = c.post("/register/demo", follow_redirects=False)
    assert r.status_code == 303 and "demo_added=12&demo_kept=0" in r.headers["location"]
    assert {x["category"] for x in storage.register_rows()} == {x["category"] for x in demo.demo_register_rows()}
    assert "12 entries loaded." in c.get(r.headers["location"]).text
    r = c.post("/policy/demo", follow_redirects=False)
    assert "demo_added=12&demo_kept=0" in r.headers["location"]  # the profile and every topic
    prof = storage.policy_get()
    assert len(prof["processors"]) == 6 and prof["contacts"]["dpo_name"] == "Priya Menon"
    assert any(
        "HelpDesk Cloud: No contract" in str(x["evidence"]) for x in policy.checks(prof)
    )  # run on the demo values
    actions = [a["action"] for a in storage.audit_log()]
    assert "register.demo_data" in actions and "policy.demo_data" in actions and "policy.save" in actions

    # Save after loading persists, and the policy keeps the previous version
    c.post("/records/policies/requests", data={"contact_name": "Asha Rao", "contact_email": "dpo@academy.example"})
    assert storage.policy_get()["contacts"]["dpo_name"] == "Asha Rao"
    assert "Asha Rao" in c.get("/records/policies?topic=requests").text.split('id="history"')[1]
    c.post(
        "/register",
        data={
            **{"category": "EMAIL", "purpose": "Sign-in only", "basis": "Consent (s.6)", "retention": "1 year"},
            "rid": next(x["id"] for x in storage.register_rows() if x["category"] == "EMAIL"),
        },
    )
    rows = {x["category"]: x for x in storage.register_rows()}
    assert rows["EMAIL"]["purpose"] == "Sign-in only" and len(rows) == 12  # updated in place, not duplicated


def test_load_demo_data_never_overwrites_without_asking(env):
    _, _, storage = env
    member(storage, "owner", [])  # the first sign-in is the admin
    cm = member(storage, "cm", ["compliance_manager"])
    c = as_user(env, cm["id"])
    c.post(
        "/register",
        data={"category": "EMAIL", "purpose": "Our own purpose", "basis": "Consent (s.6)", "retention": "2 years"},
    )
    older("contacts", dpo_name="Our DPO", dpo_email="dpo@ours.example")
    r = c.post("/register/demo", follow_redirects=False)
    assert "demo_added=11&demo_kept=1" in r.headers["location"]
    assert {x["category"]: x for x in storage.register_rows()}["EMAIL"]["purpose"] == "Our own purpose"
    html = c.get(r.headers["location"]).text
    assert "1 already existed and was kept." in html and 'name="replace" value="1"' in html  # the second question
    r = c.post("/policy/demo", follow_redirects=False)
    assert "demo_added=11&demo_kept=1" in r.headers["location"]
    assert storage.policy_get()["contacts"]["dpo_name"] == "Our DPO"

    # only an explicit, confirmed replace changes them; the policy history keeps the earlier version
    c.post("/register/demo", data={"replace": "1"})
    assert {x["category"]: x for x in storage.register_rows()}["EMAIL"]["purpose"].startswith("Course updates")
    assert len(storage.register_rows()) == 12
    c.post("/policy/demo", data={"replace": "1"})
    assert storage.policy_get()["contacts"]["dpo_name"] == "Priya Menon"
    assert any(h["section"] == "contacts" and h["updated_by"] for h in storage.policy_history())


def test_only_editors_can_load_demo_data(env):
    _, _, storage = env
    member(storage, "owner", [])
    viewer = member(storage, "v", ["viewer"])
    v = as_user(env, viewer["id"])
    assert v.post("/register/demo", follow_redirects=False).status_code == 403
    assert v.post("/policy/demo", follow_redirects=False).status_code == 403
    assert storage.register_rows() == [] and set(storage.policy_get()) == {"_meta"}
    assert "Load demo data" not in v.get("/records/register").text
