"""add translation_runs table and foreign keys to chunks, revisions, and jobs

Revision ID: 0010_translation_runs
Revises: 0009_semantic_vector_tm
Create Date: 2026-09-04 04:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

# revision identifiers, used by Alembic.
revision: str = '0010_translation_runs'
down_revision: Union[str, None] = '0009_semantic_vector_tm'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    if not insp.has_table("translation_runs"):
        op.create_table(
            "translation_runs",
            sa.Column("id", sa.UUID(), primary_key=True),
            sa.Column("project_id", sa.UUID(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("job_id", sa.UUID(), sa.ForeignKey("translation_jobs.id", ondelete="SET NULL"), nullable=True),
            sa.Column("type", sa.String(50), nullable=False),
            sa.Column("status", sa.String(50), nullable=False, server_default="QUEUED"),
            sa.Column("model", sa.String(100), nullable=True),
            sa.Column("provider", sa.String(50), nullable=True),
            sa.Column("ignore_tm", sa.Boolean(), nullable=False, server_default="false"),
            sa.Column("use_glossary", sa.Boolean(), nullable=False, server_default="true"),
            sa.Column("use_previous_as_input", sa.Boolean(), nullable=False, server_default="false"),
            sa.Column("custom_instructions", sa.Text(), nullable=True),
            sa.Column("selected_chapter_ids", sa.JSON(), nullable=True),
            sa.Column("input_tokens", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("output_tokens", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("cached_tokens", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_translation_runs_project_id", "translation_runs", ["project_id"])
        op.create_index("ix_translation_runs_job_id", "translation_runs", ["job_id"])
        op.create_index("ix_translation_runs_type", "translation_runs", ["type"])
        op.create_index("ix_translation_runs_status", "translation_runs", ["status"])

    # Add translation_run_id to translation_chunks
    chunk_cols = [c["name"] for c in insp.get_columns("translation_chunks")]
    if "translation_run_id" not in chunk_cols:
        op.add_column(
            "translation_chunks",
            sa.Column("translation_run_id", sa.UUID(), sa.ForeignKey("translation_runs.id", ondelete="SET NULL"), nullable=True),
        )
        op.create_index("ix_translation_chunks_translation_run_id", "translation_chunks", ["translation_run_id"])

    # Add run_id to chunk_revisions
    if insp.has_table("chunk_revisions"):
        rev_cols = [c["name"] for c in insp.get_columns("chunk_revisions")]
        if "run_id" not in rev_cols:
            op.add_column(
                "chunk_revisions",
                sa.Column("run_id", sa.UUID(), sa.ForeignKey("translation_runs.id", ondelete="SET NULL"), nullable=True),
            )
            op.create_index("ix_chunk_revisions_run_id", "chunk_revisions", ["run_id"])

    # Add run_id to translation_jobs
    job_cols = [c["name"] for c in insp.get_columns("translation_jobs")]
    if "run_id" not in job_cols:
        op.add_column(
            "translation_jobs",
            sa.Column("run_id", sa.UUID(), sa.ForeignKey("translation_runs.id", ondelete="SET NULL"), nullable=True),
        )
        op.create_index("ix_translation_jobs_run_id", "translation_jobs", ["run_id"])


def downgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)

    if insp.has_table("translation_jobs"):
        job_cols = [c["name"] for c in insp.get_columns("translation_jobs")]
        if "run_id" in job_cols:
            op.drop_index("ix_translation_jobs_run_id", table_name="translation_jobs")
            op.drop_column("translation_jobs", "run_id")

    if insp.has_table("chunk_revisions"):
        rev_cols = [c["name"] for c in insp.get_columns("chunk_revisions")]
        if "run_id" in rev_cols:
            op.drop_index("ix_chunk_revisions_run_id", table_name="chunk_revisions")
            op.drop_column("chunk_revisions", "run_id")

    if insp.has_table("translation_chunks"):
        chunk_cols = [c["name"] for c in insp.get_columns("translation_chunks")]
        if "translation_run_id" in chunk_cols:
            op.drop_index("ix_translation_chunks_translation_run_id", table_name="translation_chunks")
            op.drop_column("translation_chunks", "translation_run_id")

    if insp.has_table("translation_runs"):
        op.drop_index("ix_translation_runs_status", table_name="translation_runs")
        op.drop_index("ix_translation_runs_type", table_name="translation_runs")
        op.drop_index("ix_translation_runs_job_id", table_name="translation_runs")
        op.drop_index("ix_translation_runs_project_id", table_name="translation_runs")
        op.drop_table("translation_runs")
