"""A data type that was added: saved, used by scans and the Excel import, and its examples never stored."""

from helpers import as_user, member, save_import

from dpdp_guard import policy

FORM = {
    "name": "Loan reference",
    "words": "loan_ref",
    "pattern": r"LN-\d{6}",
    "examples": "LN-481516\nLN-234200",
    "sensitive": "on",
}


def test_add_use_and_remove_your_own_type(env):
    _, _, storage = env
    member(storage, "asha", [])
    c = as_user(env, member(storage, "cara", ["compliance_manager"])["id"])
    assert "Not in the list? Add a data type" in c.get("/records/register/entries").text
    html = c.post("/register/types", data={**FORM, "examples": "LN-481516\nwrong-481516"}).text
    assert "Not saved yet" in html and "does not match example 2" in html and "wrong-481516" not in html
    assert not storage.custom_types()
    html = c.post("/register/types", data=FORM).text
    assert "Loan reference" in html and storage.custom_types()[0]["words"] == ["loan_ref"]
    everything = "\n".join(storage.db().iterdump())
    assert "481516" not in everything and "234200" not in everything  # not in the types, the audit log or anywhere else
    key = storage.custom_types()[0]["key"]
    assert f'<option value="{key}">' in html
    c.post(
        "/register", data={"category": key, "purpose": "Repayments", "basis": "Consent (s.6)", "retention": "5 years"}
    )
    pol = policy.database_policy({"settings": {}})
    assert pol["declared"] == [key] and pol["protection"] == {key: "B"} and pol["custom_types"][0]["key"] == key
    assert "Loan reference,Repayments" in c.get("/register/export.csv").text
    csv = b"Category,Purpose,Legal basis,Retention\nLoan reference,Collections,Consent (s.6),2 years\n"
    save_import(c, c.post("/register/import", files={"file": ("r.csv", csv, "text/csv")}))
    assert [r["purpose"] for r in storage.register_rows()] == ["Collections"]
    c.post(f"/register/types/{storage.custom_types()[0]['id']}/delete")
    assert not storage.custom_types() and not storage.register_rows()


def test_a_reader_cannot_add_a_type(env):
    _, _, storage = env
    member(storage, "asha", [])
    c = as_user(env, member(storage, "vik", ["viewer"])["id"])
    assert c.post("/register/types", data=FORM).status_code == 403 and not storage.custom_types()
