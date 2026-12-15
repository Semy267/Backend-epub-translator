"""add translate_illustrations to projects

Revision ID: 0014_translate_illustrations
Revises: 0013_project_cover_image
Create Date: 2026-12-15 20:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision: str = "0014_translate_illustrations"
down_revision: Union[str, None] = "0013_project_cover_image"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    cols = [c["name"] for c in insp.get_columns("projects")]
    if "translate_illustrations" not in cols:
        op.add_column(
            "projects",
            sa.Column("translate_illustrations", sa.Boolean(), server_default=sa.false(), nullable=False),
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    cols = [c["name"] for c in insp.get_columns("projects")]
    if "translate_illustrations" in cols:
        op.drop_column("projects", "translate_illustrations")
