"""phase2 schema additions

Revision ID: 0002_phase2
Revises: 0001_initial
Create Date: 2026-09-02 06:50:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0002_phase2'
down_revision: Union[str, None] = '0001_initial'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Extend chapters table
    op.add_column('chapters', sa.Column('status', sa.String(length=50), nullable=False, server_default='PENDING'))
    op.add_column('chapters', sa.Column('input_tokens', sa.BigInteger(), nullable=False, server_default='0'))
    op.add_column('chapters', sa.Column('cached_input_tokens', sa.BigInteger(), nullable=False, server_default='0'))
    op.add_column('chapters', sa.Column('output_tokens', sa.BigInteger(), nullable=False, server_default='0'))
    op.add_column('chapters', sa.Column('started_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('chapters', sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True))

    # Add global_tm_enabled column to projects table
    op.add_column('projects', sa.Column('global_tm_enabled', sa.Boolean(), nullable=False, server_default='false'))

    # 2. Create translation_chunks table
    op.create_table(
        'translation_chunks',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('project_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('chapter_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('chapters.id', ondelete='CASCADE'), nullable=False),
        sa.Column('job_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('translation_jobs.id', ondelete='SET NULL'), nullable=True),
        sa.Column('chunk_index', sa.Integer(), nullable=False),
        sa.Column('source_hash', sa.String(length=64), nullable=False),
        sa.Column('source_text', sa.Text(), nullable=False),
        sa.Column('translated_text', sa.Text(), nullable=True),
        sa.Column('status', sa.String(length=50), nullable=False, server_default='PENDING'),
        sa.Column('lease_until', sa.DateTime(timezone=True), nullable=True),
        sa.Column('input_tokens', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('cached_input_tokens', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('output_tokens', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('tm_hit', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
    )

    op.create_index('idx_chunks_identity', 'translation_chunks', ['project_id', 'chapter_id', 'chunk_index'], unique=True)
    op.create_index('idx_chunks_source_hash', 'translation_chunks', ['source_hash'])
    op.create_index('idx_chunks_status', 'translation_chunks', ['status'])
    op.execute("CREATE INDEX idx_chunks_lease ON translation_chunks (lease_until) WHERE status = 'TRANSLATING'")

    # 3. Create translation_memory table
    op.create_table(
        'translation_memory',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('project_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=True),
        sa.Column('source_language', sa.String(length=50), nullable=False),
        sa.Column('target_language', sa.String(length=50), nullable=False),
        sa.Column('source_hash', sa.String(length=64), nullable=False),
        sa.Column('source_text', sa.Text(), nullable=False),
        sa.Column('translated_text', sa.Text(), nullable=False),
        sa.Column('use_count', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
    )

    op.execute("""
        CREATE UNIQUE INDEX idx_tm_project_lookup
        ON translation_memory(project_id, source_language, target_language, source_hash)
        WHERE project_id IS NOT NULL;
    """)

    op.execute("""
        CREATE UNIQUE INDEX idx_tm_global_lookup
        ON translation_memory(source_language, target_language, source_hash)
        WHERE project_id IS NULL;
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_tm_global_lookup")
    op.execute("DROP INDEX IF EXISTS idx_tm_project_lookup")
    op.drop_table('translation_memory')
    op.execute("DROP INDEX IF EXISTS idx_chunks_lease")
    op.drop_index('idx_chunks_status', table_name='translation_chunks')
    op.drop_index('idx_chunks_source_hash', table_name='translation_chunks')
    op.drop_index('idx_chunks_identity', table_name='translation_chunks')
    op.drop_table('translation_chunks')
    op.drop_column('projects', 'global_tm_enabled')
    op.drop_column('chapters', 'completed_at')
    op.drop_column('chapters', 'started_at')
    op.drop_column('chapters', 'output_tokens')
    op.drop_column('chapters', 'cached_input_tokens')
    op.drop_column('chapters', 'input_tokens')
    op.drop_column('chapters', 'status')
