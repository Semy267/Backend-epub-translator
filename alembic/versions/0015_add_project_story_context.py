"""add story_context to projects

Revision ID: 0015_project_story_context
Revises: 0014_translate_illustrations
Create Date: 2026-12-15 20:06:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision: str = "0015_project_story_context"
down_revision: Union[str, None] = "0014_translate_illustrations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    cols = [c["name"] for c in insp.get_columns("projects")]
    if "story_context" not in cols:
        op.add_column("projects", sa.Column("story_context", sa.Text(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    cols = [c["name"] for c in insp.get_columns("projects")]
    if "story_context" in cols:
        op.drop_column("projects", "story_context")
