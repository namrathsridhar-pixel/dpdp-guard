import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.database import Base, get_session
from api.main import app
from api.models import Course


@pytest.fixture
def session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(engine)()
    for slug, title, fee in (("governance", "Digital governance", 0), ("procurement", "Procurement", 150000)):
        session.add(Course(slug=slug, title=title, summary="A short course", weeks=6, fee_paise=fee))
    session.commit()
    yield session
    session.close()


@pytest.fixture
def client(session):
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app, base_url="https://testserver")
    app.dependency_overrides.clear()
