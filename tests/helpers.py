"""Helpers shared by the integration tests: sign in as a member, create members."""

import base64
import json

import itsdangerous

SECRET = "s" * 32  # session secret used by the `env` fixture in conftest.py; test-only


def as_user(env, uid):
    """A browser signed in as this member (Starlette session cookie)."""
    TestClient, app, _ = env
    c = TestClient(app)
    data = base64.b64encode(json.dumps({"uid": uid}).encode())
    c.cookies.set("session", itsdangerous.TimestampSigner(SECRET).sign(data).decode())
    return c


def member(storage, sub, roles, email=None):
    """Sign a member in through the identity-provider path and return their user record."""
    return storage.sign_in(sub, email or f"{sub}@x.in", sub.title(), roles)[0]
