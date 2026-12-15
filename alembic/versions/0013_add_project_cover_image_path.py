"""add cover_image_path to projects

Revision ID: 0013_project_cover_image
Revises: 0012_guest_and_expiration
Create Date: 2026-12-15 19:40:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision: str = "0013_project_cover_image"
down_revision: Union[str, None] = "0012_guest_and_expiration"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    cols = [c["name"] for c in insp.get_columns("projects")]
    if "cover_image_path" not in cols:
        op.add_column("projects", sa.Column("cover_image_path", sa.Text(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    cols = [c["name"] for c in insp.get_columns("projects")]
    if "cover_image_path" in cols:
        op.drop_column("projects", "cover_image_path")
