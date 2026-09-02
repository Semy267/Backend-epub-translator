import pytest
import uuid
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.models.base import Base
from app.models.project import Project
from app.services.tm_service import TMService, normalize_source, compute_source_hash


@pytest.fixture
def sync_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


def test_normalize_source():
    assert normalize_source("  Hello world  \r\n ") == "Hello world"
    assert normalize_source("Line 1  \r\nLine 2  ") == "Line 1\nLine 2"
    assert normalize_source("") == ""


def test_compute_source_hash():
    h1 = compute_source_hash("Hello world")
    h2 = compute_source_hash("  Hello world \r\n ")
    assert h1 == h2
    assert len(h1) == 64


def test_tm_service_lookup_and_save(sync_session):
    tm_service = TMService()
    project_id = uuid.uuid4()

    # Create dummy project
    project = Project(id=project_id, name="Test Project", global_tm_enabled=False)
    sync_session.add(project)
    sync_session.commit()

    # Initial lookup -> None
    res = tm_service.lookup(
        sync_session, project_id, "English", "Indonesian", "Hello world", global_tm_enabled=False
    )
    assert res is None

    # Save to Project TM
    tm_service.save(sync_session, project_id, "English", "Indonesian", "Hello world", "Halo dunia")

    # Lookup -> Project TM Hit
    res = tm_service.lookup(
        sync_session, project_id, "English", "Indonesian", "Hello world", global_tm_enabled=False
    )
    assert res == "Halo dunia"

    # Other project lookup -> None (isolated)
    other_project_id = uuid.uuid4()
    res2 = tm_service.lookup(
        sync_session, other_project_id, "English", "Indonesian", "Hello world", global_tm_enabled=False
    )
    assert res2 is None


def test_global_tm_precedence(sync_session):
    tm_service = TMService()
    project1_id = uuid.uuid4()
    project2_id = uuid.uuid4()

    # Save to Global TM (project_id=None)
    tm_service.save(sync_session, None, "English", "Indonesian", "Master", "Master Global")

    # Save to Project 1 TM
    tm_service.save(sync_session, project1_id, "English", "Indonesian", "Master", "Tuan Project 1")

    # Project 1 lookup -> Project 1 wins over Global
    res1 = tm_service.lookup(
        sync_session, project1_id, "English", "Indonesian", "Master", global_tm_enabled=True
    )
    assert res1 == "Tuan Project 1"

    # Project 2 lookup (global_tm_enabled=True) -> Fallback to Global
    res2 = tm_service.lookup(
        sync_session, project2_id, "English", "Indonesian", "Master", global_tm_enabled=True
    )
    assert res2 == "Master Global"

    # Project 2 lookup (global_tm_enabled=False) -> None
    res3 = tm_service.lookup(
        sync_session, project2_id, "English", "Indonesian", "Master", global_tm_enabled=False
    )
    assert res3 is None
