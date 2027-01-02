"""The tables that the Learner API uses. The learner app owns the table of learners."""

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String

from learner_api.database import Base


class Learner(Base):
    __tablename__ = "learners"
    id = Column(Integer, primary_key=True)
    full_name = Column(String)
    email = Column(String, unique=True)


class ConsentRecord(Base):
    """One line for each consent: who, for what, which notice they saw, when, and when they took it back."""

    __tablename__ = "consent_records"
    id = Column(Integer, primary_key=True)
    learner_id = Column(Integer, ForeignKey("learners.id"), nullable=False)
    purpose = Column(String, nullable=False)
    notice_version = Column(String, nullable=False)
    given_at = Column(DateTime, nullable=False)
    withdrawn_at = Column(DateTime)


class AuditEntry(Base):
    __tablename__ = "audit_entries"
    id = Column(Integer, primary_key=True)
    learner_id = Column(Integer, nullable=False)
    action = Column(String, nullable=False)
    at = Column(DateTime, nullable=False)
