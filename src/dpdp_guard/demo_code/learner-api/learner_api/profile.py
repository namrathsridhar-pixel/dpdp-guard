"""The name and the e-mail of the signed-in learner, for the top of each page."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from learner_api.audit import write_audit
from learner_api.database import get_session
from learner_api.models import Learner
from learner_api.signed_in import get_current_user

router = APIRouter()


@router.get("/api/learners/me")
def my_profile(session: Session = Depends(get_session), current_user: Learner = Depends(get_current_user)):
    learner = session.query(Learner).filter_by(id=current_user.id).first()
    write_audit(session, current_user.id, "read the profile")
    return {"full_name": learner.full_name, "email": learner.email}
