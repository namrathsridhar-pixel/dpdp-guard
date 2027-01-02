"""Who is signed in. The Learner API checks the code from the e-mail and sets the cookie."""

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from api.database import get_session
from api.models import Learner


def get_current_user(request: Request, session: Session = Depends(get_session)) -> Learner:
    """The learner of this browser. Nobody can ask for the data of another person."""
    learner = session.get(Learner, request.session.get("learner_id") or 0)
    if learner is None:
        raise HTTPException(401)
    return learner
