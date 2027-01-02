"""The connection to the database."""

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from learner_api import settings

Base = declarative_base()
new_session = sessionmaker(create_engine(settings.DATABASE_URL))


def get_session():
    session = new_session()
    try:
        yield session
    finally:
        session.close()
