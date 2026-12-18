from dpdp_guard import engine, rulepack, website_score, report


def sample():
    return {"inventory": {"pages": [{"url": "https://example.in/"}]}, "errors": [], "signals": [],
            "skipped": set(), "observations": dict.fromkeys(website_score.CHECKS, True)}


def score(web, complete=True):
    pack = rulepack.load()
    return website_score.calculate(web, pack["rules"], engine.WEIGHT, pack["version"], complete)


def test_technical_weight_and_skips():
    web = sample()
    assert score(web)["score"] == 100
    web["observations"]["WEB-SEC-001"] = False
    web["skipped"].add("WEB-CON-004")
    s = score(web)
    assert s["critical"] == 1 and s["tested"] == 8
    assert s["score"] == round(100 * (s["possible"] - 8) / s["possible"])
    assert s["groups"][0]["score"] == 20
    web["signals"] = [{"rule_id": "WEB-NOT-004"}] * 4
    assert score(web) == s


def test_incomplete_missing_and_zero():
    web = sample()
    assert score(web, False)["score"] is None
    web["observations"] = dict.fromkeys(website_score.CHECKS, False)
    assert score(web)["score"] == 0
    web["errors"].append("Page failed")
    assert score(web)["score"] is None
    web["errors"].clear()
    web["skipped"] = set(website_score.CHECKS)
    assert score(web)["score"] is None
    del web["observations"]
    assert score(web)["score"] is None


def test_delta_only_for_same_scope():
    web = sample()
    old = {"score": None, "findings": [], "website_readiness": score(web)}
    web["observations"]["WEB-CON-003"] = False
    new = {**old, "website_readiness": score(web)}
    assert engine.compare(new, old)["website_score_delta"] < 0
    web["inventory"]["pages"][0]["url"] += "other"
    new["website_readiness"] = score(web)
    assert engine.compare(new, old)["website_score_delta"] is None


def test_score_report_and_legacy(monkeypatch):
    web = sample()
    monkeypatch.setattr(report, "scan_website", lambda *args, **kwargs: web)
    r = report.run_scan(site_url="https://example.in")
    assert report.public_json(r)["website_readiness"]["score"] == 100
    assert "How this score works" in report.render_html(r)
    assert "How this score works" in report.render_html(r, printable=True)
    del r["website_readiness"]
    assert "How this score works" not in report.render_html(r)
