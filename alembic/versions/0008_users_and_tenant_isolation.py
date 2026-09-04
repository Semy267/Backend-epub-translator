"""create users table and tenant isolation foreign key

Revision ID: 0008_users_and_tenant_isolation
Revises: 0007_chunk_revisions
Create Date: 2026-09-04 02:30:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

# revision identifiers, used by Alembic.
revision: str = '0008_users_and_tenant_isolation'
down_revision: Union[str, None] = '0007_chunk_revisions'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    # 1. Create users table
    tables = insp.get_table_names()
    if 'users' not in tables:
        op.create_table(
            'users',
            sa.Column('id', sa.UUID(), primary_key=True),
            sa.Column('email', sa.String(length=255), nullable=False),
            sa.Column('hashed_password', sa.String(length=255), nullable=False),
            sa.Column('full_name', sa.String(length=255), nullable=True),
            sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index('ix_users_email', 'users', ['email'], unique=True)

    # 2. Add foreign key and index to projects.user_id if not present
    existing_indexes = [idx['name'] for idx in insp.get_indexes('projects')]
    if 'ix_projects_user_id' not in existing_indexes:
        op.create_index('ix_projects_user_id', 'projects', ['user_id'])

    # Safely add FK constraint
    existing_fks = [fk['name'] for fk in insp.get_foreign_keys('projects')]
    if 'fk_projects_user_id_users' not in existing_fks:
        op.create_foreign_key(
            'fk_projects_user_id_users',
            'projects',
            'users',
            ['user_id'],
            ['id'],
            ondelete='SET NULL'
        )


def downgrade() -> None:
    op.drop_constraint('fk_projects_user_id_users', 'projects', type_='foreignkey')
    op.drop_index('ix_projects_user_id', table_name='projects')
    op.drop_table('users')
