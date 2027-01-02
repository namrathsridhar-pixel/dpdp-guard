"""Enrol in a course, and the courses of the signed-in learner."""

from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from api import settings
from api.database import get_session
from api.models import Course, Enrolment, Learner
from api.signed_in import get_current_user

router = APIRouter()


def payment_page(enrolment_id: int, fee_paise: int) -> str | None:
    """Where the learner pays, or None for a free course. The payment partner asks for the card on its own page, so no
    card number comes to us. It gets the number of the enrolment and the amount, and nothing else."""
    if not fee_paise:
        return None
    return f"{settings.PAYMENT_PAGE}?{urlencode({'order': enrolment_id, 'amount': fee_paise})}"


class NewEnrolment(BaseModel):
    course: str


@router.post("/app/enrolments", status_code=201)
def enrol(
    body: NewEnrolment,
    session: Session = Depends(get_session),
    current_user: Learner = Depends(get_current_user),
):
    course = session.get(Course, body.course)
    if course is None:
        raise HTTPException(404)
    state = "waiting for payment" if course.fee_paise else "enrolled"
    enrolment = Enrolment(learner_id=current_user.id, course_slug=course.slug, state=state)
    session.add(enrolment)
    session.commit()
    return {"id": enrolment.id, "pay_at": payment_page(enrolment.id, course.fee_paise)}


@router.get("/app/enrolments")
def my_enrolments(session: Session = Depends(get_session), current_user: Learner = Depends(get_current_user)):
    rows = session.query(Enrolment).filter_by(learner_id=current_user.id)
    return [{"id": r.id, "course": r.course_slug, "state": r.state, "certificate": r.certificate_no} for r in rows]
