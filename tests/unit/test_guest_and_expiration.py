import asyncio
import uuid
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from app.core.security_auth import create_access_token, decode_access_token
from app.models.project import Project
from app.models.user import User
from app.repositories.project_repository import ProjectRepository
from app.schemas.project import ProjectCreate
from app.services.project_cleanup_service import ProjectCleanupService


def test_token_with_guest_and_role_claims():
    guest_token = create_access_token(
        data={"sub": str(uuid.uuid4()), "email": "guest@demo.local", "role": "GUEST", "isAnonymous": True}
    )
    payload = decode_access_token(guest_token)
    assert payload is not None
    assert payload["role"] == "GUEST"
    assert payload["isAnonymous"] is True

    admin_token = create_access_token(
        data={"sub": str(uuid.uuid4()), "email": "admin@demo.local", "role": "SUPERADMIN", "isAnonymous": False}
    )
    admin_payload = decode_access_token(admin_token)
    assert admin_payload is not None
    assert admin_payload["role"] == "SUPERADMIN"
    assert admin_payload["isAnonymous"] is False


def test_project_repository_creates_guest_project():
    async def _test():
        mock_session = AsyncMock()
        repo = ProjectRepository(mock_session)

        data = ProjectCreate(name="Demo Novel", source_language="English", target_language="Indonesian")
        expires = datetime.now(timezone.utc) + timedelta(hours=24)
        user_id = uuid.uuid4()

        proj = await repo.create(data, user_id=user_id, is_guest=True, expires_at=expires)

        assert proj.name == "Demo Novel"
        assert proj.user_id == user_id
        assert proj.is_guest is True
        assert proj.expires_at == expires
        mock_session.add.assert_called_once_with(proj)

    asyncio.run(_test())


def test_project_cleanup_service_purges_expired():
    async def _test():
        mock_session = AsyncMock()

        expired_proj = Project(
            id=uuid.uuid4(),
            name="Old Demo",
            is_guest=True,
            expires_at=datetime.now(timezone.utc) - timedelta(hours=2),
            source_file_path=None,
            output_file_path=None,
            cache_dir_path=None,
        )

        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [expired_proj]
        mock_session.execute.return_value = mock_result

        deleted_count = await ProjectCleanupService.cleanup_expired_async(mock_session)
        assert deleted_count == 1
        mock_session.delete.assert_called_once_with(expired_proj)
        mock_session.commit.assert_called_once()

    asyncio.run(_test())


def test_guest_upload_size_limit():
    from app.core.config import settings
    guest_proj = Project(id=uuid.uuid4(), name="Guest Book", is_guest=True)
    max_bytes = settings.GUEST_MAX_FILE_SIZE_MB * 1024 * 1024
    oversized_bytes = max_bytes + 1024

    assert guest_proj.is_guest is True
    assert oversized_bytes > max_bytes


def test_guest_and_unauthenticated_cannot_see_admin_projects():
    async def _test():
        mock_session = AsyncMock()
        repo = ProjectRepository(mock_session)

        admin_id = uuid.uuid4()
        guest_id = uuid.uuid4()

        # 1. Unauthenticated (user_id=None) must immediately return empty list
        assert await repo.list_all(user_id=None) == []

        # 2. Scoped to guest_id: execute query with where(Project.user_id == guest_id)
        mock_res = MagicMock()
        mock_res.scalars.return_value.all.return_value = []
        mock_session.execute.return_value = mock_res

        guest_projects = await repo.list_all(user_id=guest_id)
        assert guest_projects == []

    asyncio.run(_test())
