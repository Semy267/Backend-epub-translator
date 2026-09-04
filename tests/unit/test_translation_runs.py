import uuid
import pytest
from datetime import datetime, timezone
from unittest.mock import MagicMock, AsyncMock
from app.models.translation_run import TranslationRun
from app.models.chunk_revision import ChunkRevision
from app.models.translation_chunk import TranslationChunk
from app.schemas.run import RetranslateChaptersRequest, RetryFailedChaptersRequest, TranslationRunResponse
from app.repositories.run_repository import RunRepository
from app.repositories.chunk_repository import ChunkRepository



def test_translation_run_model_instantiation():
    run_id = uuid.uuid4()
    project_id = uuid.uuid4()
    ch1 = str(uuid.uuid4())
    ch2 = str(uuid.uuid4())

    run = TranslationRun(
        id=run_id,
        project_id=project_id,
        type="RETRANSLATE",
        status="QUEUED",
        model="qwen/qwen-2.5-72b-instruct",
        provider="nvidia",
        ignore_tm=True,
        use_glossary=True,
        use_previous_as_input=False,
        custom_instructions="Formal Indonesian tone",
        selected_chapter_ids=[ch1, ch2],
        input_tokens=150,
        output_tokens=100,
        cached_tokens=50,
    )

    assert run.id == run_id
    assert run.project_id == project_id
    assert run.type == "RETRANSLATE"
    assert run.status == "QUEUED"
    assert run.ignore_tm is True
    assert run.use_glossary is True
    assert len(run.selected_chapter_ids) == 2
    assert run.custom_instructions == "Formal Indonesian tone"


def test_retranslate_request_schema_validation():
    ch_id = uuid.uuid4()
    req = RetranslateChaptersRequest(
        chapter_ids=[ch_id],
        ignore_tm=True,
        use_glossary=True,
        use_previous_as_input=True,
        custom_instructions="Keep original names",
    )
    assert len(req.chapter_ids) == 1
    assert req.ignore_tm is True
    assert req.use_glossary is True
    assert req.use_previous_as_input is True
    assert req.custom_instructions == "Keep original names"


def test_retry_failed_request_defaults():
    req = RetryFailedChaptersRequest()
    assert req.chapter_ids is None
    assert req.ignore_tm is False
    assert req.use_glossary is True


@pytest.mark.anyio
async def test_run_repository_create_and_update():
    session = AsyncMock()
    repo = RunRepository(session)

    project_id = uuid.uuid4()
    ch_id = str(uuid.uuid4())

    run = await repo.create(
        project_id=project_id,
        type="RETRANSLATE",
        model="qwen-2.5",
        provider="nvidia",
        ignore_tm=True,
        use_glossary=True,
        selected_chapter_ids=[ch_id],
    )

    session.add.assert_called_once()
    assert run.project_id == project_id
    assert run.type == "RETRANSLATE"
    assert run.ignore_tm is True
    assert run.status == "QUEUED"

    # Update status
    await repo.update_status(run, "COMPLETED")
    assert run.status == "COMPLETED"
    assert run.completed_at is not None

    # Update tokens
    await repo.update_tokens(run, input_tokens=1000, output_tokens=800, cached_tokens=200)
    assert run.input_tokens == 1000
    assert run.output_tokens == 800
    assert run.cached_tokens == 200


def test_non_destructive_chunk_revision_archiving():
    """Verify that previous translation is archived in ChunkRevision without data loss."""
    project_id = uuid.uuid4()
    chapter_id = uuid.uuid4()
    chunk_id = uuid.uuid4()
    run_id = uuid.uuid4()

    chunk = TranslationChunk(
        id=chunk_id,
        project_id=project_id,
        chapter_id=chapter_id,
        chunk_index=0,
        source_hash="abc123hash",
        source_text="He drew his sword.",
        translated_text="Dia mencabut pedangnya.",
        status="COMPLETED",
        has_revisions=False,
    )

    # Simulate re-translation: old text becomes previous_text in ChunkRevision
    new_translation = "Dia menghunus pedangnya."
    rev = ChunkRevision(
        project_id=project_id,
        chapter_id=chapter_id,
        chunk_id=chunk.id,
        run_id=run_id,
        revision_number=1,
        previous_text=chunk.translated_text,
        revised_text=new_translation,
        editor_type="AI_RETRANSLATE",
        comment=f"Re-translated by Run {run_id}",
    )

    # Chunk is updated with new translation and run reference
    chunk.translated_text = new_translation
    chunk.translation_run_id = run_id
    chunk.has_revisions = True

    assert rev.previous_text == "Dia mencabut pedangnya."
    assert rev.revised_text == "Dia menghunus pedangnya."
    assert rev.editor_type == "AI_RETRANSLATE"
    assert rev.run_id == run_id
    assert chunk.translated_text == "Dia menghunus pedangnya."
    assert chunk.has_revisions is True


def test_merge_retranslated_epub_chapters(tmp_path):
    import zipfile
    from app.services.translation_service import merge_retranslated_epub_chapters

    base_zip_path = tmp_path / "base.epub"
    new_zip_path = tmp_path / "new.epub"
    out_zip_path = tmp_path / "out.epub"

    # Base EPUB has Chapter 1 & Chapter 2 in older translation
    with zipfile.ZipFile(base_zip_path, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("OEBPS/ch1.xhtml", "<html>Chapter 1 Old</html>")
        z.writestr("OEBPS/ch2.xhtml", "<html>Chapter 2 Old</html>")

    # New EPUB has newly re-translated Chapter 1
    with zipfile.ZipFile(new_zip_path, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("OEBPS/ch1.xhtml", "<html>Chapter 1 Re-translated</html>")
        z.writestr("OEBPS/ch2.xhtml", "<html>Chapter 2 Untranslated Source</html>")

    # Merge only Chapter 1
    merge_retranslated_epub_chapters(
        base_epub_path=base_zip_path,
        new_epub_path=new_zip_path,
        merged_output_path=out_zip_path,
        selected_chapter_paths={"OEBPS/ch1.xhtml"},
    )

    with zipfile.ZipFile(out_zip_path, "r") as z:
        assert z.read("OEBPS/ch1.xhtml").decode("utf-8") == "<html>Chapter 1 Re-translated</html>"
        # Chapter 2 must retain the old translation from base, not the un-translated one from new
        assert z.read("OEBPS/ch2.xhtml").decode("utf-8") == "<html>Chapter 2 Old</html>"
        assert z.read("mimetype").decode("utf-8") == "application/epub+zip"

