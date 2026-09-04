import json
import logging
from typing import Any

logger = logging.getLogger(__name__)

GLOSSARY_EXTRACTION_PROMPT = """You are an expert literary and novel localization specialist.
Analyze the following book text sample and extract key terminology that requires consistent translation throughout the novel.

Focus on:
1. Honorifics and titles (e.g., "Young Master", "Elder", "Sect Leader", "Duke")
2. Fantasy / Sci-Fi terms, skills, spells, cultivation realms, or magic systems
3. Special items, artifacts, weapons, or medicinal pills
4. Organizations, clans, sects, guilds, or kingdoms
5. Important locations, cities, continents, or landmarks

Source Language: {source_language}
Target Language: {target_language}

Text Sample:
\"\"\"
{sample_text}
\"\"\"

Return a JSON array of objects with the exact schema:
[
  {{
    "source_term": "Exact term in source text",
    "suggested_translation": "Best natural translation in target language",
    "category": "honorific" | "place" | "item" | "skill" | "organization" | "concept",
    "confidence": 0.95,
    "context": "Short sentence or phrase where it appeared",
    "notes": "Explanation or nuance for translation"
  }}
]
Return ONLY the raw JSON array without markdown formatting or commentary.
"""


def parse_glossary_response(raw_response: str) -> list[dict[str, Any]]:
    """Safely parses JSON array from LLM response text."""
    text = raw_response.strip()
    if text.startswith("```json"):
        text = text[7:]
    elif text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    text = text.strip()

    try:
        data = json.loads(text)
        if isinstance(data, list):
            valid_items = []
            for item in data:
                if isinstance(item, dict) and "source_term" in item and "suggested_translation" in item:
                    valid_items.append({
                        "source_term": str(item["source_term"]).strip(),
                        "suggested_translation": str(item["suggested_translation"]).strip(),
                        "category": str(item.get("category", "concept")).strip(),
                        "confidence": float(item.get("confidence", 1.0)),
                        "context": str(item.get("context", "")).strip() or None,
                        "notes": str(item.get("notes", "")).strip() or None,
                    })
            return valid_items
    except Exception as exc:
        logger.warning("Failed to parse glossary LLM JSON: %s. Raw snippet: %s", exc, text[:200])
    return []
