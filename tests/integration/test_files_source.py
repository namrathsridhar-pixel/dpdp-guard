"""Files as a source: the form, the upload, the folder list, the job, and what happens to the files afterwards."""

import asyncio
import html
import importlib
import json
import logging
import os
import re
import tempfile

import pytest
from files_helpers import Made, put, text, xlsx
from helpers import as_user, member

ID = re.compile(r'<option value="([0-9a-f]{12})"[^>]*>([^<]+)</option>')


@pytest.fixture
def made():
    return Made(11)


@pytest.fixture
def folder(tmp_path, made):
    """A folder on the owner's list, with one file that is read and two that are not."""
    put(tmp_path / "exports", "customers.csv", text(made.people(40)))
    put(tmp_path / "exports", "notes/letter.pdf", b"%PDF-1.7 made up")
    put(tmp_path / "exports", "notes/photo.png", b"\x89PNG\r\n made up")
    return tmp_path / "exports"


@pytest.fixture
def local(tmp_path, monkeypatch, folder):
    """(client, app module, storage): one owner on their own computer. A job runs at once instead of in the pool."""
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    monkeypatch.setenv("DPDP_RATE_PER_HOUR", "500")
    monkeypatch.setenv("DPDP_FILE_FOLDERS", str(folder))
    from fastapi.testclient import TestClient

    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    monkeypatch.setattr(app_mod.POOL, "submit", lambda job, *a, **k: job(*a, **k))
    yield TestClient(app_mod.app), app_mod, storage
    from dpdp_guard import jobs

    for key in list(jobs._handles):  # an upload whose job never ran in a test
        jobs.discard(key)


def send(c, files=(), **form):
    """Send the form as a browser does, with the files under one name."""
    parts = [("files", (name, content, "application/octet-stream")) for name, content in files]
    data = {"mode": "files", "files_from": "upload", "scan_mode": "standard", **form}
    return c.post("/scan/files", data=data, files=parts or [("files", ("", b""))], follow_redirects=False)


def scan_of(storage, r):
    assert r.status_code == 303, html.unescape(r.text)[:600]
    return storage.get_scan(r.headers["location"].rsplit("/", 1)[-1])


def key_of(c):
    return ID.search(c.get("/systems/new").text)[1]


@pytest.fixture
def kept(monkeypatch):
    """Every file that an upload was held in, to see that it is closed; none may ever move to the disk."""
    seen, real = [], tempfile.SpooledTemporaryFile

    class Watched(real):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            seen.append(self)

        def rollover(self):
            raise AssertionError("an uploaded file was written to the disk")

    import starlette.formparsers

    monkeypatch.setattr(starlette.formparsers, "SpooledTemporaryFile", Watched)
    return seen


def gone(kept) -> bool:
    from dpdp_guard import file_source

    return all(f.closed for f in kept) and file_source.room_taken() == 0


# ---------------------------------------------------------------- the form
def test_the_start_page_offers_files(local, folder):
    c, _, _ = local
    page = c.get("/systems/new").text
    assert 'name="mode" value="files"' in page and 'type="file"' in page and "multiple" in page
    assert ID.search(page)[2] == "exports" and str(folder) not in page  # its name, never its path
    for says in ("Up to 100 MB", ".xlsx", ".csv", "What do the files hold about people?"):
        assert says in html.unescape(page), says
    assert 'data-plan="standard:files-once"' in page and 'data-plan="standard:files"' in page
    assert re.search(r'<div class="asks" data-scope="files"', page)


def test_without_a_list_the_page_says_how_the_owner_makes_one(local, monkeypatch):
    c, _, _ = local
    monkeypatch.setenv("DPDP_FILE_FOLDERS", "")
    page = c.get("/systems/new").text
    assert 'type="file"' in page and "DPDP_FILE_FOLDERS" in page and not ID.search(page)


