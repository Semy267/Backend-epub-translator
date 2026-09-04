"""ensure raw_response and failure_reason exist on translation_chunks

Revision ID: 0011_chunk_refusal_cols
Revises: 0010_translation_runs
Create Date: 2026-09-04 09:50:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

# revision identifiers, used by Alembic.
revision: str = '0011_chunk_refusal_cols'
down_revision: Union[str, None] = '0010_translation_runs'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    columns = [c['name'] for c in insp.get_columns('translation_chunks')]

    if 'raw_response' not in columns:
        op.add_column('translation_chunks', sa.Column('raw_response', sa.Text(), nullable=True))

    if 'failure_reason' not in columns:
        op.add_column('translation_chunks', sa.Column('failure_reason', sa.String(length=100), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    columns = [c['name'] for c in insp.get_columns('translation_chunks')]

    if 'failure_reason' in columns:
        op.drop_column('translation_chunks', 'failure_reason')
    if 'raw_response' in columns:
        op.drop_column('translation_chunks', 'raw_response')
