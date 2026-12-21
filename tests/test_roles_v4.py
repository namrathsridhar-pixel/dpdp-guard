"""RBAC-02: four standard personas; Contributor kept for existing grants and never converted."""

from test_rbac import as_user, env, member  # noqa: F401

from dpdp_guard import auth


def test_engineer_label_keeps_the_existing_id_and_permissions():
    assert auth.ROLES["engineering_manager"] == "Engineer" and auth.EM == "engineering_manager"
    assert auth.ONBOARDING == ["admin", "compliance_manager", "engineering_manager", "viewer"]
    assert auth.can({"roles": ["engineering_manager"], "status": "active"}, "source.manage")


def test_contributor_hidden_from_onboarding_but_existing_members_keep_it(env):
    _, _, storage = env
    admin = member(storage, "asha", [])
    old = member(storage, "carl", ["contributor"])
    html = as_user(env, admin["id"]).get("/admin/users").text
    invite = html[html.index('id="invite"') :]
    assert 'name="role__contributor"' not in invite[: invite.index("</form>")]  # not offered to new members
    assert "Engineer" in html
    assert storage.get_user(old["id"])["roles"] == ["contributor"]  # never converted to Engineer
    assert as_user(env, old["id"]).get("/").status_code == 200
