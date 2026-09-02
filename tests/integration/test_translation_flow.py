import io
import zipfile
import pytest
from pathlib import Path
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from app.main import app
from app.core.database import get_async_db
from app.models.base import Base


def create_sample_epub_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr(
            "META-INF/container.xml",
            '<?xml version="1.0"?>'
            '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '  <rootfiles>'
            '    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
            "  </rootfiles>"
            "</container>",
        )
        zf.writestr(
            "OEBPS/content.opf",
            '<?xml version="1.0"?>'
            '<package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
            '  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
            "    <dc:title>Sample Fantasy Book</dc:title>"
            "    <dc:creator>John Doe</dc:creator>"
            "    <dc:language>en</dc:language>"
            "  </metadata>"
            "  <manifest>"
            '    <item id="ch1" href="chapter1.xhtml" media-type="application/xhtml+xml"/>'
            "  </manifest>"
            "  <spine>"
            '    <itemref idref="ch1"/>'
            "  </spine>"
            "</package>",
        )
        zf.writestr(
            "OEBPS/chapter1.xhtml",
            '<?xml version="1.0"?><html><body><h1>Chapter One</h1><p>John entered the guild.</p></body></html>',
        )
    return buf.getvalue()


test_async_engine = create_async_engine(
    "sqlite+aiosqlite:///:memory:",
    connect_args={"check_same_thread": False},
    echo=False,
)

TestAsyncSessionLocal = async_sessionmaker(
    bind=test_async_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def override_get_async_db():
    async with TestAsyncSessionLocal() as session:
        yield session


@pytest.fixture(autouse=True)
async def prepare_db():
    app.dependency_overrides[get_async_db] = override_get_async_db
    async with test_async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with test_async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_full_project_workflow():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Create project
        resp = await client.post(
            "/api/projects",
            json={
                "name": "Sample Fantasy Book",
                "description": "Test description",
                "source_language": "English",
                "target_language": "Indonesian",
                "submit_kind": "REPLACE",
                "custom_instructions": "Translate naturally into Indonesian.",
            },
        )
        assert resp.status_code == 201
        project_data = resp.json()
        project_id = project_data["id"]
        assert project_data["status"] == "DRAFT"

        # 2. Upload EPUB
        epub_bytes = create_sample_epub_bytes()
        upload_resp = await client.post(
            f"/api/projects/{project_id}/upload",
            files={"file": ("sample.epub", epub_bytes, "application/epub+zip")},
        )
        assert upload_resp.status_code == 200
        uploaded_project = upload_resp.json()
        assert uploaded_project["status"] == "READY"
        assert uploaded_project["epub_metadata"]["title"] == "Sample Fantasy Book"

        # 3. List chapters
        ch_resp = await client.get(f"/api/projects/{project_id}/chapters")
        assert ch_resp.status_code == 200
        chapters = ch_resp.json()
        assert len(chapters) == 1
        assert chapters[0]["title"] == "Chapter One"
        chapter_id = chapters[0]["id"]

        # 4. Add glossary entry
        g_resp = await client.post(
            f"/api/projects/{project_id}/glossary",
            json={
                "source_term": "guild",
                "target_term": "persekutuan",
                "description": "fantasy guild",
                "enabled": True,
            },
        )
        assert g_resp.status_code == 201
        assert g_resp.json()["target_term"] == "persekutuan"

        # 5. Preview chapter before translation
        prev_resp = await client.get(f"/api/projects/{project_id}/chapters/{chapter_id}/preview")
        assert prev_resp.status_code == 200
        preview = prev_resp.json()
        assert preview["translation_available"] is False
        assert "Chapter One" in preview["original_html"]
        assert preview["translated_html"] is None
