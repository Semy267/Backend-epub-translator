"""add chunk revisions table and has_revisions flag

Revision ID: 0007_chunk_revisions
Revises: 0006_project_byok_providers
Create Date: 2026-09-04 02:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

# revision identifiers, used by Alembic.
revision: str = '0007_chunk_revisions'
down_revision: Union[str, None] = '0006_project_byok_providers'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    
    # 1. Add has_revisions to translation_chunks
    chunk_columns = [c['name'] for c in insp.get_columns('translation_chunks')]
    if 'has_revisions' not in chunk_columns:
        op.add_column(
            'translation_chunks',
            sa.Column('has_revisions', sa.Boolean(), server_default=sa.text('false'), nullable=False)
        )

    # 2. Create chunk_revisions table
    tables = insp.get_table_names()
    if 'chunk_revisions' not in tables:
        op.create_table(
            'chunk_revisions',
            sa.Column('id', sa.UUID(), primary_key=True),
            sa.Column('project_id', sa.UUID(), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
            sa.Column('chapter_id', sa.UUID(), sa.ForeignKey('chapters.id', ondelete='CASCADE'), nullable=False),
            sa.Column('chunk_id', sa.UUID(), sa.ForeignKey('translation_chunks.id', ondelete='CASCADE'), nullable=False),
            sa.Column('revision_number', sa.Integer(), nullable=False),
            sa.Column('previous_text', sa.Text(), nullable=True),
            sa.Column('revised_text', sa.Text(), nullable=False),
            sa.Column('editor_type', sa.String(length=50), server_default='USER', nullable=False),
            sa.Column('editor_id', sa.UUID(), nullable=True),
            sa.Column('comment', sa.Text(), nullable=True),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index('ix_chunk_revisions_project_id', 'chunk_revisions', ['project_id'])
        op.create_index('ix_chunk_revisions_chapter_id', 'chunk_revisions', ['chapter_id'])
        op.create_index('ix_chunk_revisions_chunk_id', 'chunk_revisions', ['chunk_id'])


def downgrade() -> None:
    op.drop_table('chunk_revisions')
    op.drop_column('translation_chunks', 'has_revisions')
