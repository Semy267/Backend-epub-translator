from collections.abc import AsyncGenerator
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from app.core.config import settings

# Normalize database URL for asyncpg
db_url = settings.DATABASE_URL
if db_url.startswith("postgres://"):
    db_url = db_url.replace("postgres://", "postgresql+asyncpg://", 1)
elif db_url.startswith("postgresql://") and not db_url.startswith("postgresql+"):
    db_url = db_url.replace("postgresql://", "postgresql+asyncpg://", 1)

connect_args = {}

# Supabase / PgBouncer pooler compatibility with asyncpg:
# 1. asyncpg doesn't accept 'pgbouncer' as a valid connection argument
# 2. PgBouncer transaction mode requires statement_cache_size = 0
if "pgbouncer=true" in db_url or ":6543" in db_url:
    connect_args["statement_cache_size"] = 0
    db_url = db_url.replace("?pgbouncer=true", "").replace("&pgbouncer=true", "")

# For SQLite async compatibility
if db_url.startswith("sqlite"):
    connect_args["check_same_thread"] = False

async_engine = create_async_engine(
    db_url,
    connect_args=connect_args,
    echo=False,
)


AsyncSessionLocal = async_sessionmaker(
    bind=async_engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


async def get_async_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()
