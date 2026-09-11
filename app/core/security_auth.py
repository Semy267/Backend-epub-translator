import bcrypt
import jwt
from datetime import datetime, timezone, timedelta
from app.core.config import settings


def get_password_hash(password: str) -> str:
    """
    Hashes a plain password with a random bcrypt salt.
    """
    pwd_bytes = password.encode("utf-8")
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(pwd_bytes, salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    Verifies a plain password against the stored bcrypt hash.
    """
    if not plain_password or not hashed_password:
        return False
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except Exception:
        return False


def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    """
    Generates a signed JWT access token with an expiration timestamp.
    """
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict | None:
    """
    Decodes and validates a cryptographically signed JWT access token.
    Returns payload dictionary or None if invalid/expired/tampered.
    Strictly verifies cryptographic signature and expiration.
    """
    if not token:
        return None

    secrets_to_try = [settings.JWT_SECRET_KEY]
    if settings.BETTER_AUTH_SECRET and settings.BETTER_AUTH_SECRET != settings.JWT_SECRET_KEY:
        secrets_to_try.append(settings.BETTER_AUTH_SECRET)

    allowed_algorithms = list(set([settings.JWT_ALGORITHM, "HS256", "HS384", "HS512"]))

    for secret in secrets_to_try:
        try:
            payload = jwt.decode(
                token,
                secret,
                algorithms=allowed_algorithms,
                options={
                    "verify_signature": True,
                    "verify_exp": True,
                    "verify_aud": False,
                    "verify_iss": False,
                },
            )
            return payload
        except jwt.ExpiredSignatureError:
            # Token is expired; immediately reject
            return None
        except jwt.PyJWTError:
            # Signature or decoding failure with this secret; try next
            continue
        except Exception:
            continue

    return None
