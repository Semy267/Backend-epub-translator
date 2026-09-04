import re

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

    # Length heuristic: AI refusal messages are typically concise standalone rejections (< 300 chars)
    return True, f"Model refusal signature detected: '{matched_phrase}'"
