"""Every night: delete learners who have not been here for three years, as the privacy notice says."""

import logging
from datetime import datetime, timedelta

from api.database import new_session
from api.models import Enrolment, Grievance, Learner, Nominee

KEEP_DAYS = 1095  # three years after the last visit
log = logging.getLogger("jobs")


def delete_inactive_learners():
    session = new_session()
    before = datetime.utcnow() - timedelta(days=KEEP_DAYS)
    old = [row.id for row in session.query(Learner.id).filter(Learner.last_active_at < before)]
    session.query(Enrolment).filter(Enrolment.learner_id.in_(old)).delete()
    session.query(Nominee).filter(Nominee.learner_id.in_(old)).delete()
    session.query(Grievance).filter(Grievance.learner_id.in_(old)).delete()
    session.query(Learner).filter(Learner.last_active_at < before).delete()
    session.commit()
    log.info("%s old accounts deleted", len(old))
