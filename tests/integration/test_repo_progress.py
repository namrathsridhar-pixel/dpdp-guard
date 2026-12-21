from threading import Event

from dpdp_guard import report, rulepack
from dpdp_guard.scanners import repo


def test_file_progress_and_concurrent_credential_check(tmp_path, monkeypatch):
    started, analyzed = Event(), Event()
    details, stages, outcomes = [], [], {}
    (tmp_path / "private-name.ts").write_text("const email = request.body.email")

    def check(root, **_):
        started.set()
        assert analyzed.wait(5)
        assert root.is_dir()
        return []

    def detail(text):
        details.append(text)
        if text.startswith("Analyzing file"):
            assert started.wait(5)
            analyzed.set()

    monkeypatch.setattr(repo, "run_gitleaks", check)
    result = report.run_scan(
        str(tmp_path), allow_local=True, progress=stages.append, detail=detail, outcome=outcomes.__setitem__
    )
    assert result["meta"]["run_state"] == "complete"
    assert stages[:3] == report.REPO_STEPS
    assert all(outcomes[s] == "done" for s in stages[:3])
    assert "file 1 of 1" in details[0]
    assert "private-name" not in str(details)
    assert "third-party" in details[-2] and "retention" in details[-1]
    assert report.ui_step(stages[2], "label") == "Review privacy and security controls"


def test_missing_credential_scan_is_visible(tmp_path, monkeypatch):
    (tmp_path / "main.ts").write_text("const x = 1")
    monkeypatch.setattr(repo, "run_gitleaks", lambda root, **_: None)
    outcomes = {}
    result = report.run_scan(str(tmp_path), allow_local=True, outcome=outcomes.__setitem__)
    assert outcomes[report.REPO_STEPS[2]] == "partial"
    assert result["rule_status"]["CODE-SEC-003"] == "NOT_EVALUATED"


def test_term_index_preserves_dictionary_order():
    classifier = repo.Classifier(rulepack.load()["pii"])
    for term, _ in classifier.terms:
        for token in ("_".join(term), "user_" + "_".join(term) + "_email", "phone_" + "_".join(term)):
            parts = repo.split_ident(token)
            expected = None
            if (
                len(parts) <= 6
                and "_".join(parts) not in classifier.ignore
                and not classifier.ignore_parts.intersection(parts)
            ):
                expected = next(
                    (
                        cat
                        for key, cat in classifier.terms
                        if any(parts[i : i + len(key)] == key for i in range(len(parts)))
                    ),
                    None,
                )
            assert classifier.classify(token) == expected