# ---------------------------------------------------------------- an upload
def test_an_upload_is_scanned_and_nobody_else_sees_it(local, made, kept):
    c, _, storage = local
    book = xlsx({"Staff": [["Name", "PAN"], *([made.name(), made.pan()] for _ in range(20))]})
    row = scan_of(storage, send(c, [("customers.csv", text(made.people(40)).encode()), ("staff.xlsx", book)]))
    assert (row["status"], row["scan_type"], row["source_id"]) == ("done", "public", ""), row["error"]
    assert (
        row["db_label"] == "upload:///customers.csv and 1 more file" and row["label"] == "customers.csv and 1 more file"
    )
    report = row["report"]
    assert report["meta"]["run_state"] == "complete" and report["meta"]["scan_mode"] == "standard"
    files = report["inventory"]["database"]["files"]
    assert {x["file"] for x in files["read"]} == {"customers.csv", "staff.xlsx"}
    assert any(f["rule_id"] == "DB-SEC-001" for f in report["findings"])
    assert len(kept) == 2 and gone(kept)
    assert storage.list_sources() == []  # it cannot be read again, so it is not a source
    assert row["step_log"] == {
        "Looking at the files": "done",
        "Reading the files": "done",
        "Checking the values": "done",
        "Applying DPDP rules": "done",
    }


def test_a_large_file_stays_in_memory(local, made, kept):
    c, _, storage = local
    rows = made.people(40)
    big = text([rows[0], *rows[1:] * 1200]).encode()
    assert len(big) > 2_000_000
    row = scan_of(storage, send(c, [("customers.csv", big)]))
    assert row["report"]["inventory"]["database"]["files"]["read"][0]["rows"] == 48_000 and gone(kept)


def test_the_files_are_gone_after_an_error_in_the_scan(local, made, kept, monkeypatch, caplog):
    from dpdp_guard.scanners import files

    c, _, storage = local
    secret = made.aadhaar()

    def broken(*a, **k):
        raise RuntimeError(f"cannot read {secret}")

    monkeypatch.setattr(files, "scan_files", broken)
    with caplog.at_level(logging.DEBUG):
        row = scan_of(storage, send(c, [("a.csv", f"n\n{secret}\n".encode())]))
    said = json.dumps(row, default=str) + c.get(f"/scan/{row['id']}").text + caplog.text
    assert secret not in said and "RuntimeError" in said and gone(kept) and len(kept) == 1
    assert row["report"]["meta"]["run_state"] == "failed" and row["report"]["score"] is None


def test_the_files_are_gone_when_the_report_cannot_be_made(local, made, kept, monkeypatch):
    c, app_mod, storage = local

    def broken(*a, **k):
        raise RuntimeError("no")

    monkeypatch.setattr(app_mod, "run_scan", broken)
    row = scan_of(storage, send(c, [("a.csv", b"a,b\n1,2\n")]))
    assert row["status"] == "error" and gone(kept)


def test_the_files_are_gone_when_the_scan_cannot_be_queued(local, kept, monkeypatch):
    c, app_mod, storage = local

    def full(*a, **k):
        raise RuntimeError("cannot schedule new futures after shutdown")

    monkeypatch.setattr(app_mod.POOL, "submit", full)
    with pytest.raises(RuntimeError):
        send(c, [("a.csv", b"a,b\n1,2\n")])
    (row,) = storage.list_scans()
    assert row["status"] == "error" and "again" in row["error"] and gone(kept) and kept


def test_the_files_are_gone_when_the_scan_does_not_start_in_time(local, kept, monkeypatch):
    from dpdp_guard import jobs

    c, app_mod, storage = local
    waiting = []
    monkeypatch.setattr(app_mod.POOL, "submit", lambda job, *a, **k: waiting.append(lambda: job(*a, **k)))
    monkeypatch.setattr(jobs, "KEEP_SECONDS", 0)
    r = send(c, [("a.csv", b"a,b\n1,2\n")])
    for _ in range(200):
        if gone(kept):
            break
        import time

        time.sleep(0.01)
    assert gone(kept) and kept
    waiting[0]()
    row = scan_of(storage, r)
    assert row["status"] == "error" and "Upload them again" in row["error"]


def test_the_same_form_twice_is_one_scan(local, kept):
    c, _, storage = local
    a = send(c, [("a.csv", b"a,b\n1,2\n")], idem="same")
    b = send(c, [("a.csv", b"a,b\n1,2\n")], idem="same")
    assert a.headers["location"] == b.headers["location"] and len(storage.list_scans()) == 1
    assert len(kept) == 2 and gone(kept)


