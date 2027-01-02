"""What a learner can do with their own data: see it, correct it, delete it, complain, and name a nominee."""

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from api.audit import write_audit
from api.database import get_session
from api.models import Enrolment, Grievance, Learner, Nominee
from api.signed_in import get_current_user

router = APIRouter()


class Correction(BaseModel):
    full_name: str


class Complaint(BaseModel):
    text: str


class NewNominee(BaseModel):
    nominee_name: str


@router.get("/app/me/data")
def data_summary(session: Session = Depends(get_session), current_user: Learner = Depends(get_current_user)):
    learner = session.query(Learner).filter_by(id=current_user.id).first()
    courses = session.query(Enrolment).filter_by(learner_id=current_user.id).count()
    write_audit(session, current_user.id, "viewed own data")
    return {
        "full_name": learner.full_name,
        "employee_code": learner.employee_code,
        "email": learner.email,
        "mobile": learner.mobile,
        "courses": courses,
    }


@router.patch("/app/me")
def update_profile(
    body: Correction,
    session: Session = Depends(get_session),
    current_user: Learner = Depends(get_current_user),
):
    learner = session.query(Learner).filter_by(id=current_user.id).first()
    learner.full_name = body.full_name
    session.commit()
    write_audit(session, current_user.id, "corrected own data")
    return {"updated": True}


@router.delete("/app/me")
def delete_account(session: Session = Depends(get_session), current_user: Learner = Depends(get_current_user)):
    session.query(Enrolment).filter_by(learner_id=current_user.id).delete()
    session.query(Nominee).filter_by(learner_id=current_user.id).delete()
    session.query(Grievance).filter_by(learner_id=current_user.id).delete()
    session.query(Learner).filter_by(id=current_user.id).delete()
    session.commit()
    return {"erased": True}


@router.post("/app/grievances", status_code=201)
def grievance(
    body: Complaint,
    session: Session = Depends(get_session),
    current_user: Learner = Depends(get_current_user),
):
    row = Grievance(learner_id=current_user.id, text=body.text, answer_by=datetime.utcnow() + timedelta(days=30))
    session.add(row)
    session.commit()
    return {"id": row.id, "answer_by": row.answer_by.date().isoformat()}


@router.post("/app/me/nominee", status_code=201)
def nomination(
    body: NewNominee,
    session: Session = Depends(get_session),
    current_user: Learner = Depends(get_current_user),
):
    session.add(Nominee(learner_id=current_user.id, nominee_name=body.nominee_name))
    session.commit()
    return {"nominated": True}
