import uuid
import pytest
from app.models.glossary_entry import GlossaryEntry
from app.services.embedding_service import (
    EmbeddingService,
    cosine_similarity,
    deterministic_hash_embedding,
)
from app.services.semantic_tm_service import SemanticTMService
from app.services.translation_service import build_user_prompt
from app.core.database_sync import SyncSessionLocal
from app.models.project import Project


def test_cosine_similarity_math():
    v1 = [1.0, 0.0, 0.0]
    v2 = [1.0, 0.0, 0.0]
    assert pytest.approx(cosine_similarity(v1, v2), 0.001) == 1.0

    v_ortho = [0.0, 1.0, 0.0]
    assert pytest.approx(cosine_similarity(v1, v_ortho), 0.001) == 0.0

    v_opp = [-1.0, 0.0, 0.0]
    assert pytest.approx(cosine_similarity(v1, v_opp), 0.001) == -1.0

    assert cosine_similarity([], [1.0]) == 0.0
    assert cosine_similarity([0.0, 0.0], [0.0, 0.0]) == 0.0


def test_deterministic_embedding_similarity():
    s1 = "The brave warrior drew his enchanted sword from the scabbard."
    s2 = "The brave warrior swung his enchanted sword at the monster."
    s_diff = "A sweet chocolate pastry was served with fresh cold milk."

    e1 = deterministic_hash_embedding(s1)
    e2 = deterministic_hash_embedding(s2)
    e_diff = deterministic_hash_embedding(s_diff)

    sim_high = cosine_similarity(e1, e2)
    sim_low = cosine_similarity(e1, e_diff)

    assert sim_high > 0.50
    assert sim_low < 0.25
    assert sim_high > sim_low


def test_semantic_tm_service_save_and_retrieve():
    service = SemanticTMService()
    project_id = uuid.uuid4()

    with SyncSessionLocal() as session:
        # Create a mock project
        proj = Project(
            id=project_id,
            name="Semantic TM Novel",
            source_language="English",
            target_language="Indonesian",
        )
        session.add(proj)
        session.commit()

        # Save semantic translation pairs
        service.save_semantic_entry(
            session=session,
            project_id=project_id,
            source_language="English",
            target_language="Indonesian",
            source_text="The ancient castle stood atop the dark stormy cliff.",
            translated_text="Kastil kuno itu berdiri di atas tebing gelap berbadai.",
        )

        service.save_semantic_entry(
            session=session,
            project_id=project_id,
            source_language="English",
            target_language="Indonesian",
            source_text="She drank a cup of hot herbal tea in the kitchen.",
            translated_text="Dia meminum secangkir teh herbal panas di dapur.",
        )

        # Query with similar context
        query_cliff = "The grand ancient castle rested on the stormy cliff."
        matches = service.find_similar(
            session=session,
            project_id=project_id,
            source_language="English",
            target_language="Indonesian",
            query_text=query_cliff,
            limit=1,
            min_similarity=0.45,
            global_tm_enabled=False,
        )

        assert len(matches) == 1
        assert "Kastil kuno" in matches[0]["translated_text"]
        assert matches[0]["similarity"] >= 0.45

        # Query completely unrelated text
        matches_unrelated = service.find_similar(
            session=session,
            project_id=project_id,
            source_language="English",
            target_language="Indonesian",
            query_text="Superconductor quantum computing hardware test.",
            limit=3,
            min_similarity=0.85,
            global_tm_enabled=False,
        )
        assert len(matches_unrelated) == 0


def test_user_prompt_builder_with_semantic_references():
    glossary = [
        GlossaryEntry(
            id=uuid.uuid4(),
            project_id=uuid.uuid4(),
            source_term="Mana",
            target_term="Mana",
            description="Magic power",
            enabled=True,
        )
    ]

    semantic_refs = [
        {
            "source_text": "The dragon roared fiercely.",
            "translated_text": "Naga itu mengaum dengan dahsyat.",
            "similarity": 0.88,
        }
    ]

    prompt = build_user_prompt(
        custom_instructions="Use formal fantasy tone.",
        entries=glossary,
        semantic_references=semantic_refs,
    )

    assert prompt is not None
    assert "Terminology / Glossary:" in prompt
    assert "- Mana → Mana (Magic power)" in prompt
    assert "Relevant Translation Memory References (Similar Context):" in prompt
    assert '- Source: "The dragon roared fiercely."' in prompt
    assert 'Translation: "Naga itu mengaum dengan dahsyat."' in prompt
    assert "Custom Instructions:\nUse formal fantasy tone." in prompt


def test_user_prompt_builder_without_semantic_references():
    prompt = build_user_prompt(
        custom_instructions="Keep concise.",
        entries=[],
        semantic_references=None,
    )
    assert prompt == "Keep concise."
    assert "Relevant Translation Memory References" not in prompt