@pytest.mark.parametrize(
    "files,form,says",
    [
        ([], {}, "Choose at least one file"),
        ([("a.csv", b"a,b\n1,2\n")], {"scan_mode": "deep"}, "Confirm"),
        ([("a.csv", b"a,b\n1,2\n")], {"scoped": "1"}, "Switch on at least one group"),
        ([("a.csv", b"")], {}, "Every file you chose is empty"),
    ],
)
def test_a_form_that_cannot_run_starts_nothing(local, kept, files, form, says):
    c, _, storage = local
    r = send(c, files, **form)
    assert r.status_code == 400 and says in html.unescape(r.text) and storage.list_scans() == [] and gone(kept)


def test_in_depth_works_for_an_upload_after_the_tick(local, made):
    c, _, storage = local
    row = scan_of(storage, send(c, [("a.csv", text(made.people(30)).encode())], scan_mode="deep", confirm_deep="on"))
    assert row["scan_mode"] == "deep" and row["report"]["stats"]["database"]["mode_values_per_column"] == 1000
    assert storage.locators_get(row["id"])[0] == []  # rows to fix are listed only for a saved source


def test_schema_only_reads_no_value(local, made):
    c, _, storage = local
    row = scan_of(storage, send(c, [("a.csv", text(made.people(30)).encode())], scan_mode="quick"))
    st = row["report"]["stats"]["database"]
    assert st["values_sampled"] == 0 and st["mode_values_per_column"] == 0
    assert "We read only the names of the columns" in c.get(f"/scan/{row['id']}").text


# ---------------------------------------------------------------- too large, too many, too much at once
def test_an_upload_that_says_it_is_too_large_is_refused_unread(local, monkeypatch, kept):
    c, _, storage = local
    monkeypatch.setenv("DPDP_MAX_UPLOAD_MB", "3")
    r = send(c, [("a.csv", b"x" * 5_000_000)])
    assert r.status_code == 413 and "3 MB" in html.unescape(r.text) and kept == []  # not one file was opened
    assert storage.list_scans() == [] and gone(kept)


def in_pieces(app, pieces):
    """Send a form in pieces, as a browser does, without its size: (status, text, bytes that were taken). None in the
    pieces stands for a browser that is closed. The usual test client sends everything at once."""
    pieces, taken, out = iter(pieces), [], []

    async def receive():
        piece = next(pieces, b"")
        if piece is None:
            return {"type": "http.disconnect"}
        taken.append(len(piece))
        return {"type": "http.request", "body": piece, "more_body": bool(piece)}

    async def answer(message):
        out.append(message)

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http"}
    scope |= {"path": "/scan/files", "raw_path": b"/scan/files", "query_string": b"", "root_path": ""}
    scope |= {"client": ("testclient", 5000), "server": ("testserver", 80)}
    scope["headers"] = [(b"host", b"testserver"), (b"content-type", b"multipart/form-data; boundary=b")]
    asyncio.run(app(scope, receive, answer))
    text = b"".join(m.get("body", b"") for m in out if m["type"] == "http.response.body").decode()
    return next((m["status"] for m in out if m["type"] == "http.response.start"), 0), html.unescape(text), sum(taken)


FIRST = b'--b\r\nContent-Disposition: form-data; name="files"; filename="a.csv"\r\n\r\n'


def test_an_upload_that_does_not_say_its_size_is_stopped_at_the_limit(local, monkeypatch, kept):
    _, app_mod, storage = local
    monkeypatch.setenv("DPDP_MAX_UPLOAD_MB", "3")
    status, says, taken = in_pieces(app_mod.app, [FIRST, *[b"x" * 100_000] * 200, b"\r\n--b--\r\n"])
    assert status == 413 and "3 MB" in says and taken < 5_000_000  # 20 MB were ready to be sent
    assert kept and gone(kept) and storage.list_scans() == []


def test_an_upload_that_is_cut_off_leaves_nothing(local, kept):
    _, app_mod, storage = local
    in_pieces(app_mod.app, [FIRST, b"name,phone\r\n" * 1000, None])
    assert kept and gone(kept) and storage.list_scans() == []


