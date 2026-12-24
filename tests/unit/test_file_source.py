"""Files as a source in the app: which folders may be scanned, how much may be uploaded, and the files of an upload.
Only uploads and the folders that the owner named, never a path from the browser."""

import io
import os
import time

import pytest

from dpdp_guard import file_source, jobs, modes


@pytest.fixture
def two(tmp_path, monkeypatch):
    """Two folders on the owner's list, beside entries that are no use: a missing one, a file, a short path, a disk."""
    for name in ("exports", "HR Asha Verma 9812345678"):
        (tmp_path / name).mkdir()
    (tmp_path / "one.csv").write_text("a,b\n1,2\n")
    listed = [tmp_path / "exports", tmp_path / "HR Asha Verma 9812345678", tmp_path / "gone", tmp_path / "one.csv"]
    monkeypatch.setenv(
        "DPDP_FILE_FOLDERS", os.pathsep.join([*map(str, listed), "exports", os.path.abspath(os.sep), ""])
    )
    return tmp_path


def test_only_the_folders_on_the_owners_list(two, monkeypatch):
    found = file_source.folders()
    assert [f["path"] for f in found] == [
        os.path.realpath(x) for x in (two / "exports", two / "HR Asha Verma 9812345678")
    ]
    first = found[0]
    assert file_source.folder(first["id"]) == first
    for other in ("", None, str(two / "exports"), "exports", "../exports", first["id"] + "x", "0" * 12):
        assert file_source.folder(other) is None, other
    monkeypatch.setenv("DPDP_FILE_FOLDERS", "")
    assert file_source.folders() == [] and file_source.folder(first["id"]) is None


def test_the_key_and_the_name_of_a_folder_say_nothing_about_a_path_or_a_person(two):
    for f in file_source.folders():
        assert str(two) not in f["id"] + f["name"] and f["id"].isalnum()
        assert not any(x in f["name"] for x in ("Asha", "Verma", "9812345678"))
    assert file_source.folders()[0]["name"] == "exports"


def test_the_key_stays_when_the_list_changes(two, monkeypatch):
    kept = {f["path"]: f["id"] for f in file_source.folders()}
    monkeypatch.setenv("DPDP_FILE_FOLDERS", str(two / "HR Asha Verma 9812345678"))
    (only,) = file_source.folders()
    assert kept[only["path"]] == only["id"]


def test_two_folders_with_the_same_name_are_told_apart(tmp_path, monkeypatch):
    for parent in ("sales", "support"):
        (tmp_path / parent / "exports").mkdir(parents=True)
    listed = [str(tmp_path / x / "exports") for x in ("sales", "support")]
    monkeypatch.setenv("DPDP_FILE_FOLDERS", os.pathsep.join([*listed, listed[0]]))
    assert [f["name"] for f in file_source.folders()] == ["sales/exports", "support/exports"]


@pytest.mark.parametrize(
    "said,limit",
    [("", 100), ("5", 5), ("0", 100), ("-3", 100), ("a lot", 100), ("9999", 400)],  # never more than a scan can hold
)
def test_the_limit_of_an_upload(monkeypatch, said, limit):
    monkeypatch.setenv("DPDP_MAX_UPLOAD_MB", said)
    assert file_source.upload_limit() == limit * 1_000_000


def test_an_upload_is_closed_once_and_gives_its_room_back(monkeypatch):
    monkeypatch.setenv("DPDP_MAX_UPLOAD_MB", "300")
    f = io.BytesIO(b"a,b\n1,2\n")
    first = file_source.Upload([("a.csv", f)], file_source.take_room(300_000_000))
    assert first.name == "a.csv"
    with pytest.raises(file_source.Refused) as e:  # what all uploads together may hold
        file_source.take_room(300_000_000)
    assert e.value.code == 503
    first.close()
    first.close()
    assert f.closed and first.files == []
    file_source.Upload([], file_source.take_room(300_000_000)).close()
    assert file_source.room_taken() == 0


def test_the_name_of_an_upload_hides_people():
    assert file_source.upload_name(["customers.csv"]) == "customers.csv"
    assert file_source.upload_name(["customers.csv", "b.csv"]) == "customers.csv and 1 more file"
    said = file_source.upload_name([r"C:\Users\Asha\Asha Verma 9812345678.xlsx", "b.csv", "c.csv"])
    assert said.endswith(".xlsx and 2 more files") and not any(
        x in said for x in ("Asha", "Verma", "9812345678", "Users")
    )
    assert file_source.upload_name([]) == "uploaded files"


def test_a_scan_of_files_is_known_by_its_label():
    folder, upload = file_source.FOLDER + "exports", file_source.UPLOAD + "a.csv and 1 more file"
    assert file_source.is_files(folder) and file_source.is_files(upload)
    assert not file_source.is_upload(folder) and file_source.is_upload(upload)
    assert file_source.said(folder) == "exports" and file_source.said(upload) == "a.csv and 1 more file"
    for other in ("", None, "postgresql://db.internal:5432/files", "sqlite:///files.db"):
        assert not file_source.is_files(other) and file_source.said(other) == (other or "")


# ---------------------------------------------------------------- held until the scan starts
def _upload():
    f = io.BytesIO(b"x")
    return file_source.Upload([("a.csv", f)], file_source.take_room(1)), f


def test_a_held_upload_goes_to_its_own_scan_once():
    upload, f = _upload()
    key = jobs.hold("a", upload)
    assert jobs.take(key, "b") is None and not f.closed
    assert jobs.take(key, "a") is upload and jobs.take(key, "a") is None and not f.closed
    upload.close()


def test_a_held_upload_is_closed_when_it_is_not_used(monkeypatch):
    upload, f = _upload()
    jobs.discard(jobs.hold("a", upload))
    assert f.closed
    monkeypatch.setattr(jobs, "KEEP_SECONDS", 0.05)
    upload, f = _upload()
    key = jobs.hold("a", upload)
    for _ in range(100):
        if f.closed:
            break
        time.sleep(0.02)
    assert f.closed and jobs.take(key, "a") is None and file_source.room_taken() == 0


# ---------------------------------------------------------------- the modes of a database
def test_files_have_the_modes_and_the_limits_of_a_database():
    for key, m in modes.MODES.items():
        assert modes.files(key) == {
            "max_values": m["db_values"],
            "max_cells": m["db_cells"],
            "time_budget_s": m["db_seconds"],
        }
        assert modes.label(key, "files") == modes.label(key, "database")
    assert modes.files("quick")["max_values"] == 0  # Schema only reads the names of the columns and no value
    assert modes.files("anything else") == modes.files("standard")


def test_an_upload_may_be_read_in_depth_but_no_other_one_time_check():
    assert modes.allowed("deep", "public", "files")  # it cannot be saved as a source: the person holds the files
    assert not modes.allowed("deep", "public") and not modes.allowed("deep", "public", "database")
    assert modes.allowed("deep", "org") and modes.allowed("standard", "public")


def test_the_plan_of_a_files_scan_is_true_for_files():
    for key in modes.MODES:
        once, saved = modes.plan(key, ["files"], public=True), modes.plan(key, ["files"], saved=True)
        said = str(once) + str(saved)
        assert "database" not in said.lower().replace("database modes", "") and "password or token" not in said
        assert once["read"] and once["skip"] and "One-time check" in once["compared"]
        assert "removed from memory" in once["credentials"] and "Organisation source" in saved["compared"]
    assert "no value" in " ".join(modes.plan("quick", ["files"])["read"]).lower()
