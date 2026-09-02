from collections.abc import Generator
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from app.core.config import settings

# Use DATABASE_SYNC_URL, or fall back to DATABASE_URL
sync_url = settings.DATABASE_SYNC_URL or settings.DATABASE_URL
if sync_url.startswith("postgres://"):
    sync_url = sync_url.replace("postgres://", "postgresql+psycopg2://", 1)
elif sync_url.startswith("postgresql://") and not sync_url.startswith("postgresql+"):
    sync_url = sync_url.replace("postgresql://", "postgresql+psycopg2://", 1)
elif sync_url.startswith("postgresql+asyncpg://"):
    sync_url = sync_url.replace("postgresql+asyncpg://", "postgresql+psycopg2://", 1)

connect_args = {}
if sync_url.startswith("sqlite"):
    connect_args["check_same_thread"] = False

sync_engine = create_engine(
    sync_url,
    connect_args=connect_args,
    echo=False,
)

SyncSessionLocal = sessionmaker(
    bind=sync_engine,
    class_=Session,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


def get_sync_db() -> Generator[Session, None, None]:
    session = SyncSessionLocal()
    try:
        yield session
    finally:
        session.close()
