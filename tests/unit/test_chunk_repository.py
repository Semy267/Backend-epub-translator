import pytest
import uuid
from datetime import datetime, timezone, timedelta
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.models.base import Base
from app.models.project import Project
from app.models.chapter import Chapter
from app.models.translation_chunk import TranslationChunk
from app.repositories.chunk_repository import ChunkRepository, CHUNK_LEASE_SECONDS


@pytest.fixture
def sync_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()

    # Seed project and chapter
    p = Project(id=uuid.uuid4(), name="Test Proj")
    c = Chapter(id=uuid.uuid4(), project_id=p.id, order=1, title="Ch 1", source_identifier="ch1.xhtml")
    session.add_all([p, c])
    session.commit()

    yield session, p.id, c.id
    session.close()


def test_chunk_repository_upsert(sync_session):
    session, project_id, chapter_id = sync_session
    repo = ChunkRepository()

    # 1. Initial upsert
    chunk = repo.upsert_chunk(
        session=session,
        project_id=project_id,
        chapter_id=chapter_id,
        chunk_index=0,
        source_hash="hash0",
        source_text="Hello world",
        translated_text="Halo dunia",
        status="COMPLETED",
        input_tokens=10,
        output_tokens=5,
        tm_hit=False,
    )
    assert chunk is not None
    assert chunk.status == "COMPLETED"
    assert chunk.translated_text == "Halo dunia"

    # 2. Attempt upsert on COMPLETED chunk -> status and translated_text are preserved (never downgraded)
    repo.upsert_chunk(
        session=session,
        project_id=project_id,
        chapter_id=chapter_id,
        chunk_index=0,
        source_hash="hash0",
        source_text="Hello world",
        translated_text="Attempted overwrite",
        status="PENDING",
    )
    reloaded = repo.get_by_identity(session, project_id, chapter_id, 0)
    assert reloaded.status == "COMPLETED"
    assert reloaded.translated_text == "Halo dunia"


def test_chunk_repository_claim_and_lease(sync_session):
    session, project_id, chapter_id = sync_session
    repo = ChunkRepository()
    job1_id = uuid.uuid4()
    job2_id = uuid.uuid4()

    # 1. Create a PENDING chunk
    chunk = repo.upsert_chunk(
        session=session,
        project_id=project_id,
        chapter_id=chapter_id,
        chunk_index=1,
        source_hash="hash1",
        source_text="Paragraph 1",
        translated_text=None,
        status="PENDING",
    )

    # 2. Job 1 claims chunk -> Success
    claimed = repo.claim_chunk(session, chunk.id, job1_id, lease_seconds=300)
    assert claimed is True

    c1 = repo.get_by_identity(session, project_id, chapter_id, 1)
    assert c1.status == "TRANSLATING"
    assert c1.job_id == job1_id
    assert c1.lease_until is not None

    # 3. Job 2 attempts claim while lease is active -> Failed
    claimed2 = repo.claim_chunk(session, chunk.id, job2_id, lease_seconds=300)
    assert claimed2 is False

    # 4. Manually expire lease
    c1.lease_until = datetime.now(timezone.utc) - timedelta(seconds=10)
    session.commit()

    # 5. Job 2 attempts claim on expired lease -> Success
    claimed3 = repo.claim_chunk(session, chunk.id, job2_id, lease_seconds=300)
    assert claimed3 is True

    c2 = repo.get_by_identity(session, project_id, chapter_id, 1)
    assert c2.job_id == job2_id


def test_mark_conflict(sync_session):
    session, project_id, chapter_id = sync_session
    repo = ChunkRepository()

    chunk = repo.upsert_chunk(
        session=session,
        project_id=project_id,
        chapter_id=chapter_id,
        chunk_index=2,
        source_hash="hash2",
        source_text="Old text",
        translated_text="Teks lama",
        status="COMPLETED",
    )

    repo.mark_conflict(session, chunk.id)
    reloaded = repo.get_by_identity(session, project_id, chapter_id, 2)
    assert reloaded.status == "CONFLICT"
    assert reloaded.translated_text is None
