"""T20: an invalid, tampered or unapproved-as-approved rule pack is rejected at validation."""

import copy
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from dpdp_guard import packcheck, rulepack

PACK = rulepack.load()
RULES, DUTIES = list(PACK["rules"].values()), PACK["obligations"]


def test_bundled_pack_is_valid_and_its_website_rules_all_have_evaluators():
    import json

    from dpdp_guard.scanners import website_rules as wr

    obs = json.loads(
        (Path(__file__).resolve().parents[1] / "fixtures/website/obs_good.json").read_text(encoding="utf-8")
    )
    evaluated = set(wr.evaluate(obs)["rules"])
    assert packcheck.validate(RULES, DUTIES, PACK["legal_review"], evaluated) == []


@pytest.mark.parametrize(
    "mutate,expect",
    [
        (lambda r, d, lr: r[0].update(obligations=["ZZ9"]), "unknown duty ZZ9"),
        (lambda r, d, lr: r.append(copy.deepcopy(r[1])), "duplicate ID"),
        (lambda r, d, lr: r[0].update(severity="SEVERE"), "unknown severity"),
        (lambda r, d, lr: r[0].update(ref=["Section six"]), "not a section"),
        (lambda r, d, lr: r[0].update(confidence="Certain"), "Confirmed, Likely or Possible"),
        (lambda r, d, lr: d[0].update(check="website+fax"), "unknown check type"),
        (lambda r, d, lr: next(x for x in r if x["id"] == "WEB-NOT-002").update(ref=["s.5(1)"]), "cites no Rule"),
        (lambda r, d, lr: d[0].update(effective="soon"), "ISO date"),
        (lambda r, d, lr: next(x for x in d if x["check"] == "manual").update(evidence_weight=7), "10, 6 or 4"),
        (lambda r, d, lr: lr.update(status="approved", reviewer=None), "without a named reviewer"),
        (lambda r, d, lr: next(x for x in r if x["severity"] == "INFO").update(gate_critical=True), "cannot block"),
    ],
)
def test_each_defect_is_rejected(mutate, expect):
    r, d, lr = copy.deepcopy(RULES), copy.deepcopy(DUTIES), dict(PACK["legal_review"])
    mutate(r, d, lr)
    errors = packcheck.validate(r, d, lr)
    assert any(expect in e for e in errors), errors


def test_tampered_pack_on_disk_refuses_to_load_and_cli_reports_it(tmp_path):
    root = tmp_path / "pack"
    shutil.copytree(rulepack.ROOT, root)
    data = yaml.safe_load((root / "rules.yaml").read_text(encoding="utf-8"))
    data["rules"][0]["obligations"] = ["NOPE"]
    (root / "rules.yaml").write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    env = {"DPDP_RULEPACK": str(root), "PYTHONPATH": str(Path(__file__).resolve().parents[2] / "src")}
    import os

    bad = subprocess.run(
        [sys.executable, "-m", "dpdp_guard.cli", "validate-pack"],
        env={**os.environ, **env},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert bad.returncode == 1 and "unknown duty NOPE" in bad.stdout
    ok = subprocess.run(
        [sys.executable, "-m", "dpdp_guard.cli", "validate-pack"],
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ, "PYTHONPATH": env["PYTHONPATH"]},
    )
    assert ok.returncode == 0 and "is valid" in ok.stdout
