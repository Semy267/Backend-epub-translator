import uuid
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_async_db
from app.core.security_auth import decode_access_token
from app.repositories.user_repository import UserRepository
from app.models.user import User

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user_optional(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_async_db),
) -> User | None:
    """
    Returns the authenticated User if valid Bearer token is provided,
    otherwise returns None without raising an HTTP error.
    """
    if not credentials or not credentials.credentials:
        return None

    payload = decode_access_token(credentials.credentials)
    if not payload:
        return None

    user_id_str = str(payload.get("sub") or "")
    if not user_id_str:
        return None

    is_anon = bool(payload.get("isAnonymous") or payload.get("role") == "GUEST" or user_id_str.startswith("guest_"))

    try:
        user_id = uuid.UUID(user_id_str)
    except ValueError:
        user_id = uuid.uuid5(uuid.NAMESPACE_DNS, user_id_str)

    repo = UserRepository(db)
    user = await repo.get_by_id(user_id)
    if user:
        if not user.is_active:
            return None
        return user

    # If anonymous guest is not yet in users table, construct guest user object
    if is_anon:
        guest_user = User(
            id=user_id,
            email=payload.get("email") or f"guest_{str(user_id)[:8]}@demo.local",
            hashed_password="N/A",
            full_name="Pengunjung Demo",
            role="GUEST",
            is_anonymous=True,
            is_active=True,
        )
        try:
            db.add(guest_user)
            await db.flush()
        except Exception:
            # If already exists or rollback, return the in-memory object
            pass
        return guest_user

    return None


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_async_db),
) -> User:
    """
    Enforces authentication. Raises 401 UNAUTHORIZED if invalid/missing.
    """
    user = await get_current_user_optional(credentials, db)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials or user inactive",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


async def require_project_owner(
    project_id: uuid.UUID,
    current_user: User,
    db: AsyncSession,
):
    """Ensures the requested project exists, is not expired, and belongs to current_user."""
    from app.repositories.project_repository import ProjectRepository

    repo = ProjectRepository(db)
    project = await repo.get_by_id(project_id, user_id=current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project
