"""add guest and expiration to projects and users

Revision ID: 0012_guest_and_expiration
Revises: 0011_chunk_refusal_cols
Create Date: 2026-09-08 19:40:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

# revision identifiers, used by Alembic.
revision: str = '0012_guest_and_expiration'
down_revision: Union[str, None] = '0011_chunk_refusal_cols'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    # 1. Projects table: add is_guest and expires_at
    project_columns = [c['name'] for c in insp.get_columns('projects')]
    if 'is_guest' not in project_columns:
        op.add_column('projects', sa.Column('is_guest', sa.Boolean(), server_default=sa.text('false'), nullable=False))
    if 'expires_at' not in project_columns:
        op.add_column('projects', sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True))

    existing_indexes = [idx['name'] for idx in insp.get_indexes('projects')]
    if 'ix_projects_expires_at' not in existing_indexes:
        op.create_index('ix_projects_expires_at', 'projects', ['expires_at'])

    # 2. Users table: add role and is_anonymous if table exists
    tables = insp.get_table_names()
    if 'users' in tables:
        user_columns = [c['name'] for c in insp.get_columns('users')]
        if 'role' not in user_columns:
            op.add_column('users', sa.Column('role', sa.String(length=50), server_default='SUPERADMIN', nullable=False))
        if 'is_anonymous' not in user_columns:
            op.add_column('users', sa.Column('is_anonymous', sa.Boolean(), server_default=sa.text('false'), nullable=False))


def downgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    existing_indexes = [idx['name'] for idx in insp.get_indexes('projects')]
    if 'ix_projects_expires_at' in existing_indexes:
        op.drop_index('ix_projects_expires_at', table_name='projects')

    project_columns = [c['name'] for c in insp.get_columns('projects')]
    if 'expires_at' in project_columns:
        op.drop_column('projects', 'expires_at')
    if 'is_guest' in project_columns:
        op.drop_column('projects', 'is_guest')

    tables = insp.get_table_names()
    if 'users' in tables:
        user_columns = [c['name'] for c in insp.get_columns('users')]
        if 'is_anonymous' in user_columns:
            op.drop_column('users', 'is_anonymous')
        if 'role' in user_columns:
            op.drop_column('users', 'role')
