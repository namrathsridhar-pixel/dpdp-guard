"""The certificate of a finished course. Only its owner can open it."""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from api.database import get_session
from api.models import Course, Enrolment, Learner
from api.signed_in import get_current_user

router = APIRouter()


@router.get("/app/certificates/{certificate_no}", response_class=PlainTextResponse)
def certificate(
    certificate_no: str,
    session: Session = Depends(get_session),
    current_user: Learner = Depends(get_current_user),
):
    row = session.query(Enrolment).filter_by(certificate_no=certificate_no, learner_id=current_user.id).first()
    if row is None:
        raise HTTPException(404)
    course = session.get(Course, row.course_slug)
    return f"{current_user.full_name} finished the course {course.title}. Certificate {certificate_no}."