def test_an_upload_that_arrives_in_pieces_is_scanned(local, made, kept):
    _, app_mod, storage = local
    body = text(made.people(40)).encode()
    pieces = [FIRST, *(body[n : n + 700] for n in range(0, len(body), 700)), b"\r\n--b--\r\n"]
    status, _, _ = in_pieces(app_mod.app, pieces)
    (row,) = storage.list_scans()
    assert status == 303 and row["status"] == "done" and gone(kept)


def test_the_files_together_may_not_pass_the_limit(local, monkeypatch, kept):
    c, _, _ = local
    monkeypatch.setenv("DPDP_MAX_UPLOAD_MB", "3")
    r = send(c, [(f"{n}.csv", b"x" * 1_600_000) for n in range(2)])
    assert r.status_code == 413 and gone(kept)


def test_too_many_files_are_refused(local, monkeypatch, kept):
    from dpdp_guard import file_source

    c, _, _ = local
    monkeypatch.setattr(file_source, "UPLOAD_FILES", 3)
    r = send(c, [(f"{n}.csv", b"a,b\n1,2\n") for n in range(4)])
    assert r.status_code == 400 and "3 files" in html.unescape(r.text) and gone(kept)


@pytest.mark.parametrize("form", [{}, {"files_from": "folder"}])
def test_another_website_cannot_start_a_scan_of_files(local, kept, form):
    """A page of another site, open in the same browser, sends the form: nothing is read and nothing is started."""
    c, _, storage = local
    form = {"mode": "files", "scan_mode": "standard", **form, **({"folder": key_of(c)} if form else {})}
    r = c.post(
        "/scan/files",
        data=form,
        files=[("files", ("a.csv", b"name\nAsha\n"))],
        headers={"sec-fetch-site": "cross-site", "origin": "https://cats.example"},
        follow_redirects=False,
    )
    assert r.status_code == 403 and "another website" in r.text
    assert not kept and not storage.list_scans()


def test_uploads_that_wait_do_not_fill_the_memory(local, monkeypatch, kept):
    c, app_mod, _ = local
    monkeypatch.setenv("DPDP_MAX_UPLOAD_MB", "400")
    monkeypatch.setattr("dpdp_guard.file_source.ROOM", 3_000_000)
    monkeypatch.setattr(app_mod.POOL, "submit", lambda *a, **k: None)  # nothing starts
    assert send(c, [("a.csv", b"a,b\n" + b"1,2\n" * 400_000)]).status_code == 303
    r = send(c, [("b.csv", b"a,b\n" + b"1,2\n" * 400_000)])
    assert r.status_code == 503 and "few minutes" in html.unescape(r.text)


@pytest.mark.parametrize(
    "content,kind", [(b"junk", "multipart/form-data; boundary=b"), (b"a=1", "text/plain"), (b"", "")]
)
def test_a_body_that_is_no_form_is_refused_in_words(local, kept, content, kind):
    c, _, storage = local
    r = c.post("/scan/files", content=content, headers={"content-type": kind})
    assert r.status_code == 400 and "again" in html.unescape(r.text) and storage.list_scans() == [] and gone(kept)


def test_only_people_who_may_choose_a_database_may_send_files(env, kept):
    c, _, storage = env
    member(storage, "owner", ["admin"])  # the first person who signs in is the owner, whatever their role says
    for role, code in (
        ("viewer", 403),
        ("contributor", 403),
        ("compliance_manager", 403),
        ("engineering_manager", 400),
    ):
        who = as_user(env, member(storage, role[:5], [role])["id"])
        assert send(who).status_code == code, role
        shown = 'name="mode" value="files"' in who.get("/systems/new").text
        assert shown == (code == 400), role
    assert send(c(env[1])).status_code == 401
    assert gone(kept)


