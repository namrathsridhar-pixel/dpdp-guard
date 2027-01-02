"""Sign in with a code from an e-mail. There is no password."""

import secrets
import smtplib
import time
from email.message import EmailMessage

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from learner_api import settings
from learner_api.database import get_session
from learner_api.models import Learner

GOOD_FOR = 600  # seconds
TRIES = 5
waiting: dict[str, dict] = {}  # the codes of the last minutes, in memory only
router = APIRouter()


class Address(BaseModel):
    email: str


class Code(BaseModel):
    code: str


def send_code(to: str, code: str):
    message = EmailMessage()
    message["From"], message["To"] = "no-reply@academy.example", to
    message["Subject"] = "Your code for Vidya Online Academy"
    message.set_content(f"Your code is {code}. It is good for ten minutes.")
    with smtplib.SMTP(settings.MAIL_HOST) as mail:
        mail.send_message(message)


@router.post("/api/sign-in")
def ask_for_code(body: Address, request: Request, session: Session = Depends(get_session)):
    """The answer is the same for an address without an account, so nobody can find out who learns here."""
    ticket = secrets.token_urlsafe(16)
    request.session["ticket"] = ticket
    learner = session.query(Learner).filter_by(email=body.email).first()
    if learner:
        code = f"{secrets.randbelow(10**6):06}"
        waiting[ticket] = {"learner": learner.id, "code": code, "until": time.time() + GOOD_FOR, "tries": TRIES}
        send_code(learner.email, code)
    return {"sent": True}


@router.post("/api/sign-in/code")
def enter_code(body: Code, request: Request):
    ticket = request.session.get("ticket", "")
    asked = waiting.get(ticket)
    if not asked or asked["until"] < time.time() or asked["tries"] <= 0:
        raise HTTPException(403, "Ask for a new code.")
    asked["tries"] -= 1
    if not secrets.compare_digest(asked["code"].encode(), body.code.encode()):
        raise HTTPException(403, "This code is not right.")
    del waiting[ticket]
    request.session.clear()
    request.session["learner_id"] = asked["learner"]
    return {"signed_in": True}
