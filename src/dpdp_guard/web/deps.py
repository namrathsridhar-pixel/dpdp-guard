"""What every page file needs from the app: who asks, what they may do, and how a page is drawn. The app is looked up when a
page is asked for, because the app itself imports the page files."""

from __future__ import annotations

from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse


def user_of(request: Request) -> dict:
    from ..app import _user

    return _user(request)


def need(request: Request, permission: str) -> dict:
    """The person, or a refusal in words."""
    from ..app import _need

    return _need(request, permission)


def page(request: Request, name: str, **ctx: Any) -> HTMLResponse:
    from ..app import page as draw

    return draw(request, name, **ctx)


def org_of(user: dict) -> str:
    return user.get("org_id", "default")
