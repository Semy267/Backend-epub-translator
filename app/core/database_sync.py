from collections.abc import Generator
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from app.core.config import settings

connect_args = {}
if settings.DATABASE_SYNC_URL.startswith("sqlite"):
    connect_args["check_same_thread"] = False

sync_engine = create_engine(
    settings.DATABASE_SYNC_URL,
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
