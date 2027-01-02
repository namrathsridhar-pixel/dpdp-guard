"""The list of courses. Everybody can read it."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from api.database import get_session
from api.models import Course

router = APIRouter()


def shown(course: Course) -> dict:
    return {
        "slug": course.slug,
        "title": course.title,
        "summary": course.summary,
        "weeks": course.weeks,
        "fee_paise": course.fee_paise,
    }


@router.get("/app/courses")
def all_courses(session: Session = Depends(get_session)):
    return [shown(course) for course in session.query(Course).order_by(Course.title)]


@router.get("/app/courses/{slug}")
def one_course(slug: str, session: Session = Depends(get_session)):
    course = session.get(Course, slug)
    if course is None:
        raise HTTPException(404)
    return shown(course)
