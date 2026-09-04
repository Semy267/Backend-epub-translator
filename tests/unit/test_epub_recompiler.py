import uuid
import pytest
from unittest.mock import MagicMock, patch
from app.models.project import Project
from app.models.translation_chunk import TranslationChunk
from app.models.chunk_revision import ChunkRevision
from app.services.epub_recompiler import EpubRecompiler
from app.services.tm_service import compute_source_hash


def test_recompiler_missing_project_raises_value_error():
    recompiler = EpubRecompiler(MagicMock())
    with patch("app.services.epub_recompiler.SyncSessionLocal") as mock_session_factory:
        session = MagicMock()
        mock_session_factory.return_value.__enter__.return_value = session
        session.execute.return_value.scalar_one_or_none.return_value = None

        with pytest.raises(ValueError, match="not found"):
            recompiler.recompile(uuid.uuid4())


def test_recompiler_missing_chunks_raises_value_error():
    recompiler = EpubRecompiler(MagicMock())
    with patch("app.services.epub_recompiler.SyncSessionLocal") as mock_session_factory:
        session = MagicMock()
        mock_session_factory.return_value.__enter__.return_value = session
        
        proj = Project(
            id=uuid.uuid4(),
            name="Book Without Chunks",
            source_file_path="sources/test.epub",
        )
        session.execute.return_value.scalar_one_or_none.return_value = proj
        session.execute.return_value.scalars.return_value.all.return_value = []

        with pytest.raises(ValueError, match="No translation chunks found"):
            recompiler.recompile(proj.id)


def test_recompiler_builds_active_map_and_calls_translate():
    mock_storage = MagicMock()
    mock_storage.get_path.return_value = "/fake/storage/source.epub"
    mock_storage.get_temp_path.return_value = MagicMock()
    mock_storage.save_output.return_value = "outputs/recompiled_book.epub"

    project_id = uuid.uuid4()
    proj = Project(
        id=project_id,
        name="Revised Book",
        source_file_path="sources/source.epub",
        target_language="Indonesian",
        submit_kind="REPLACE",
        llm_provider="openai",
        llm_model="gpt-4o",
    )

    src_text1 = "Once upon a time in a faraway realm."
    src_text2 = "A knight drew his gleaming sword."

    chunk1 = TranslationChunk(
        id=uuid.uuid4(),
        project_id=project_id,
        chapter_id=uuid.uuid4(),
        chunk_index=0,
        source_hash=compute_source_hash(src_text1),
        source_text=src_text1,
        translated_text="Dahulu kala di kerajaan yang jauh.",
        has_revisions=True,
        status="COMPLETED",
    )

    chunk2 = TranslationChunk(
        id=uuid.uuid4(),
        project_id=project_id,
        chapter_id=uuid.uuid4(),
        chunk_index=1,
        source_hash=compute_source_hash(src_text2),
        source_text=src_text2,
        translated_text="Seorang ksatria mencabut pedangnya yang berkilau.",
        has_revisions=False,
        status="COMPLETED",
    )

    rev_chunk1 = ChunkRevision(
        id=uuid.uuid4(),
        project_id=project_id,
        chapter_id=chunk1.chapter_id,
        chunk_id=chunk1.id,
        revision_number=1,
        previous_text="Dahulu kala di kerajaan yang jauh.",
        revised_text="Alkisah pada suatu zaman di negri antah-berantah.",
    )

    recompiler = EpubRecompiler(mock_storage)

    with patch("app.services.epub_recompiler.SyncSessionLocal") as mock_session_factory, \
         patch("app.services.epub_recompiler.epub_translator.translate") as mock_translate, \
         patch("app.services.epub_recompiler.get_provider_for_project") as mock_get_provider:

        mock_provider = MagicMock()
        mock_get_provider.return_value = mock_provider
        mock_provider.create_llm.return_value = MagicMock()

        session = MagicMock()
        mock_session_factory.return_value.__enter__.return_value = session

        # Setup query responses
        # 1st query: Project
        # 2nd query: Chunks list
        # 3rd query: Latest revision for chunk1
        # 4th query (at end): Project update
        res_proj = MagicMock()
        res_proj.scalar_one_or_none.return_value = proj

        res_chunks = MagicMock()
        res_chunks.scalars.return_value.all.return_value = [chunk1, chunk2]

        res_rev = MagicMock()
        res_rev.scalar_one_or_none.return_value = rev_chunk1

        session.execute.side_effect = [res_proj, res_chunks, res_rev, res_proj]

        final_path = recompiler.recompile(project_id)

        assert final_path == "outputs/recompiled_book.epub"
        assert mock_translate.called is True

        # Verify tm_lookup provided to translate resolves revised text for chunk1
        _, kwargs = mock_translate.call_args
        tm_lookup = kwargs.get("tm_lookup")
        assert tm_lookup is not None
        assert tm_lookup(src_text1) == "Alkisah pada suatu zaman di negri antah-berantah."
        assert tm_lookup(src_text2) == "Seorang ksatria mencabut pedangnya yang berkilau."
