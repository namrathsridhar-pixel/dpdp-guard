"""The record of consent."""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from learner_api.audit import write_audit
from learner_api.database import get_session
from learner_api.models import ConsentRecord, Learner
from learner_api.signed_in import get_current_user

NOTICE_VERSION = "Version 2"  # the notice that the pages of the learner app link to
router = APIRouter()


class Choice(BaseModel):
    purpose: Literal["course_updates", "recommendations"]


def standing(session: Session, learner_id: int):
    """The consents that were given and not taken back."""
    return session.query(ConsentRecord).filter_by(learner_id=learner_id, withdrawn_at=None)


@router.get("/api/consents")
def my_consents(session: Session = Depends(get_session), current_user: Learner = Depends(get_current_user)):
    rows = standing(session, current_user.id)
    return [{"purpose": r.purpose, "notice_version": r.notice_version, "given_at": r.given_at} for r in rows]


@router.post("/api/consents", status_code=201)
def give_consent(
    body: Choice,
    session: Session = Depends(get_session),
    current_user: Learner = Depends(get_current_user),
):
    if not standing(session, current_user.id).filter_by(purpose=body.purpose).first():
        session.add(
            ConsentRecord(
                learner_id=current_user.id,
                purpose=body.purpose,
                notice_version=NOTICE_VERSION,
                given_at=datetime.utcnow(),
            )
        )
        session.commit()
        write_audit(session, current_user.id, "gave a consent")
    return {"purpose": body.purpose, "given": True}


@router.post("/api/consents/withdraw")
def withdraw_consent(
    body: Choice,
    session: Session = Depends(get_session),
    current_user: Learner = Depends(get_current_user),
):
    record = (
        session.query(ConsentRecord)
        .filter_by(learner_id=current_user.id, purpose=body.purpose, withdrawn_at=None)
        .first()
    )
    if record:
        record.withdrawn_at = datetime.utcnow()
        session.commit()
        write_audit(session, current_user.id, "took a consent back")
    return {"purpose": body.purpose, "given": False}
