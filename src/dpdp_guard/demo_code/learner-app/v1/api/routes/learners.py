"""A new learner."""

import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from api.database import get_session
from api.models import Learner

router = APIRouter()
log = logging.getLogger("learners")


class NewLearner(BaseModel):
    full_name: str
    employee_code: str
    email: str
    mobile: str


@router.post("/app/learners", status_code=201)
def register(body: NewLearner, request: Request, session: Session = Depends(get_session)):
    if session.query(Learner).filter_by(email=body.email).first():
        raise HTTPException(409, "This e-mail has an account. Sign in.")
    now = datetime.utcnow()
    learner = Learner(
        full_name=body.full_name,
        employee_code=body.employee_code,
        email=body.email,
        mobile=body.mobile,
        created_at=now,
        last_active_at=now,
    )
    session.add(learner)
    session.commit()
    request.session["learner_id"] = learner.id
    log.info(f"New learner {learner.id}, welcome message goes to {body.mobile}")
    return {"id": learner.id}
