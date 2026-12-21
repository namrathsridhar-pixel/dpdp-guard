import importlib


def test_basic_auth(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_PASSWORD", "s3cret")
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    from fastapi.testclient import TestClient

    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    c = TestClient(app_mod.app)
    assert c.get("/").status_code == 401
    assert c.get("/healthz").status_code == 200
    assert c.get("/", auth=("any", "s3cret")).status_code == 200
    assert c.get("/", auth=("any", "wrong")).status_code == 401
