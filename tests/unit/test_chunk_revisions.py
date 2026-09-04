import uuid
import pytest
from unittest.mock import AsyncMock, MagicMock
from app.models.chapter import Chapter
from app.models.translation_chunk import TranslationChunk
from app.models.chunk_revision import ChunkRevision
from app.repositories.revision_repository import RevisionRepository


@pytest.mark.anyio
async def test_create_chunk_revision_sequence_and_immutability():
    project_id = uuid.uuid4()
    chapter_id = uuid.uuid4()
    chunk_id = uuid.uuid4()

    chunk = TranslationChunk(
        id=chunk_id,
        project_id=project_id,
        chapter_id=chapter_id,
        chunk_index=0,
        source_hash="hash123",
        source_text="The ancient castle stood on the hill.",
        translated_text="Kastil kuno itu berdiri di atas bukit.",  # AI Baseline
        status="COMPLETED",
        has_revisions=False,
    )

    mock_session = AsyncMock()

    # Mock chunk query
    mock_chunk_exec = MagicMock()
    mock_chunk_exec.scalar_one_or_none.return_value = chunk

    # Mock revision count (0 revisions initially)
    mock_count_exec = MagicMock()
    mock_count_exec.scalar.return_value = 0

    mock_session.execute.side_effect = [mock_chunk_exec, mock_count_exec]

    repo = RevisionRepository(mock_session)

    # First manual revision
    rev1 = await repo.create_revision(
        project_id=project_id,
        chapter_id=chapter_id,
        chunk_id=chunk_id,
        revised_text="Benteng kuno itu berdiri tegak di atas bukit.",
        editor_type="USER",
        comment="Ganti kastil menjadi benteng",
    )

    assert rev1.revision_number == 1
    assert rev1.previous_text == "Kastil kuno itu berdiri di atas bukit."
    assert rev1.revised_text == "Benteng kuno itu berdiri tegak di atas bukit."
    assert chunk.has_revisions is True
    # Guardrail 4: Original AI translated_text baseline remains untouched!
    assert chunk.translated_text == "Kastil kuno itu berdiri di atas bukit."


@pytest.mark.anyio
async def test_create_second_revision_tracks_previous():
    project_id = uuid.uuid4()
    chapter_id = uuid.uuid4()
    chunk_id = uuid.uuid4()

    chunk = TranslationChunk(
        id=chunk_id,
        project_id=project_id,
        chapter_id=chapter_id,
        chunk_index=0,
        source_hash="hash123",
        source_text="Hello world.",
        translated_text="Halo dunia.",
        status="COMPLETED",
        has_revisions=True,
    )

    first_rev = ChunkRevision(
        id=uuid.uuid4(),
        project_id=project_id,
        chapter_id=chapter_id,
        chunk_id=chunk_id,
        revision_number=1,
        previous_text="Halo dunia.",
        revised_text="Salam dunia.",
        editor_type="USER",
    )

    mock_session = AsyncMock()

    mock_chunk_exec = MagicMock()
    mock_chunk_exec.scalar_one_or_none.return_value = chunk

    mock_count_exec = MagicMock()
    mock_count_exec.scalar.return_value = 1

    mock_latest_exec = MagicMock()
    mock_latest_exec.scalar_one_or_none.return_value = first_rev

    mock_session.execute.side_effect = [mock_chunk_exec, mock_count_exec, mock_latest_exec]

    repo = RevisionRepository(mock_session)

    rev2 = await repo.create_revision(
        project_id=project_id,
        chapter_id=chapter_id,
        chunk_id=chunk_id,
        revised_text="Selamat pagi dunia.",
        editor_type="USER",
    )

    assert rev2.revision_number == 2
    assert rev2.previous_text == "Salam dunia."
    assert rev2.revised_text == "Selamat pagi dunia."


@pytest.mark.anyio
async def test_get_chapter_chunks_resolves_active_text():
    chapter_id = uuid.uuid4()

    chunk1 = TranslationChunk(
        id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        chapter_id=chapter_id,
        chunk_index=0,
        source_hash="h1",
        source_text="Chapter 1",
        translated_text="Bab 1",
        status="COMPLETED",
        has_revisions=False,
    )

    chunk2 = TranslationChunk(
        id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        chapter_id=chapter_id,
        chunk_index=1,
        source_hash="h2",
        source_text="She took a deep breath.",
        translated_text="Dia mengambil napas dalam.",
        status="COMPLETED",
        has_revisions=True,
    )

    chunk3_refused = TranslationChunk(
        id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        chapter_id=chapter_id,
        chunk_index=2,
        source_hash="h3",
        source_text="[Sensitive passage refused by model]",
        translated_text=None,
        status="REFUSED",
        has_revisions=False,
    )

    rev_for_chunk2 = ChunkRevision(
        id=uuid.uuid4(),
        project_id=chunk2.project_id,
        chapter_id=chapter_id,
        chunk_id=chunk2.id,
        revision_number=1,
        previous_text="Dia mengambil napas dalam.",
        revised_text="Dia menarik napas dalam-dalam.",
    )

    mock_session = AsyncMock()

    mock_chunks_res = MagicMock()
    mock_chunks_res.scalars.return_value.all.return_value = [chunk1, chunk2, chunk3_refused]

    mock_latest_res = MagicMock()
    mock_latest_res.scalar_one_or_none.return_value = rev_for_chunk2

    mock_session.execute.side_effect = [mock_chunks_res, mock_latest_res]

    repo = RevisionRepository(mock_session)
    items = await repo.get_chapter_chunks_with_active_text(chapter_id)

    assert len(items) == 3
    # chunk 1 has no revisions -> active_text is translated_text
    assert items[0]["active_text"] == "Bab 1"
    assert items[0]["latest_revision_number"] == 0

    # chunk 2 has revisions -> active_text is latest revision
    assert items[1]["active_text"] == "Dia menarik napas dalam-dalam."
    assert items[1]["latest_revision_number"] == 1

    # chunk 3 is REFUSED -> active_text preserves source_text
    assert items[2]["active_text"] == "[Sensitive passage refused by model]"
    assert items[2]["latest_revision_number"] == 0
