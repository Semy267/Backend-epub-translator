import json
import logging
from typing import Any

logger = logging.getLogger(__name__)

CHARACTER_EXTRACTION_PROMPT = """You are an expert literary novel character analyzer.
Analyze the following book text sample and extract all identified characters, their gender, aliases, honorifics, and narrative roles.

Source Language: {source_language}
Target Language: {target_language}

Text Sample:
\"\"\"
{sample_text}
\"\"\"

Return a JSON array of objects with the exact schema:
[
  {{
    "name": "Canonical character name in source text",
    "suggested_translation": "Localized name in target language (or same if untranslated name)",
    "gender": "male" | "female" | "unknown",
    "aliases": ["Alias 1", "Nickname 2"],
    "honorific": "Custom honorific or title used (e.g. Brother, Master, Princess)",
    "role": "protagonist" | "antagonist" | "supporting" | "minor",
    "confidence": 0.95,
    "context": "Short contextual sentence where character appears",
    "notes": "Short background or characteristics"
  }}
]
Return ONLY the raw JSON array without markdown formatting or commentary.
"""


def parse_character_response(raw_response: str) -> list[dict[str, Any]]:
    """Safely parses JSON array of characters from LLM response text."""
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
                if isinstance(item, dict) and "name" in item:
                    valid_items.append({
                        "name": str(item["name"]).strip(),
                        "suggested_translation": str(item.get("suggested_translation") or item["name"]).strip(),
                        "gender": str(item.get("gender", "unknown")).lower().strip(),
                        "aliases": [str(a).strip() for a in item.get("aliases", []) if str(a).strip()],
                        "honorific": str(item.get("honorific", "")).strip() or None,
                        "role": str(item.get("role", "supporting")).strip(),
                        "confidence": float(item.get("confidence", 1.0)),
                        "context": str(item.get("context", "")).strip() or None,
                        "notes": str(item.get("notes", "")).strip() or None,
                    })
            return valid_items
    except Exception as exc:
        logger.warning("Failed to parse character LLM JSON: %s. Raw snippet: %s", exc, text[:200])
    return []
