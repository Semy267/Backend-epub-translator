"""add BYOK provider columns to projects table

Revision ID: 0006_project_byok_providers
Revises: 0005_chunk_quality_gate
Create Date: 2026-09-04 01:30:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

# revision identifiers, used by Alembic.
revision: str = '0006_project_byok_providers'
down_revision: Union[str, None] = '0005_chunk_quality_gate'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    columns = [c['name'] for c in insp.get_columns('projects')]

    if 'llm_provider' not in columns:
        op.add_column('projects', sa.Column('llm_provider', sa.String(length=50), nullable=True))
    if 'llm_model' not in columns:
        op.add_column('projects', sa.Column('llm_model', sa.String(length=100), nullable=True))
    if 'encrypted_api_key' not in columns:
        op.add_column('projects', sa.Column('encrypted_api_key', sa.Text(), nullable=True))
    if 'api_base_url' not in columns:
        op.add_column('projects', sa.Column('api_base_url', sa.String(length=500), nullable=True))


def downgrade() -> None:
    op.drop_column('projects', 'api_base_url')
    op.drop_column('projects', 'encrypted_api_key')
    op.drop_column('projects', 'llm_model')
    op.drop_column('projects', 'llm_provider')
