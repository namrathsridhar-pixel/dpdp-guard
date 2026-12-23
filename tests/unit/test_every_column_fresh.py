"""Stage C1: 30 fresh cases, written after the build with names not used while building (specs/16-every-column.md).

Each expectation follows the file's rules, not the code: every column has a state; a table about a person makes every
column personal unless a technical reason is proven by name AND values; a table that cannot be placed is asked about,
never silenced; links go outward from people, never through "edited by". Made-up values only."""

import pytest
from every_column_helpers import build, column, email, md5, person_name, phone, scan, states

seq = ("INTEGER", lambda r, i: i + 1)
ABOUT = "About a person, type not known"
PERSONAL = {"Proven", "Likely", ABOUT}


def ints(lo, hi):
    return ("INTEGER", lambda r, i: r.randint(lo, hi))


def text(*choices):
    return ("TEXT", lambda r, i: r.choice(choices))


def names():
    return ("TEXT", lambda r, i: person_name(r))


def phones():
    return ("TEXT", lambda r, i: phone(r))


def emails():
    return ("TEXT", lambda r, i: email(r, i))


CASES = {
    # 1-4: tables about a person, recognised in different ways
    "tenant_rent": (
        {"tenants": {"id": seq, "flat_no": text("A1", "B2"), "rent_due": ints(5000, 20000)}},
        {},
        [("tenants.rent_due", PERSONAL)],
    ),
    "pensioner_names": (
        {
            "pensioners": {
                "ppo_number": ("TEXT", lambda r, i: f"PPO{i:06d}"),
                "full_name": names(),
                "bank_branch": text("Pune", "Agra"),
            }
        },
        {},
        [("pensioners.ppo_number", PERSONAL), ("pensioners.bank_branch", PERSONAL)],
    ),
    "abbreviated_member": (
        {"tbl_mbr_dtl": {"mbr_no": seq, "mbr_nm": names(), "mob": phones(), "zone": text("N", "S")}},
        {},
        [("tbl_mbr_dtl.mob", {"Proven"}), ("tbl_mbr_dtl.zone", PERSONAL)],
    ),
    "ration_household": (
        {
            "ration_cards": {
                "card_no": ("TEXT", lambda r, i: f"RC{i:05d}"),
                "head_of_family": names(),
                "members_count": ints(1, 9),
            }
        },
        {},
        [("ration_cards.members_count", PERSONAL)],
    ),
    # 5-6: tables that look like things are asked about in the list, never silenced
    "hospital_wards": (
        {"wards": {"ward_name": text("ICU", "Ortho"), "beds": ints(4, 40)}},
        {},
        [("wards.beds", {"Not checked"})],
    ),
    "machine_readings": (
        {"machine_readings": {"sensor_id": ints(1, 50), "temp_c": ints(20, 90)}},
        {},
        [("machine_readings.temp_c", {"Not checked"})],
    ),
    # 7-9: links outward from people, never through "edited by"
    "invoice_chain": (
        {
            "clients": {"id": seq, "full_name": names()},
            "invoices": {"inv_id": seq, "client_id": ints(1, 60)},
            "invoice_lines": {"line_id": seq, "inv_id": ints(1, 60), "qty": ints(1, 5)},
        },
        {("invoices", "client_id"): ("clients", "id"), ("invoice_lines", "inv_id"): ("invoices", "inv_id")},
        [("invoice_lines.qty", {ABOUT}), ("invoices.client_id", PERSONAL)],
    ),
    "vehicle_owner": (
        {
            "citizens": {"id": seq, "full_name": names()},
            "vehicles": {
                "reg_no": ("TEXT", lambda r, i: f"MH12AB{i:04d}"),
                "owner_id": ints(1, 60),
                "colour": text("red", "white"),
            },
        },
        {("vehicles", "owner_id"): ("citizens", "id")},
        # owner_id is never followed (in many apps it is the staff member who owns a record): the vehicle table is
        # asked about in the list, and the owner column itself is listed
        [("vehicles.colour", {"Not checked"}), ("vehicles.owner_id", {"Likely"})],
    ),
    "audit_trail_editor": (
        {
            "users": {"id": seq, "email": emails()},
            "audit_trail": {"id": seq, "action": text("edit", "view"), "modified_by": ints(1, 60)},
        },
        {("audit_trail", "modified_by"): ("users", "id")},
        [("audit_trail.action", {"Not checked"}), ("audit_trail.modified_by", {"Likely"})],
    ),
    # 10-11: unlisted facts in a table about people
    "blood_groups": (
        {"patients": {"id": seq, "full_name": names(), "blood_group": text("A+", "B+", "O+", "AB-")}},
        {},
        [("patients.blood_group", {"Likely"})],
    ),
    "farm_land": (
        {
            "farmers": {
                "id": seq,
                "full_name": names(),
                "land_acres": ("DECIMAL(6,2)", lambda r, i: round(r.uniform(0.5, 20), 2)),
            }
        },
        {},
        [("farmers.land_acres", {ABOUT})],
    ),
    # 12-15: technical exclusions need the name AND the values
    "etl_batch": (
        {"subscribers": {"id": seq, "email": emails(), "etl_batch_id": ints(1, 4)}},
        {},
        [("subscribers.etl_batch_id", {"Not personal"})],
    ),
    "hex_checksum": (
        {"members": {"id": seq, "full_name": names(), "checksum": ("TEXT", lambda r, i: md5(r))}},
        {},
        [("members.checksum", {"Not personal"})],
    ),
    "checksum_not_hex": (
        {
            "members": {
                "id": seq,
                "full_name": names(),
                "checksum": ("TEXT", lambda r, i: f"note {r.randint(1, 999)} {r.choice('abc')}"),
            }
        },
        {},
        [("members.checksum", {ABOUT})],
    ),
    "sync_status_free_text": (
        {
            "employees": {
                "id": seq,
                "full_name": names(),
                "sync_status": ("TEXT", lambda r, i: f"moved to team {i} on day {r.randint(1, 30)}"),
            }
        },
        {},
        [("employees.sync_status", {ABOUT})],
    ),
    # 16-19: a person named in a table, and things that only look like people
    "donor_emails": (
        {"donations": {"id": seq, "donor_email": emails(), "amount": ints(100, 5000)}},
        {},
        [("donations.donor_email", {"Proven"}), ("donations.amount", PERSONAL)],
    ),
    "ticket_phones": (
        {"tickets": {"id": seq, "raised_by_phone": phones(), "priority": text("low", "high")}},
        {},
        [("tickets.raised_by_phone", {"Proven"}), ("tickets.priority", PERSONAL)],
    ),
    "branch_manager": (
        {"branches": {"branch_code": ("TEXT", lambda r, i: f"BR{i:03d}"), "manager_mobile": phones()}},
        {},
        [("branches.manager_mobile", {"Proven", "Likely"}), ("branches.branch_code", {"Not checked"})],
    ),
    "smtp_password": (
        {"app_settings": {"key": ("TEXT", lambda r, i: f"k{i}"), "smtp_password": ("TEXT", lambda r, i: "x" * 12)}},
        {},
        [("app_settings.smtp_password", {"Not checked"})],
    ),
    # 20-21: names in Devanagari
    "devanagari_patient": (
        {"मरीज़": {"क्रमांक": seq, "उम्र": ints(1, 90), "रोग": text("टीबी", "मधुमेह")}},
        {},
        [("मरीज़.उम्र", {ABOUT})],
    ),
    "devanagari_payment": (
        {"भुगतान": {"राशि": ints(10, 900), "तारीख": text("2026-01-01")}},
        {},
        [("भुगतान.राशि", {"Not checked"})],
    ),
    # 22-25: a linked consent table, small tables, JSON naming a person
    "learner_consents": (
        {
            "learners": {"id": seq, "full_name": names()},
            "consents": {"id": seq, "learner_id": ints(1, 60), "purpose": text("marketing", "service")},
        },
        {("consents", "learner_id"): ("learners", "id")},
        [("consents.purpose", {ABOUT})],
    ),
    "tiny_table": ({"t9": {"a": names(), "b": text("x")}}, {"rows": 6}, [("t9.b", {"Not checked"})]),
    # file 16 step 3: in a table that looks like a thing, only the column naming a person is listed; the rest is asked
    "json_person": (
        {
            "json_events": {
                "id": seq,
                "payload": ("JSON", lambda r, i: '{"who": {"mail": "' + email(r, i) + '"}}'),
                "kind": text("signup"),
            }
        },
        {},
        [("json_events.payload", {"Proven", "Likely"}), ("json_events.kind", {"Not checked"})],
    ),
    "orders_no_link": (
        {"shipments": {"awb": ("TEXT", lambda r, i: f"AWB{i:07d}"), "weight_g": ints(100, 5000)}},
        {},
        [("shipments.weight_g", {"Not checked"})],
    ),
    # 26-27: never through "updated by"; keys to non-person tables stay listed
    "catalogue_editor": (
        {
            "staff": {"id": seq, "full_name": names()},
            "catalogue_items": {"id": seq, "price": ints(10, 900), "updated_by": ints(1, 60)},
        },
        {("catalogue_items", "updated_by"): ("staff", "id")},
        [("catalogue_items.price", {"Not checked"})],
    ),
    "scheme_key": (
        {
            "beneficiaries": {"id": seq, "full_name": names(), "scheme_id": ints(1, 5)},
            "schemes": {"scheme_id": seq, "title": text("PMAY", "PMKSY")},
        },
        {("beneficiaries", "scheme_id"): ("schemes", "scheme_id")},
        [("beneficiaries.scheme_id", PERSONAL)],
    ),
    # 28-30: rows read only in Quick mode, record dates, row ids
    "quick_mode_people": (
        {"voters": {"epic": ("TEXT", lambda r, i: f"ABC{i:07d}"), "booth": ints(1, 300)}},
        {"max_values": 0},
        [("voters.booth", {ABOUT})],
    ),
    "record_dates": (
        {
            "guests": {
                "id": seq,
                "full_name": names(),
                "checked_in_at": text("2026-02-01 10:00"),
                "updated_on": text("2026-02-02"),
            }
        },
        {},
        [("guests.updated_on", {ABOUT})],
    ),
    "own_row_id": (
        {"applicants": {"applicant_no": seq, "full_name": names()}},
        {},
        [("applicants.applicant_no", PERSONAL)],
    ),
}


@pytest.mark.parametrize("case", sorted(CASES))
def test_fresh_case(case):
    tables, opts, expected = CASES[case]
    fks = opts if opts and all(isinstance(k, tuple) for k in opts) else None
    kw = {} if fks else dict(opts)
    rows = kw.pop("rows", 60)
    r = scan(build(tables, rows=rows, fks=fks), **kw)
    s = states(r)
    assert set(s) == {f"{t}.{c}" for t, cols in tables.items() for c in cols}  # no column disappears
    for name, allowed in expected:
        assert s[name] in allowed, (name, s[name], column(r, name)["reason"])
