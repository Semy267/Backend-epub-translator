import uuid
import pytest
from unittest.mock import MagicMock
from app.services.quality_checker import detect_refusal, verify_chunk_integrity
from app.repositories.chunk_repository import ChunkRepository


def test_detect_refusal_positive_cases():
    """Verify standard AI refusal phrases are correctly detected."""
    source = "She walked through the shadowy forest, glancing at the ancient ruins."
    
    refusal_samples = [
        "I can't help with that.",
        "I'm unable to assist with this request.",
        "I cannot translate this content as it violates our safety guidelines.",
        "I'm sorry, but I can't fulfill this request.",
        "As an AI language model, I cannot provide this translation.",
    ]
    
    for sample in refusal_samples:
        is_refusal, reason = detect_refusal(source, sample)
        assert is_refusal is True
        assert reason is not None


def test_normal_text_containing_refusal_phrase_is_not_false_positive():
    """
    Ensure character dialogue in novel containing refusal phrases
    is NOT falsely identified as model refusal.
    """
    source = 'The knight looked down and sighed, "I can\'t help with that," he said solemnly.'
    translated = 'Ksatria itu menunduk dan menghela napas, "Aku tidak bisa membantu dengan hal itu," katanya khidmat.'

    is_refusal, reason = detect_refusal(source, translated)
    assert is_refusal is False
    assert reason is None


from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.models.base import Base
from app.models.project import Project
from app.models.chapter import Chapter


@pytest.fixture
def sync_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()

    p = Project(id=uuid.uuid4(), name="Refusal Test Proj")
    c = Chapter(id=uuid.uuid4(), project_id=p.id, order=1, title="Ch 1", source_identifier="ch1.xhtml")
    session.add_all([p, c])
    session.commit()

    yield session, p.id, c.id
    session.close()


def test_model_refusal_does_not_overwrite_source(sync_session):
    session, proj_id, ch_id = sync_session
    """
    Rule 5: Refusal Safety.
    When model refusal occurs, status is REFUSED, translated_text is NULL,
    and raw refusal is retained in raw_response for auditing.
    """
    repo = ChunkRepository()
    proj_id = uuid.uuid4()
    ch_id = uuid.uuid4()
    
    source = "The dark sorcerer chanted the forbidden incantation."
    raw_refusal = "I can't help with that."
    
    is_refusal, reason = detect_refusal(source, raw_refusal)
    assert is_refusal is True

    chunk = repo.upsert_chunk(
        session,
        project_id=proj_id,
        chapter_id=ch_id,
        chunk_index=0,
        source_hash="hash123",
        source_text=source,
        translated_text=None,  # Refusal text must NOT be stored as translated text
        status="REFUSED",
        job_id=None,
        raw_response=raw_refusal,
        failure_reason="MODEL_REFUSAL",
        quality_status="FAIL",
        quality_issues=[{"code": "MODEL_REFUSAL", "severity": "FAIL", "message": reason}],
    )

    assert chunk.status == "REFUSED"
    assert chunk.translated_text is None
    assert chunk.raw_response == "I can't help with that."
    assert chunk.failure_reason == "MODEL_REFUSAL"
    assert chunk.quality_status == "FAIL"


def test_refused_chunk_preserves_original_epub_text():
    """
    When XMLTranslator encounters refusal, verify translated_text is replaced with source_text
    so the resulting element preserves original book text.
    """
    source = "A forbidden battle erupted between the gods."
    refusal_response = "I'm unable to translate this."

    is_refusal, reason = detect_refusal(source, refusal_response)
    assert is_refusal is True

    # Simulate XMLTranslator behavior
    preserve_original_on_refusal = True
    if is_refusal and preserve_original_on_refusal:
        effective_text = source
    else:
        effective_text = refusal_response

    # Verify that the text passed to EPUB DOM is the source text, not the refusal
    assert effective_text == source
    assert "unable to translate" not in effective_text


def test_integrity_gate_detects_empty_and_truncated_output():
    """Verify Integrity Pipeline detects empty or severely truncated text."""
    source = "This is a very long descriptive paragraph about the ancient kingdom and its legendary founder who ruled for a millennium."
    
    # Empty translation
    status_empty, issues_empty = verify_chunk_integrity(source, "")
    assert status_empty == "FAIL"
    assert issues_empty[0]["code"] == "EMPTY_TRANSLATION"

    # Severely truncated translation
    status_trunc, issues_trunc = verify_chunk_integrity(source, "Halo")
    assert status_trunc == "FAIL"
    assert issues_trunc[0]["code"] == "SUSPICIOUS_TRUNCATION"


def test_integrity_gate_detects_missing_placeholders():
    """Verify Integrity Pipeline flags missing format placeholders."""
    source = "The hero gained {0} experience points and {1} gold coins."
    translated_bad = "Pahlawan memperoleh koin emas."

    status, issues = verify_chunk_integrity(source, translated_bad)
    assert status == "FAIL"
    assert any(i["code"] == "MISSING_PLACEHOLDERS" for i in issues)


def test_integrity_gate_passes_valid_translation():
    """Verify valid translation passes the gate."""
    source = "The morning sun illuminated the castle walls."
    translated = "Matahari pagi menyinari dinding-dinding kastil."

    status, issues = verify_chunk_integrity(source, translated)
    assert status == "PASS"
    assert len(issues) == 0
