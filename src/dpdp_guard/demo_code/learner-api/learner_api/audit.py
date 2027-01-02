"""Who looked at personal data or changed it, and when."""

from datetime import datetime

from sqlalchemy.orm import Session

from learner_api.models import AuditEntry


def write_audit(session: Session, learner_id: int, action: str):
    session.add(AuditEntry(learner_id=learner_id, action=action, at=datetime.utcnow()))
    session.commit()
