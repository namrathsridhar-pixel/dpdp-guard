"""Daily and weekly rescans with one user and no sign-in: they start as the owner of this installation, and the source page
says when one was skipped. With sign-in nothing changes: the person who set the schedule must still have access."""

import importlib

import pytest
from fastapi.testclient import TestClient


def _app(tmp_path, monkeypatch, **settings):
    for k, v in {"DPDP_DB": str(tmp_path / "t.db"), "DPDP_SCHEDULER": "0", **settings}.items():
        monkeypatch.setenv(k, v)
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    return TestClient(app_mod.app), storage, app_mod


@pytest.fixture
def alone(tmp_path, monkeypatch):
    monkeypatch.delenv("DPDP_SINGLE_USER", raising=False)
    monkeypatch.setattr("dpdp_guard.schedule.start", lambda launch: None)  # the tests call tick() themselves
    yield _app(tmp_path, monkeypatch, DPDP_SCHEDULES="1")
    monkeypatch.undo()
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)


def _daily(c, storage):
    sid = storage.save_source(None, "website", "Shop", "https://shop.example", {}, "Administrator")
    assert c.post(f"/sources/{sid}/meta", data={"every": "daily"}, follow_redirects=False).status_code == 303
    return sid


def test_a_due_rescan_starts_with_one_user_and_no_sign_in(alone):
    from dpdp_guard import schedule

    c, storage, _ = alone
    sid, asked = _daily(c, storage), []

    def launch(user, sources, **kw):
        asked.append((user, [s["id"] for s in sources], kw))
        return ["scan1"]

    due = float(storage.get_source(sid)["next_at"]) + 1
    assert schedule.tick(launch, now=due) == ["scan1"]
    user, sources, kw = asked[0]
    assert sources == [sid] and kw["kind"] == "scheduled" and user["name"] == "Administrator"
    assert schedule.tick(launch, now=due) == []  # once for each slot


def test_a_refused_rescan_is_said_on_the_source_page(alone):
    from dpdp_guard import schedule

    c, storage, app_mod = alone
    sid = _daily(c, storage)

    def launch(user, sources, **kw):
        raise app_mod.RunRefused("Shop is disabled. Ask an Admin or Engineer.", 409)

    schedule.tick(launch, now=float(storage.get_source(sid)["next_at"]) + 1)
    html = c.get(f"/sources/{sid}").text
    assert "did not start" in html and "Shop is disabled" in html


def test_the_choice_does_not_look_active_while_scheduling_is_off(tmp_path, monkeypatch):
    c, storage, _ = _app(tmp_path, monkeypatch, DPDP_SCHEDULES="0")
    sid = storage.save_source(None, "website", "Shop", "https://shop.example", {}, "Administrator")
    html = c.get(f"/sources/{sid}").text
    tag = html[html.rindex("<select", 0, html.index('id="every"')) :].split(">")[0]
    assert " disabled" in tag, tag


def test_with_sign_in_a_person_without_access_starts_nothing(env):
    from dpdp_guard import schedule

    _, _, storage = env
    sid = storage.save_source(None, "website", "Shop", "https://shop.example", {}, "Asha")
    storage.source_meta(sid, "Asha", every="daily", next_at="1", schedule_uid="")
    assert schedule.tick(lambda *a, **k: ["x"], now=2) == []


def test_an_unexpected_error_is_said_without_its_text(alone):
    """An error of a library can carry an address with a password. The page gives only its kind."""
    from dpdp_guard import schedule

    c, storage, _ = alone
    sid = _daily(c, storage)

    def launch(user, sources, **kw):
        raise OSError("postgres://app:made-up-secret@db.example/shop")

    schedule.tick(launch, now=float(storage.get_source(sid)["next_at"]) + 1)
    html = c.get(f"/sources/{sid}").text
    assert "did not start" in html and "OSError" in html and "made-up-secret" not in html
    assert not any("made-up-secret" in str(a) for a in storage.audit_log())


def test_the_note_goes_away_when_a_rescan_starts_again(alone):
    from dpdp_guard import schedule

    c, storage, app_mod = alone
    sid = _daily(c, storage)

    def refuse(user, sources, **kw):
        raise app_mod.RunRefused("Shop is disabled. Ask an Admin or Engineer.", 409)

    schedule.tick(refuse, now=float(storage.get_source(sid)["next_at"]) + 1)
    assert "did not start" in c.get(f"/sources/{sid}").text
    assert schedule.tick(lambda *a, **k: ["scan2"], now=float(storage.get_source(sid)["next_at"]) + 1) == ["scan2"]
    assert "did not start" not in c.get(f"/sources/{sid}").text


def test_saving_the_owner_while_scheduling_is_off_keeps_the_choice(tmp_path, monkeypatch):
    c, storage, _ = _app(tmp_path, monkeypatch, DPDP_SCHEDULES="0")
    sid = storage.save_source(None, "website", "Shop", "https://shop.example", {}, "Administrator")
    storage.source_meta(sid, "Administrator", every="weekly", next_at="99")
    c.post(f"/sources/{sid}/meta", data={"owner_name": "Asha"}, follow_redirects=False)
    s = storage.get_source(sid)
    assert (s["owner_name"], s["every"], s["next_at"]) == ("Asha", "weekly", "99")
    assert "the saved choice (weekly) does not run" in c.get(f"/sources/{sid}").text


def test_with_sign_in_the_page_says_that_the_person_has_no_access(env):
    from dpdp_guard import schedule

    c, _, storage = env
    sid = storage.save_source(None, "website", "Shop", "https://shop.example", {}, "Asha")
    storage.source_meta(sid, "Asha", every="daily", next_at="1", schedule_uid="gone")
    assert schedule.tick(lambda *a, **k: ["x"], now=2) == []
    assert "no longer has access" in storage.get_source(sid)["schedule_note"]
