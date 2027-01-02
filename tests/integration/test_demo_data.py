"""The data register and the policies start empty. "Load demo data" fills them with the records of the demo company after
a question, never replaces what is already saved without a second one, and saving keeps the audit log and the history."""

from helpers import as_user, member, older

from dpdp_guard import activities, demo_data, notices, policy, topics, vendors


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
    assert r.status_code == 303 and "demo_added=14&demo_kept=0" in r.headers["location"]  # activities, vendors, notices
    assert len(activities.every()) == 6 and len(vendors.every()) == 6 and len(notices.every()) == 2
    assert "14 entries loaded." in c.get(r.headers["location"]).text
    r = c.post("/policy/demo", follow_redirects=False)
    assert "demo_added=6&demo_kept=0" in r.headers["location"]  # the profile and five topics
    assert "6 topics loaded." in c.get(r.headers["location"]).text
    prof = storage.policy_get()
    assert len(prof["processors"]) == 6 and prof["contacts"]["dpo_name"] == "Priya Menon"
    assert any("Sahayo Helpdesk: No contract" in str(x["evidence"]) for x in policy.checks(prof))  # run on the demo
    actions = [a["action"] for a in storage.audit_log()]
    assert {"register.demo_data", "policy.demo_data", "activity.add", "vendor.add", "notice.add"} <= set(actions)

    # Save after loading persists, and the policy keeps the previous version
    form = {"contact_name": "Asha Rao", "contact_email": "dpo@academy.example"}
    form["seen"] = topics.every()["requests"]["mark"]  # what the person saw on the page
    c.post("/records/policies/requests", data=form)
    assert storage.policy_get()["contacts"]["dpo_name"] == "Asha Rao"
    assert "Asha Rao" in c.get("/records/policies?topic=requests").text.split('id="history"')[1]


def test_load_demo_data_never_overwrites_without_asking(env):
    _, _, storage = env
    member(storage, "owner", [])  # the first sign-in is the admin
    cm = member(storage, "cm", ["compliance_manager"])
    c = as_user(env, cm["id"])
    c.post(
        "/register",
        data={"category": "EMAIL", "purpose": "Our own purpose", "basis": "Consent (s.6)", "retention": "2 years"},
    )
    vendors.save({**vendors.named("Dakvani Mail"), "country": "Nepal"}, "cm")  # the same name as one of the demo
    older("contacts", dpo_name="Our DPO", dpo_email="dpo@ours.example")
    r = c.post("/register/demo", follow_redirects=False)
    assert "demo_added=13&demo_kept=1" in r.headers["location"]
    assert "Our own purpose" in {x["purpose"] for x in storage.register_rows()}
    assert {v["name"]: v["country"] for v in vendors.every()}["Dakvani Mail"] == "Nepal"
    html = c.get(r.headers["location"]).text
    assert "1 already existed and was kept." in html and 'name="replace"' not in html  # nothing has to make way here
    r = c.post("/policy/demo", follow_redirects=False)
    assert "demo_added=5&demo_kept=1" in r.headers["location"]
    html = c.get(r.headers["location"]).text
    assert 'name="replace" value="1"' in html  # the second question
    assert storage.policy_get()["contacts"]["dpo_name"] == "Our DPO"

    # only an explicit, confirmed replace changes them; the older answers are still there and come back
    c.post("/policy/demo", data={"replace": "1"})
    assert storage.policy_get()["contacts"]["dpo_name"] == "Priya Menon"
    demo_data.remove("cm", what="policy")
    assert storage.policy_get()["contacts"]["dpo_name"] == "Our DPO"


def test_only_editors_can_load_demo_data(env):
    _, _, storage = env
    member(storage, "owner", [])
    viewer = member(storage, "v", ["viewer"])
    v = as_user(env, viewer["id"])
    assert v.post("/register/demo", follow_redirects=False).status_code == 403
    assert v.post("/policy/demo", follow_redirects=False).status_code == 403
    assert storage.register_rows() == [] and set(storage.policy_get()) == {"_meta"}
    assert "Load demo data" not in v.get("/records/register").text
