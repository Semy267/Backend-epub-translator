import pytest
import uuid
import json
import io
from fastapi import UploadFile
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from app.models.base import Base
from app.models.project import Project
from app.api.glossary import export_glossary, import_glossary
from app.schemas.glossary import GlossaryCreate
from app.repositories.glossary_repository import GlossaryRepository


@pytest.fixture
def anyio_backend():
    return 'asyncio'


@pytest.fixture
async def async_session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    
    async_session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with async_session_factory() as session:
        # Seed project
        p = Project(id=uuid.uuid4(), name="Test Project")
        session.add(p)
        await session.commit()
        yield session, p.id


@pytest.mark.anyio
async def test_export_glossary_csv_and_json(async_session):
    session, project_id = async_session
    repo = GlossaryRepository(session)

    await repo.create(project_id, GlossaryCreate(source_term="Master", target_term="Tuan", description="Title"))
    await repo.create(project_id, GlossaryCreate(source_term="Guild", target_term="Persekutuan", description="Org"))
    await session.commit()

    # Test CSV Export
    resp_csv = await export_glossary(project_id, format="csv", db=session)
    assert resp_csv.media_type == "text/csv"
    csv_text = resp_csv.body.decode("utf-8")
    assert "source_term,target_term,description,enabled" in csv_text
    assert "Master,Tuan,Title,true" in csv_text

    # Test JSON Export
    resp_json = await export_glossary(project_id, format="json", db=session)
    assert resp_json.media_type == "application/json"
    json_data = json.loads(resp_json.body.decode("utf-8"))
    assert len(json_data) == 2
    sources = [item["source_term"] for item in json_data]
    assert "Master" in sources and "Guild" in sources


@pytest.mark.anyio
async def test_import_glossary_csv(async_session):
    session, project_id = async_session

    csv_content = """source_term,target_term,description,enabled
Master,Tuan,Character title,true
Guild,Persekutuan,Fantasy org,true
Master,Guru,Updated title,true
,Empty,Empty,true
"""
    file_obj = UploadFile(filename="test.csv", file=io.BytesIO(csv_content.encode("utf-8-sig")))

    res = await import_glossary(project_id, file=file_obj, db=session)
    assert res["imported"] == 2  # Master (updated from duplicate) and Guild
    assert len(res["warnings"]) >= 2  # Empty row warning & duplicate row warning

    # Verify database content
    repo = GlossaryRepository(session)
    entries = await repo.list_by_project(project_id)
    entry_map = {e.source_term: e.target_term for e in entries}
    assert entry_map["Master"] == "Guru"  # Last duplicate wins
    assert entry_map["Guild"] == "Persekutuan"
