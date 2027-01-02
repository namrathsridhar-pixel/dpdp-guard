"""The tables of the learner app. The record of consent is in the Learner API."""

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String

from api.database import Base


class Course(Base):
    __tablename__ = "courses"
    slug = Column(String, primary_key=True)
    title = Column(String, nullable=False)
    summary = Column(String, nullable=False)
    weeks = Column(Integer, nullable=False)
    fee_paise = Column(Integer, nullable=False, default=0)


class Learner(Base):
    __tablename__ = "learners"
    id = Column(Integer, primary_key=True)
    full_name = Column(String, nullable=False)
    employee_code = Column(String)
    email = Column(String, nullable=False, unique=True)
    mobile = Column(String)
    created_at = Column(DateTime, nullable=False)
    last_active_at = Column(DateTime, nullable=False)


class Enrolment(Base):
    __tablename__ = "enrolments"
    id = Column(Integer, primary_key=True)
    learner_id = Column(Integer, ForeignKey("learners.id"), nullable=False)
    course_slug = Column(String, ForeignKey("courses.slug"), nullable=False)
    state = Column(String, nullable=False, default="waiting for payment")
    starts_on = Column(DateTime)
    certificate_no = Column(String, unique=True)


class Nominee(Base):
    __tablename__ = "nominees"
    id = Column(Integer, primary_key=True)
    learner_id = Column(Integer, ForeignKey("learners.id"), nullable=False)
    nominee_name = Column(String, nullable=False)


class Grievance(Base):
    __tablename__ = "grievances"
    id = Column(Integer, primary_key=True)
    learner_id = Column(Integer, ForeignKey("learners.id"), nullable=False)
    text = Column(String, nullable=False)
    answer_by = Column(DateTime, nullable=False)


class AuditEntry(Base):
    __tablename__ = "audit_entries"
    id = Column(Integer, primary_key=True)
    learner_id = Column(Integer, nullable=False)
    action = Column(String, nullable=False)
    at = Column(DateTime, nullable=False)
