"""add semantic vector columns to translation_memory

Revision ID: 0009_semantic_vector_tm
Revises: 0008_users_and_tenant_isolation
Create Date: 2026-09-04 03:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text

# revision identifiers, used by Alembic.
revision: str = '0009_semantic_vector_tm'
down_revision: Union[str, None] = '0008_users_and_tenant_isolation'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    # 1. Enable pgvector extension if supported on PostgreSQL
    is_postgres = bind.dialect.name == "postgresql"
    vector_available = False
    if is_postgres:
        try:
            bind.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
            vector_available = True
        except Exception:
            # Fallback gracefully if pgvector C-extension is not available on host
            vector_available = False

    # 2. Add embedding_json column for cross-platform vector persistence
    columns = [c['name'] for c in insp.get_columns('translation_memory')]
    if 'embedding_json' not in columns:
        op.add_column('translation_memory', sa.Column('embedding_json', sa.JSON(), nullable=True))

    # 3. Add native vector column if extension is enabled
    if vector_available and 'embedding' not in columns:
        try:
            from pgvector.sqlalchemy import Vector
            op.add_column('translation_memory', sa.Column('embedding', Vector(1536), nullable=True))
        except Exception:
            pass


def downgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    columns = [c['name'] for c in insp.get_columns('translation_memory')]

    if 'embedding' in columns:
        op.drop_column('translation_memory', 'embedding')
    if 'embedding_json' in columns:
        op.drop_column('translation_memory', 'embedding_json')
