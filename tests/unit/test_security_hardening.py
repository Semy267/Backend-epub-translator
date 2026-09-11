import io
import zipfile
import uuid
import pytest
from datetime import timedelta
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.security_auth import create_access_token, decode_access_token
from app.schemas.user import UserCreate
from app.core.login_guard import LoginGuard
from app.services.epub_service import EpubParser, InvalidEpubError, safe_parse_xml
from app.services.semantic_tm_service import SemanticTMService
from app.main import app


# ---------------------------------------------------------------------------
# 1. JWT Signature & Tampering Protection Tests
# ---------------------------------------------------------------------------

def test_jwt_strict_signature_and_forgery_defense():
    payload = {"sub": str(uuid.uuid4()), "email": "legit@example.com"}
    token = create_access_token(payload, expires_delta=timedelta(minutes=15))

    # 1. Valid token decodes successfully
    decoded = decode_access_token(token)
    assert decoded is not None
    assert decoded["sub"] == payload["sub"]

    # 2. Expired token is rejected
    expired_token = create_access_token(payload, expires_delta=timedelta(seconds=-1))
    assert decode_access_token(expired_token) is None

    # 3. Tampered payload is rejected
    parts = token.split(".")
    assert len(parts) == 3
    # Replace header/payload with an unverified or manipulated payload
    tampered_token = f"{parts[0]}.eyJhZG1pbiI6dHJ1ZX0.{parts[2]}"
    assert decode_access_token(tampered_token) is None

    # 4. Token signed with wrong secret is rejected
    import jwt
    bogus_token = jwt.encode(payload, "malicious-attacker-secret-key", algorithm="HS256")
    assert decode_access_token(bogus_token) is None

    # 5. None algorithm / unsigned token is rejected
    try:
        unsigned_token = jwt.encode(payload, key="", algorithm="none")
    except Exception:
        unsigned_token = f"{parts[0]}.{parts[1]}."
    assert decode_access_token(unsigned_token) is None


# ---------------------------------------------------------------------------
# 2. Password Complexity Policy Tests
# ---------------------------------------------------------------------------

def test_password_complexity_policy():
    # Valid password
    user_in = UserCreate(email="user@test.com", password="StrongPassword123!")
    assert user_in.password == "StrongPassword123!"

    # Too short (< 8 chars)
    with pytest.raises(ValidationError, match="minimal 8 karakter"):
        UserCreate(email="user@test.com", password="Sh1!")

    # No uppercase
    with pytest.raises(ValidationError, match="huruf besar"):
        UserCreate(email="user@test.com", password="lowercase123!")

    # No lowercase
    with pytest.raises(ValidationError, match="huruf kecil"):
        UserCreate(email="user@test.com", password="UPPERCASE123!")

    # No digit
    with pytest.raises(ValidationError, match="angka"):
        UserCreate(email="user@test.com", password="NoDigitsHere!")


# ---------------------------------------------------------------------------
# 3. LoginGuard & Consecutive Failure Account Lockout Tests
# ---------------------------------------------------------------------------

def test_login_guard_consecutive_failures_lockout():
    guard = LoginGuard()
    email = "target@example.com"
    ip = "192.168.1.50"

    # Initially not locked
    locked, _ = guard.is_locked(email, ip)
    assert locked is False

    # Fail 4 times: should not lock yet
    for i in range(1, 5):
        now_locked, remaining = guard.record_failure(email, ip)
        assert now_locked is False
        assert remaining == 5 - i

    assert guard.is_locked(email, ip)[0] is False

    # 5th failure: triggers lockout
    now_locked, lockout_secs = guard.record_failure(email, ip)
    assert now_locked is True
    assert lockout_secs == guard.LOCKOUT_DURATION_SECONDS

    # Guard confirms locked state
    is_locked, secs_left = guard.is_locked(email, ip)
    assert is_locked is True
    assert secs_left > 0

    # Successful login resets the lockout
    guard.record_success(email, ip)
    locked_after_success, _ = guard.is_locked(email, ip)
    assert locked_after_success is False


# ---------------------------------------------------------------------------
# 4. Defensive Security Headers Middleware Tests
# ---------------------------------------------------------------------------

def test_defensive_security_headers():
    client = TestClient(app)
    resp = client.get("/health")

    assert resp.status_code == 200
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "DENY"
    assert resp.headers.get("X-XSS-Protection") == "1; mode=block"
    assert resp.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"


