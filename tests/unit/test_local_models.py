"""Models are installed once, by a command, and only as the exact files that were tested."""

import hashlib
import io

import pytest

from dpdp_guard import local_models as M

FILES = {"onnx/a.onnx": b"weights" * 1000, "tokenizer.json": b"{}"}


@pytest.fixture
def shelf(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_MODELS", str(tmp_path / "models"))
    entry = {
        "for": "values",
        "repo": "who/what",
        "revision": "a" * 40,
        "licence": "Apache-2.0",
        "files": [{"path": p, "size": len(b), "sha256": hashlib.sha256(b).hexdigest()} for p, b in FILES.items()],
    }
    monkeypatch.setattr(M, "catalogue", lambda: {"small": entry})
    return tmp_path / "models"


def web(files, asked=None):
    def opener(url, timeout):
        if asked is not None:
            asked.append(url)
        return io.BytesIO(files[url.split("a" * 40 + "/", 1)[1]])

    return opener


def test_a_model_is_installed_from_its_fixed_version(shelf):
    asked = []
    assert M.installed("values") is None and M.problem("small") == "not installed"
    at = M.install("small", say=lambda _: None, opener=web(FILES, asked))
    assert M.installed("values") == "small" and (at / "a.onnx").read_bytes() == FILES["onnx/a.onnx"]
    assert all(u.startswith("https://huggingface.co/who/what/resolve/" + "a" * 40) for u in asked)
    M.install("small", say=lambda _: None, opener=None)  # nothing is downloaded twice


@pytest.mark.parametrize("bad", [b"weights" * 999 + b"WEIGHTS", b"weights", b"weights" * 1001])
def test_another_file_is_never_used(shelf, bad):
    with pytest.raises(M.ModelError, match="not the file that we tested"):
        M.install("small", say=lambda _: None, opener=web({**FILES, "onnx/a.onnx": bad}))
    assert M.installed("values") is None and not list(shelf.rglob("*.onnx")) and not list(shelf.rglob("*.part"))


def test_a_file_that_was_changed_later_is_noticed(shelf):
    at = M.install("small", say=lambda _: None, opener=web(FILES))
    (at / "a.onnx").write_bytes(b"WEIGHTS" * 1000)
    assert "not the file we tested" in M.problem("small", thorough=True)
    (at / "a.onnx").write_bytes(b"short")
    assert M.installed("values") is None


def test_without_a_network_the_way_out_is_said(shelf):
    def closed(url, timeout):
        raise OSError("no route")

    with pytest.raises(M.ModelError, match="copy the folder"):
        M.install("small", say=lambda _: None, opener=closed)


def test_all_models_can_be_switched_off(shelf, monkeypatch):
    M.install("small", say=lambda _: None, opener=web(FILES))
    monkeypatch.setenv("DPDP_MODELS_OFF", "1")
    assert M.installed("values") is None


def test_every_listed_model_has_a_fixed_version_and_a_free_licence():
    M.catalogue.cache_clear()
    for name, m in M.catalogue().items():
        assert len(m["revision"]) == 40 and m["licence"] in ("Apache-2.0", "MIT"), name
        assert m["files"] and all(len(f["sha256"]) == 64 and f["size"] > 0 for f in m["files"]), name
        assert not [f for f in m["files"] if f["path"].endswith((".bin", ".pt", ".py", ".pkl"))], name


def test_the_command_lists_installs_and_removes(shelf, monkeypatch, capsys):
    from dpdp_guard import cli

    monkeypatch.setattr(M.urllib.request, "urlopen", web(FILES))
    real = M.install
    monkeypatch.setattr(M, "install", lambda name: real(name, opener=web(FILES)))
    assert cli._models("list", []) == 0 and "not installed" in capsys.readouterr().out
    assert cli._models("install", ["small"]) == 0 and M.installed("values") == "small"
    assert cli._models("check", []) == 0 and "installed" in capsys.readouterr().out
    assert cli._models("remove", ["small"]) == 0 and M.installed("values") is None
    assert cli._models("install", ["other"]) == 1 and "no model called other" in capsys.readouterr().out
