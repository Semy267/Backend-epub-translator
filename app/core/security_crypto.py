import base64
import hashlib
from cryptography.fernet import Fernet, InvalidToken
from app.core.config import settings

# Derive a 32-byte url-safe base64 key from configuration
def _get_fernet_instance() -> Fernet:
    raw_key = getattr(settings, "CREDENTIALS_ENCRYPTION_KEY", "") or "default-insecure-dev-key-change-me-in-production!"
    # Ensure key is a 32-byte url-safe base64 encoded string
    derived_bytes = hashlib.sha256(raw_key.encode("utf-8")).digest()
    fernet_key = base64.urlsafe_b64encode(derived_bytes)
    return Fernet(fernet_key)


def encrypt_credential(plain_text: str) -> str:
    """
    Encrypts a sensitive API key using Fernet authenticated symmetric encryption.
    """
    if not plain_text or not plain_text.strip():
        return ""
    fernet = _get_fernet_instance()
    return fernet.encrypt(plain_text.strip().encode("utf-8")).decode("utf-8")


def decrypt_credential(cipher_text: str | None) -> str | None:
    """
    Decrypts an encrypted API key back to plain text in-memory.
    Returns None if cipher_text is empty or invalid.
    """
    if not cipher_text or not cipher_text.strip():
        return None
    try:
        fernet = _get_fernet_instance()
        return fernet.decrypt(cipher_text.strip().encode("utf-8")).decode("utf-8")
    except (InvalidToken, Exception):
        return None


def mask_credential(key: str | None) -> str | None:
    """
    Masks an API key for safe UI display (e.g., 'sk-1234••••••••••••5678').
    Never exposes the full secret.
    """
    if not key or len(key) < 8:
        return None
    prefix = key[:6]
    suffix = key[-4:]
    return f"{prefix}••••••••{suffix}"