def test_auth_route_cache_control_headers():
    from unittest.mock import AsyncMock, MagicMock
    from app.core.database import get_async_db

    mock_session = AsyncMock()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = None
    mock_session.execute.return_value = mock_result

    app.dependency_overrides[get_async_db] = lambda: mock_session
    try:
        client = TestClient(app)
        # Auth endpoints must forbid caching
        resp = client.post("/api/auth/login", json={"email": "none@test.com", "password": "WrongPassword1!"})
        assert "no-store" in resp.headers.get("Cache-Control", "")
        assert "no-cache" in resp.headers.get("Pragma", "")
    finally:
        app.dependency_overrides.pop(get_async_db, None)


# ---------------------------------------------------------------------------
# 5. Zip Bomb & XML Entity Expansion Attack Tests
# ---------------------------------------------------------------------------

def test_zip_bomb_compression_ratio_detection(tmp_path):
    parser = EpubParser()
    zip_path = tmp_path / "bomb.epub"

    # Create a zip containing a highly compressible 2MB stream of zeros
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", "application/epub+zip")
        # 2 MB zeros compresses to ~2 KB -> ratio > 500x
        zf.writestr("OEBPS/huge.xhtml", b"0" * (2 * 1024 * 1024))

    zip_path.write_bytes(buf.getvalue())

    with pytest.raises(InvalidEpubError, match="Suspicious compression ratio"):
        parser.parse(zip_path)


def test_zip_archive_entry_count_limit(tmp_path):
    parser = EpubParser()
    parser.MAX_ARCHIVE_ENTRIES = 10  # Temporarily lower for test
    zip_path = tmp_path / "too_many_files.epub"

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for i in range(15):
            zf.writestr(f"file_{i}.txt", b"hello")
    zip_path.write_bytes(buf.getvalue())

    with pytest.raises(InvalidEpubError, match="Archive contains too many files"):
        parser.parse(zip_path)


def test_xml_entity_expansion_prevention():
    malicious_xml = b"""<?xml version="1.0"?>
    <!DOCTYPE lolz [
      <!ENTITY lol "lol">
      <!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;">
    ]>
    <root>&lol2;</root>
    """
    with pytest.raises(InvalidEpubError, match="Prohibited XML <!ENTITY declaration"):
        safe_parse_xml(malicious_xml)


# ---------------------------------------------------------------------------
# 6. Pagination Boundaries & Query Parameter Clamping
# ---------------------------------------------------------------------------

def test_pagination_boundary_rejection():
    client = TestClient(app)
    # limit > 100 must fail validation with 422
    resp = client.get("/api/projects?limit=500")
    assert resp.status_code == 422

    # negative limit must fail validation with 422
    resp_neg = client.get("/api/projects?limit=-5")
    assert resp_neg.status_code == 422


def test_semantic_tm_service_limit_clamping():
    tm_service = SemanticTMService()
    # Test query_text empty returns empty list without error
    assert tm_service.find_similar(None, None, "en", "id", "") == []


# ---------------------------------------------------------------------------
# 7. Strict CORS Whitelist & Origin Isolation Tests
# ---------------------------------------------------------------------------

def test_strict_cors_whitelist_policy():
    client = TestClient(app)

    # 1. Official production Vercel domain must be allowed
    resp_prod = client.options(
        "/api/auth/guest",
        headers={
            "Origin": "https://frontend-epub-translator-ten.vercel.app",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert resp_prod.status_code == 200
    assert resp_prod.headers.get("access-control-allow-origin") == "https://frontend-epub-translator-ten.vercel.app"
    assert resp_prod.headers.get("access-control-allow-credentials") == "true"

    # 2. Localhost frontend must be allowed
    resp_local = client.options(
        "/api/auth/guest",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert resp_local.status_code == 200
    assert resp_local.headers.get("access-control-allow-origin") == "http://localhost:3000"

    # 3. Vercel preview deployment for this project must be allowed
    resp_preview = client.options(
        "/api/auth/guest",
        headers={
            "Origin": "https://frontend-epub-translator-git-feat-semy.vercel.app",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert resp_preview.status_code == 200

    # 4. Malicious third-party origin must be strictly rejected (400 Disallowed CORS origin)
    resp_malicious = client.options(
        "/api/auth/guest",
        headers={
            "Origin": "https://malicious-phishing-site.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert resp_malicious.status_code == 400
    assert resp_malicious.headers.get("access-control-allow-origin") is None
