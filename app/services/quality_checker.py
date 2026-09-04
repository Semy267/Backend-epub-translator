import re
from typing import Literal

QualityStatus = Literal["PASS", "WARNING", "FAIL"]

# Standard AI safety refusal signatures
REFUSAL_SIGNATURES = [
    r"i can(?:'|’)?t help with that",
    r"i cannot help with that",
    r"i can(?:'|’)?t assist with",
    r"i cannot assist with",
    r"i(?:'|’)?m unable to assist",
    r"i am unable to assist",
    r"i(?:'|’)?m unable to translate",
    r"i cannot translate",
    r"i can(?:'|’)?t translate this",
    r"i(?:'|’)?m sorry,? but i can(?:'|’)?t",
    r"i am sorry,? but i cannot",
    r"as an ai(?: language model)?,? i cannot",
    r"as an ai,? i am unable to",
    r"violates our safety guidelines",
    r"against our safety policies",
]

_REFUSAL_REGEX = re.compile(
    "|".join(f"(?:{sig})" for sig in REFUSAL_SIGNATURES),
    re.IGNORECASE,
)


def detect_refusal(source_text: str, response_text: str | None) -> tuple[bool, str | None]:
    """
    Context-aware model refusal detector.
    
    Returns (is_refusal, reason).
    Prevents false positives if the source book text already contained the phrase
    (e.g., character dialogue: He said, "I can't help with that.").
    """
    if not response_text or not response_text.strip():
        return False, None

    cleaned_response = response_text.strip()
    match = _REFUSAL_REGEX.search(cleaned_response)
    if not match:
        return False, None

    matched_phrase = match.group(0).lower()

    # Contextual check: Did the source text already contain this phrase?
    # If the character in the novel said it, it's not an AI refusal.
    if matched_phrase in source_text.lower():
        # Source text has the phrase, verify if the response is simply a full refusal
        # A true refusal response is typically short and doesn't translate the surrounding text
        if len(cleaned_response) > len(source_text) * 0.5:
            # Response is substantial and source had the phrase -> likely legitimate translated text
            return False, None

    # Length heuristic: AI refusal messages are typically concise standalone rejections
    # If the response is very short (< 300 chars) and matches a refusal signature, it's almost certainly a refusal
    return True, f"Model refusal signature detected: '{matched_phrase}'"


def verify_chunk_integrity(source_text: str, translated_text: str | None) -> tuple[QualityStatus, list[dict]]:
    """
    Evaluates chunk translation integrity before committing as COMPLETED.
    Returns (status, issues) where status is 'PASS', 'WARNING', or 'FAIL'.
    """
    issues = []

    if translated_text is None or not translated_text.strip():
        issues.append({
            "code": "EMPTY_TRANSLATION",
            "severity": "FAIL",
            "message": "Translated text is empty or null",
        })
        return "FAIL", issues

    source_clean = source_text.strip()
    target_clean = translated_text.strip()

    # Check 1: Refusal check
    is_refusal, refusal_reason = detect_refusal(source_clean, target_clean)
    if is_refusal:
        issues.append({
            "code": "MODEL_REFUSAL",
            "severity": "FAIL",
            "message": refusal_reason or "Model refused to translate content",
        })
        return "FAIL", issues

    # Check 2: Severe truncation / dropped text
    # If source is substantial (> 60 chars) and target is suspiciously short (< 20% of source length)
    if len(source_clean) > 60 and len(target_clean) < len(source_clean) * 0.20:
        issues.append({
            "code": "SUSPICIOUS_TRUNCATION",
            "severity": "FAIL",
            "message": f"Target length ({len(target_clean)}) is less than 20% of source ({len(source_clean)})",
        })
        return "FAIL", issues

    # Check 3: Placeholder preservation (e.g. {0}, {1}, __PH_...__)
    source_placeholders = set(re.findall(r"\{[0-9]+\}|__PH_[A-Z0-9_]+__", source_clean))
    target_placeholders = set(re.findall(r"\{[0-9]+\}|__PH_[A-Z0-9_]+__", target_clean))
    missing_placeholders = source_placeholders - target_placeholders
    if missing_placeholders:
        issues.append({
            "code": "MISSING_PLACEHOLDERS",
            "severity": "FAIL",
            "message": f"Placeholders missing in translation: {list(missing_placeholders)}",
        })
        return "FAIL", issues

    # Check 4: HTML / MathML tag balance
    source_tags = set(re.findall(r"</?([a-zA-Z0-9]+)[^>]*>", source_clean))
    target_tags = set(re.findall(r"</?([a-zA-Z0-9]+)[^>]*>", target_clean))
    critical_tags = {"math", "table", "pre", "code"}
    missing_critical_tags = (source_tags & critical_tags) - target_tags
    if missing_critical_tags:
        issues.append({
            "code": "MISSING_CRITICAL_TAGS",
            "severity": "WARNING",
            "message": f"Structural tags present in source but missing in target: {list(missing_critical_tags)}",
        })

    # Determine overall status
    has_fail = any(i["severity"] == "FAIL" for i in issues)
    has_warning = any(i["severity"] == "WARNING" for i in issues)

    if has_fail:
        return "FAIL", issues
    elif has_warning:
        return "WARNING", issues
    return "PASS", issues
