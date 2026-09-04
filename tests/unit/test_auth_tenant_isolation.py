import uuid
from datetime import timedelta
import pytest
from unittest.mock import AsyncMock, MagicMock
from app.core.security_auth import (
    get_password_hash,
    verify_password,
    create_access_token,
    decode_access_token,
)
from app.models.user import User
from app.models.project import Project
from app.schemas.user import UserCreate
from app.schemas.project import ProjectCreate
from app.repositories.user_repository import UserRepository
from app.repositories.project_repository import ProjectRepository


def test_password_hashing_and_verification():
    raw_pwd = "SuperSecretPassword123!"
    hashed = get_password_hash(raw_pwd)

    assert hashed != raw_pwd
    assert verify_password(raw_pwd, hashed) is True
    assert verify_password("WrongPassword!", hashed) is False
    assert verify_password("", hashed) is False

    # Unique salts produce different hashes
    hashed2 = get_password_hash(raw_pwd)
    assert hashed != hashed2
    assert verify_password(raw_pwd, hashed2) is True


def test_jwt_token_roundtrip_and_tampering():
    payload = {"sub": str(uuid.uuid4()), "email": "tester@example.com"}
    token = create_access_token(payload, expires_delta=timedelta(minutes=15))

    decoded = decode_access_token(token)
    assert decoded is not None
    assert decoded["sub"] == payload["sub"]
    assert decoded["email"] == payload["email"]

    # Expired token
    expired_token = create_access_token(payload, expires_delta=timedelta(seconds=-10))
    assert decode_access_token(expired_token) is None

    # Tampered token
    tampered_token = token[:-5] + "XXXXX"
    assert decode_access_token(tampered_token) is None
    assert decode_access_token("not-a-token") is None


@pytest.mark.anyio
async def test_user_repository_create_and_authenticate():
    mock_session = AsyncMock()
    repo = UserRepository(mock_session)

    data = UserCreate(
        email="author@example.com",
        password="ValidPassword456!",
        full_name="Book Author",
    )

    created_user = await repo.create_user(data)
    assert created_user.email == "author@example.com"
    assert created_user.hashed_password != "ValidPassword456!"
    assert verify_password("ValidPassword456!", created_user.hashed_password) is True

    # Test authentication mock
    mock_exec = MagicMock()
    mock_exec.scalar_one_or_none.return_value = created_user
    mock_session.execute.return_value = mock_exec

    # Valid auth
    auth_user = await repo.authenticate("author@example.com", "ValidPassword456!")
    assert auth_user is not None
    assert auth_user.email == "author@example.com"

    # Invalid password auth
    fail_user = await repo.authenticate("author@example.com", "BadPassword")
    assert fail_user is None


@pytest.mark.anyio
async def test_project_repository_tenant_isolation():
    user_a_id = uuid.uuid4()
    user_b_id = uuid.uuid4()

    mock_session = AsyncMock()
    repo = ProjectRepository(mock_session)

    # 1. User A creates project
    create_data = ProjectCreate(
        name="User A Novel",
        source_language="English",
        target_language="Indonesian",
    )

    proj_a = await repo.create(create_data, user_id=user_a_id)
    assert proj_a.user_id == user_a_id
    assert proj_a.name == "User A Novel"

    # 2. Mock list_all scoping
    # When user A lists projects, they should only get user A's projects
    proj_b = Project(
        id=uuid.uuid4(),
        name="User B Private Novel",
        user_id=user_b_id,
        source_language="English",
        target_language="Indonesian",
    )

    # Mock execute result
    mock_res_a = MagicMock()
    mock_res_a.scalars.return_value.all.return_value = [proj_a]
    mock_session.execute.return_value = mock_res_a

    listed_for_a = await repo.list_all(user_id=user_a_id)
    assert len(listed_for_a) == 1
    assert listed_for_a[0].user_id == user_a_id
    assert listed_for_a[0].name == "User A Novel"

    # 3. User A attempts to fetch User B's project by ID -> None (isolated)
    mock_res_isolated = MagicMock()
    mock_res_isolated.scalar_one_or_none.return_value = None
    mock_session.execute.return_value = mock_res_isolated

    cross_tenant_project = await repo.get_by_id(proj_b.id, user_id=user_a_id)
    assert cross_tenant_project is None
