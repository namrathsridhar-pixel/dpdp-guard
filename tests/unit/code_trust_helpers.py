"""Shared helpers for the stage A1 code-check tests: build a made-up repository in a temporary folder and scan it."""

import json
import tempfile
from pathlib import Path

# A small service with personal data and a route, and no control of any kind (specs/probes/code_probes.py.txt)
APP = """from flask import Flask, request
app = Flask(__name__)
@app.get("/orders")
def orders():
    email = request.json["email"]; aadhaar_number = request.json["aadhaar_number"]
    return save(email, aadhaar_number)
"""


def scan(files: dict, base: dict | None = None, mode: str = "standard", name: str = "shop"):
    """Scan a repository holding `files` (path -> text or bytes) on top of `base` (default: the app above)."""
    from dpdp_guard.report import run_scan

    root = Path(tempfile.mkdtemp()) / name
    for path, text in {**({"app.py": APP} if base is None else base), **files}.items():
        p = root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text if isinstance(text, bytes) else text.encode())  # UTF-8 on Windows too
    return run_scan(str(root), allow_local=True, mode=mode)


def raw(files: dict, base: dict | None = None):
    """The repository scanner's own result (signals, executed, unproven ...), before the engine."""
    from dpdp_guard.scanners import repo

    root = Path(tempfile.mkdtemp()) / "shop"
    for path, text in {**({"app.py": APP} if base is None else base), **files}.items():
        p = root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text if isinstance(text, bytes) else text.encode())  # UTF-8 on Windows too
    return repo.scan_path(root)


def outcome(r, rule):
    return r["checks"][rule]["outcome"]


def findings(r, rule):
    return [f for f in r["findings"] if f["rule_id"] == rule]


def dumped(r) -> str:
    return json.dumps(r, default=str)


# The same small service in JavaScript
JS_APP = """const express = require('express'); const app = express();
app.get('/orders', (req, res) => { const email = req.query.email; const aadhaarNumber = req.query.aadhaar; res.json({}); });
"""
