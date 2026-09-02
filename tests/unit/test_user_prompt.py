from app.models.glossary_entry import GlossaryEntry
from app.services.translation_service import build_user_prompt


def test_build_user_prompt_empty():
    prompt = build_user_prompt(None, [])
    assert prompt is None


def test_build_user_prompt_custom_instructions_only():
    prompt = build_user_prompt("Translate naturally into Indonesian.", [])
    assert prompt == "Translate naturally into Indonesian."


def test_build_user_prompt_glossary_only():
    entries = [
        GlossaryEntry(source_term="Master", target_term="Tuan", description="Title", enabled=True),
        GlossaryEntry(source_term="Guild", target_term="Persekutuan", enabled=True),
        GlossaryEntry(source_term="DisabledTerm", target_term="Aman", enabled=False),
    ]
    prompt = build_user_prompt(None, entries)
    assert prompt is not None
    assert "Terminology" in prompt
    assert "Master → Tuan" in prompt
    assert "(Title)" in prompt
    assert "Guild → Persekutuan" in prompt
    assert "DisabledTerm" not in prompt


def test_build_user_prompt_glossary_and_custom_instructions():
    entries = [GlossaryEntry(source_term="Mana", target_term="Mana", enabled=True)]
    prompt = build_user_prompt("Keep character names.", entries)
    assert prompt is not None
    assert "Terminology" in prompt
    assert "Mana → Mana" in prompt
    assert "Keep character names." in prompt
