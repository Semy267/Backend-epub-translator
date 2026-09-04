import uuid
from unittest.mock import patch, MagicMock
import pytest
from app.extraction.glossary_extractor import parse_glossary_response
from app.extraction.character_extractor import parse_character_response
from app.extraction.extraction_service import clean_html_to_text, ExtractionService
from app.models.project import Project
from app.models.chapter import Chapter
from app.models.glossary_entry import GlossaryEntry
from app.models.extraction_run import ExtractionRun
from app.models.extracted_candidate_term import ExtractedCandidateTerm
from app.core.database_sync import SyncSessionLocal


def test_clean_html_to_text():
    html = "<p>Hello <span>World!</span> &nbsp; This is a <b>test</b>.</p>"
    clean = clean_html_to_text(html)
    assert clean == "Hello World! This is a test."


def test_parse_glossary_response_markdown():
    raw = """```json
[
  {
    "source_term": "Young Master",
    "suggested_translation": "Tuan Muda",
    "category": "honorific",
    "confidence": 0.95,
    "context": "Yes, Young Master.",
    "notes": "Used when addressing noble youths"
  }
]
```"""
    parsed = parse_glossary_response(raw)
    assert len(parsed) == 1
    assert parsed[0]["source_term"] == "Young Master"
    assert parsed[0]["suggested_translation"] == "Tuan Muda"
    assert parsed[0]["category"] == "honorific"
    assert parsed[0]["confidence"] == 0.95


def test_parse_character_response_markdown():
    raw = """```json
[
  {
    "name": "Lin Xuan",
    "suggested_translation": "Lin Xuan",
    "gender": "male",
    "aliases": ["Xuan'er", "Genius Lin"],
    "honorific": "Young Master",
    "role": "protagonist",
    "confidence": 0.99,
    "notes": "Main character with ancient lineage"
  }
]
```"""
    parsed = parse_character_response(raw)
    assert len(parsed) == 1
    assert parsed[0]["name"] == "Lin Xuan"
    assert parsed[0]["gender"] == "male"
    assert "Xuan'er" in parsed[0]["aliases"]
    assert parsed[0]["role"] == "protagonist"


def test_review_candidate_accept_creates_glossary_entry():
    service = ExtractionService()
    project_id = uuid.uuid4()
    run_id = uuid.uuid4()
    candidate_id = uuid.uuid4()

    with SyncSessionLocal() as session:
        proj = Project(id=project_id, name="Test Novel", source_language="en", target_language="id")
        run = ExtractionRun(id=run_id, project_id=project_id, model="gemini", sample_budget_tokens=4000)
        candidate = ExtractedCandidateTerm(
            id=candidate_id,
            extraction_run_id=run_id,
            project_id=project_id,
            term_type="GLOSSARY",
            source_term="Sky Sword Sect",
            suggested_translation="Sekte Pedang Langit",
            category="organization",
            status="PENDING_REVIEW",
        )
        session.add_all([proj, run, candidate])
        session.commit()

        # Review: ACCEPT
        updated = service.review_candidate(session, candidate_id, action="ACCEPT")
        assert updated is not None
        assert updated.status == "ACCEPTED"
        assert updated.reviewed_at is not None

        # Verify GlossaryEntry was created
        entry = session.query(GlossaryEntry).filter_by(project_id=project_id, source_term="Sky Sword Sect").first()
        assert entry is not None
        assert entry.target_term == "Sekte Pedang Langit"
        assert entry.enabled is True


def test_review_candidate_reject():
    service = ExtractionService()
    project_id = uuid.uuid4()
    run_id = uuid.uuid4()
    candidate_id = uuid.uuid4()

    with SyncSessionLocal() as session:
        proj = Project(id=project_id, name="Test Novel 2", source_language="en", target_language="id")
        run = ExtractionRun(id=run_id, project_id=project_id, model="gemini", sample_budget_tokens=4000)
        candidate = ExtractedCandidateTerm(
            id=candidate_id,
            extraction_run_id=run_id,
            project_id=project_id,
            term_type="GLOSSARY",
            source_term="Common Stone",
            suggested_translation="Batu Biasa",
            status="PENDING_REVIEW",
        )
        session.add_all([proj, run, candidate])
        session.commit()

        # Review: REJECT
        updated = service.review_candidate(session, candidate_id, action="REJECT")
        assert updated is not None
        assert updated.status == "REJECTED"

        # Verify GlossaryEntry was NOT created
        entry = session.query(GlossaryEntry).filter_by(project_id=project_id, source_term="Common Stone").first()
        assert entry is None


def test_execute_extraction_flow():
    service = ExtractionService()
    project_id = uuid.uuid4()
    run_id = uuid.uuid4()

    mock_llm = MagicMock()
    mock_llm.input_tokens = 250
    mock_llm.output_tokens = 120
    # First call is glossary, second call is characters
    mock_llm.translate.side_effect = [
        '[{"source_term": "Dragon Pill", "suggested_translation": "Pil Naga", "category": "item"}]',
        '[{"name": "Elder Yun", "suggested_translation": "Tetua Yun", "gender": "male", "role": "supporting"}]',
    ]

    mock_provider = MagicMock()
    mock_provider.create_llm.return_value = mock_llm

    with SyncSessionLocal() as session:
        proj = Project(id=project_id, name="Cultivation Saga", source_language="zh", target_language="id")
        run = ExtractionRun(id=run_id, project_id=project_id, model="gemini", sample_budget_tokens=4000)
        session.add_all([proj, run])
        session.commit()

    with patch("app.extraction.extraction_service.get_provider", return_value=mock_provider), \
         patch.object(service, "collect_sample_text", return_value="Elder Yun held the legendary Dragon Pill in his hand."):

        with SyncSessionLocal() as session:
            service.execute_extraction(session, run_id)

    with SyncSessionLocal() as session:
        run = session.get(ExtractionRun, run_id)
        assert run is not None
        assert run.status == "COMPLETED"
        assert run.input_tokens == 250
        assert run.output_tokens == 120

        candidates = session.query(ExtractedCandidateTerm).filter_by(extraction_run_id=run_id).all()
        assert len(candidates) == 2
        types = {c.term_type for c in candidates}
        assert "GLOSSARY" in types
        assert "CHARACTER" in types
        for c in candidates:
            assert c.status == "PENDING_REVIEW"

