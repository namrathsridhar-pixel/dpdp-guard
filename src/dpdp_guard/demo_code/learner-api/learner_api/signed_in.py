"""Who is signed in."""

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from learner_api.database import get_session
from learner_api.models import Learner


def get_current_user(request: Request, session: Session = Depends(get_session)) -> Learner:
    learner = session.get(Learner, request.session.get("learner_id") or 0)
    if learner is None:
        raise HTTPException(401)
    return learner
