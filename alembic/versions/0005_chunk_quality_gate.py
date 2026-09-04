"""add quality gate and refusal columns to translation_chunks

Revision ID: 0005_chunk_quality_gate
Revises: 0004_extraction_engine
Create Date: 2026-09-04 01:25:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

# revision identifiers, used by Alembic.
revision: str = '0005_chunk_quality_gate'
down_revision: Union[str, None] = '0004_extraction_engine'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    columns = [c['name'] for c in insp.get_columns('translation_chunks')]

    if 'quality_status' not in columns:
        op.add_column('translation_chunks', sa.Column('quality_status', sa.String(length=50), nullable=False, server_default='PASS'))
        op.create_index(op.f('ix_translation_chunks_quality_status'), 'translation_chunks', ['quality_status'], unique=False)
        
    if 'quality_issues' not in columns:
        op.add_column('translation_chunks', sa.Column('quality_issues', sa.JSON(), nullable=True))

    if 'raw_response' not in columns:
        op.add_column('translation_chunks', sa.Column('raw_response', sa.Text(), nullable=True))

    if 'failure_reason' not in columns:
        op.add_column('translation_chunks', sa.Column('failure_reason', sa.String(length=100), nullable=True))


def downgrade() -> None:
    op.drop_column('translation_chunks', 'failure_reason')
    op.drop_column('translation_chunks', 'raw_response')
    op.drop_column('translation_chunks', 'quality_issues')
    op.drop_index(op.f('ix_translation_chunks_quality_status'), table_name='translation_chunks')
    op.drop_column('translation_chunks', 'quality_status')
