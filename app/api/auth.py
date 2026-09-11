import uuid
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_async_db
from app.core.security_auth import create_access_token
from app.core.deps import get_current_user
from app.core.rate_limiter import limiter, get_real_client_ip
from app.core.login_guard import login_guard
from app.models.user import User
from app.schemas.user import UserCreate, UserLogin, UserResponse, TokenResponse
from app.repositories.user_repository import UserRepository

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("3/minute")
async def register(request: Request, data: UserCreate, db: AsyncSession = Depends(get_async_db)):
    repo = UserRepository(db)
    existing = await repo.get_by_email(data.email)
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A user with this email already exists",
        )

    user = await repo.create_user(data)
    await db.commit()
    await db.refresh(user)

    token = create_access_token(data={"sub": str(user.id), "email": user.email})
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        user=UserResponse.model_validate(user),
    )


@router.post("/login", response_model=TokenResponse)
@limiter.limit("5/minute")
async def login(request: Request, data: UserLogin, db: AsyncSession = Depends(get_async_db)):
    client_ip = get_real_client_ip(request)

    # 1. Check if account or IP is locked out
    locked, remaining_seconds = login_guard.is_locked(data.email, client_ip)
    if locked:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                f"Akun atau alamat IP Anda terkunci sementara karena terlalu banyak percobaan login yang gagal. "
                f"Silakan coba lagi dalam {remaining_seconds} detik."
            ),
            headers={"Retry-After": str(remaining_seconds)},
        )

    repo = UserRepository(db)
    user = await repo.authenticate(data.email, data.password)
    if not user:
        now_locked, attempts_or_secs = login_guard.record_failure(data.email, client_ip)
        if now_locked:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f"Terlalu banyak percobaan login yang gagal. Akun/IP Anda telah dikunci sementara selama "
                    f"{attempts_or_secs // 60} menit."
                ),
                headers={"Retry-After": str(attempts_or_secs)},
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Email atau password salah. Sisa percobaan sebelum akun terkunci: {attempts_or_secs}.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
        )

    # Authentication successful, reset failure counter
    login_guard.record_success(data.email, client_ip)

    token = create_access_token(
        data={
            "sub": str(user.id),
            "email": user.email,
            "role": getattr(user, "role", "SUPERADMIN"),
            "isAnonymous": getattr(user, "is_anonymous", False),
        }
    )
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        user=UserResponse.model_validate(user),
    )


@router.post("/guest", response_model=TokenResponse)
@limiter.limit("5/hour")
async def guest_login(request: Request, db: AsyncSession = Depends(get_async_db)):
    """Creates or returns an ephemeral anonymous guest session for portfolio demos."""
    guest_id = uuid.uuid4()
    guest_email = f"guest_{str(guest_id)[:8]}@guest.example.com"
    guest_user = User(
        id=guest_id,
        email=guest_email,
        hashed_password="N/A",
        full_name="Pengunjung Demo",
        role="GUEST",
        is_anonymous=True,
        is_active=True,
    )
    db.add(guest_user)
    await db.commit()
    await db.refresh(guest_user)

    token = create_access_token(
        data={
            "sub": str(guest_user.id),
            "email": guest_user.email,
            "role": "GUEST",
            "isAnonymous": True,
        }
    )
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        user=UserResponse.model_validate(guest_user),
    )


@router.get("/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_user)):
    return UserResponse.model_validate(current_user)