# ---------------------------------------------------------------- a folder
def test_a_folder_from_the_list_is_read_once(local, kept):
    c, _, storage = local
    row = scan_of(storage, send(c, files_from="folder", folder=key_of(c)))
    assert (row["status"], row["scan_type"], row["label"]) == ("done", "public", "exports") and not row["source_id"]
    files = row["report"]["inventory"]["database"]["files"]
    assert [x["file"] for x in files["read"]] == ["customers.csv"]
    assert {x["kind"]: x["number"] for x in files["not_read"]} == {"PDF documents": 1, "Photos and pictures": 1}
    # it can be scanned again: the folder is still there
    again = c.post(f"/scan/{row['id']}/rescan", follow_redirects=False)
    assert scan_of(storage, again)["parent_id"] == row["id"]


def test_a_folder_of_our_organisation_is_saved_and_compared(local):
    c, _, storage = local
    form = {"files_from": "folder", "folder": key_of(c), "scan_type": "org", "source_name": "Monthly exports"}
    row = scan_of(storage, send(c, **form))
    (src,) = storage.list_sources()
    assert (src["kind"], src["name"], src["target"]) == ("files", "Monthly exports", "files:///exports")
    assert row["source_id"] == src["id"] and (row["scan_type"] or "org") == "org" and row["status"] == "done"
    assert row["report"]["register_checks"]
    r = send(c, **{**form, "source_name": "Again"})
    assert r.status_code == 400 and "already saved as 'Monthly exports'" in html.unescape(r.text)
    assert len(storage.list_sources()) == 1
    run = c.post(f"/sources/{src['id']}/run", data={"scan_mode": "deep", "confirm_deep": "on"}, follow_redirects=False)
    row = scan_of(storage, run)
    assert row["status"] == "done" and not (row["report"]["comparison"] or {}).get("comparable")  # another mode
    assert storage.locators_get(row["id"])[0]  # In-depth of a saved source lists the rows to fix


@pytest.mark.parametrize("chosen", ["", "/etc", "..", "exports", "0" * 12])
def test_no_other_folder_is_ever_read(local, tmp_path, chosen):
    c, _, storage = local
    r = send(c, files_from="folder", folder=chosen or str(tmp_path / "exports"))
    assert r.status_code == 400 and "Choose a folder from the list" in html.unescape(r.text)
    assert storage.list_scans() == [] and str(tmp_path) not in r.text


def test_a_folder_that_left_the_list_is_not_read_any_more(local, monkeypatch):
    c, app_mod, storage = local
    scan_of(storage, send(c, files_from="folder", folder=key_of(c), scan_type="org"))
    (src,) = storage.list_sources()
    once = scan_of(storage, send(c, files_from="folder", folder=key_of(c)))
    waiting = []
    monkeypatch.setattr(app_mod.POOL, "submit", lambda job, *a, **k: waiting.append(lambda: job(*a, **k)))
    r = c.post(f"/sources/{src['id']}/run", follow_redirects=False)
    monkeypatch.setenv("DPDP_FILE_FOLDERS", "")
    waiting[0]()  # it left the list while the scan was waiting
    row = scan_of(storage, r)
    assert row["status"] == "error" and "not on the list" in row["error"]
    assert c.post(f"/scan/{once['id']}/rescan", follow_redirects=False).status_code == 409


def test_a_folder_that_cannot_be_opened_is_a_failed_scan_and_no_pass(local, folder, monkeypatch):
    c, _, storage = local
    key = key_of(c)
    folder.rename(folder.with_name("moved"))
    r = send(c, files_from="folder", folder=key)
    assert r.status_code == 400 and "cannot be opened" in html.unescape(r.text) and str(folder) not in r.text


def test_an_upload_cannot_be_run_again_and_the_app_says_what_to_do(local, kept):
    c, _, storage = local
    row = scan_of(storage, send(c, [("a.csv", b"a,b\n1,2\n")]))
    r = c.post(f"/scan/{row['id']}/rescan", follow_redirects=False)
    assert r.status_code == 409 and "Upload them again" in r.json()["detail"]
    for page in (c.get("/systems/new").text, c.get(f"/scan/{row['id']}").text, c.get("/history").text):
        assert f"/scan/{row['id']}/rescan" not in page


