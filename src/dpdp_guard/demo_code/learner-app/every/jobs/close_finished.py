"""Every night: a course that is over gets its state and the number of its certificate."""

import logging
import secrets
from datetime import datetime, timedelta

from api.database import new_session
from api.models import Course, Enrolment

log = logging.getLogger("jobs")


def close_finished_courses():
    session, closed = new_session(), 0
    for row in session.query(Enrolment).filter(Enrolment.state == "enrolled", Enrolment.starts_on.isnot(None)):
        course = session.get(Course, row.course_slug)
        if row.starts_on + timedelta(weeks=course.weeks) < datetime.utcnow():
            row.state, row.certificate_no = "finished", secrets.token_hex(6).upper()
            closed += 1
    session.commit()
    log.info("%s courses closed", closed)