def test_two_uploads_with_the_same_name_are_never_compared(local, made):
    c, _, storage = local
    rows = made.people(40)
    scan_of(storage, send(c, [("customers.csv", text(rows).encode())]))
    clean = text([["City", "Joined On"], *([r[3], r[4]] for r in rows[1:])]).encode()
    row = scan_of(storage, send(c, [("customers.csv", clean)]))
    assert not (row["report"]["comparison"] or {}).get("previous_id")
    from dpdp_guard import record

    said = c.get("/history", params={"view": "gaps"}).text
    assert record.STATUS["fixed"] not in re.sub(r"<select.*?</select>", "", said, flags=re.S)


# ---------------------------------------------------------------- saved sources
def test_a_folder_is_added_edited_and_run_in_data_sources(local, folder, tmp_path, monkeypatch):
    c, _, storage = local
    page = c.get("/systems").text
    assert '<option value="files"' in page and str(tmp_path) not in page
    r = c.post("/sources", data={"kind": "files", "name": "Exports", "folder": "/etc"}, follow_redirects=False)
    assert r.status_code == 400 and "Choose a folder from the list" in html.unescape(r.text)
    key = key_of(c)
    r = c.post("/sources", data={"kind": "files", "name": "Exports", "folder": key}, follow_redirects=False)
    assert r.status_code == 303
    page = html.unescape(c.get(r.headers["location"]).text)
    assert "Exports" in page and "exports" in page and str(tmp_path) not in page
    assert "Test connection" not in page and "Consent links" not in page
    (src,) = storage.list_sources()
    assert src["settings"]["folder"] == key and str(folder) not in json.dumps(src)
    r = c.post(f"/sources/{src['id']}/edit", data={"name": "Exports 2", "folder": key}, follow_redirects=False)
    assert storage.get_source(src["id"])["name"] == "Exports 2" and "error" not in r.headers["location"]
    assert scan_of(storage, c.post(f"/sources/{src['id']}/run", follow_redirects=False))["status"] == "done"
    assert "Run" in c.get("/systems").text
    assert c.post(f"/sources/{src['id']}/test").status_code == 400


def test_the_answers_about_a_folder_are_kept_for_its_next_scan(local, folder, made):
    c, _, storage = local
    put(folder, "things.csv", text([["ref", "holder_code"], *([str(n), f"ZX-{n}-Q"] for n in range(30))]))
    row = scan_of(storage, send(c, files_from="folder", folder=key_of(c), scan_type="org"))
    data = {"kind": "table", "table": "things", "answer": "not"}
    r = c.post(f"/scan/{row['id']}/columns/answer", data=data, headers={"accept": "application/json"})
    assert r.status_code == 200, r.text
    assert "database" not in r.json()["used_from"]
    assert storage.column_answers(row["source_id"])


# ---------------------------------------------------------------- no name and no value
def test_no_name_of_a_person_and_no_path_is_kept_or_shown(local, tmp_path, made, caplog):
    c, _, storage = local
    name, number = made.name(), made.phone()
    with caplog.at_level(logging.DEBUG):
        row = scan_of(storage, send(c, [(f"{name} {number}.csv", text(made.people(30)).encode())]))
        pages = [
            c.get(u).text for u in ("/", "/history", f"/scan/{row['id']}", "/history.csv", f"/scan/{row['id']}/status")
        ]
    everything = "\n".join([*pages, *storage.db().iterdump(), caplog.text])
    for v in [*made.values, name.split()[0] + " " + name.split()[1], str(tmp_path)]:
        assert v not in everything, "a name or a value came out"
    audit = [a for a in storage.audit_log(50) if a["action"] == "scan.start"]
    assert audit and "1 uploaded file" in json.dumps(audit)


def test_the_history_and_its_filter_know_files(local):
    c, _, storage = local
    row = scan_of(storage, send(c, files_from="folder", folder=key_of(c), scan_type="org"))
    page = c.get("/history", params={"kind": "files"}).text
    assert f"/scan/{row['id']}" in page and "Files" in page
    assert f"/scan/{row['id']}" not in c.get("/history", params={"kind": "database"}).text
    csv = c.get("/history.csv").text
    assert "Files" in csv and "exports" in csv and "files:///" not in csv
    assert os.sep + "exports" not in csv
