"""create extraction_runs and extracted_candidate_terms tables

Revision ID: 0004_extraction_engine
Revises: 0003_notification_outbox
Create Date: 2026-09-04 01:20:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '0004_extraction_engine'
down_revision: Union[str, None] = '0003_notification_outbox'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. extraction_runs table
    op.create_table(
        'extraction_runs',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('project_id', sa.Uuid(), nullable=False),
        sa.Column('status', sa.String(length=50), nullable=False, server_default='PENDING'),
        sa.Column('model', sa.String(length=100), nullable=False),
        sa.Column('sample_budget_tokens', sa.Integer(), nullable=False, server_default='4000'),
        sa.Column('input_tokens', sa.BigInteger(), nullable=False, server_default='0'),
        sa.Column('output_tokens', sa.BigInteger(), nullable=False, server_default='0'),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_extraction_runs_project_id', 'extraction_runs', ['project_id'])
    op.create_index('ix_extraction_runs_status', 'extraction_runs', ['status'])

    # 2. extracted_candidate_terms table
    op.create_table(
        'extracted_candidate_terms',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('extraction_run_id', sa.Uuid(), nullable=False),
        sa.Column('project_id', sa.Uuid(), nullable=False),
        sa.Column('term_type', sa.String(length=50), nullable=False),
        sa.Column('source_term', sa.String(length=500), nullable=False),
        sa.Column('suggested_translation', sa.String(length=500), nullable=False),
        sa.Column('category', sa.String(length=100), nullable=True),
        sa.Column('confidence', sa.Float(), nullable=False, server_default='1.0'),
        sa.Column('context', sa.Text(), nullable=True),
        sa.Column('character_metadata', sa.JSON(), nullable=True),
        sa.Column('status', sa.String(length=50), nullable=False, server_default='PENDING_REVIEW'),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['extraction_run_id'], ['extraction_runs.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_extracted_candidate_terms_extraction_run_id', 'extracted_candidate_terms', ['extraction_run_id'])
    op.create_index('ix_extracted_candidate_terms_project_id', 'extracted_candidate_terms', ['project_id'])
    op.create_index('ix_extracted_candidate_terms_term_type', 'extracted_candidate_terms', ['term_type'])
    op.create_index('ix_extracted_candidate_terms_status', 'extracted_candidate_terms', ['status'])


def downgrade() -> None:
    op.drop_index('ix_extracted_candidate_terms_status', table_name='extracted_candidate_terms')
    op.drop_index('ix_extracted_candidate_terms_term_type', table_name='extracted_candidate_terms')
    op.drop_index('ix_extracted_candidate_terms_project_id', table_name='extracted_candidate_terms')
    op.drop_index('ix_extracted_candidate_terms_extraction_run_id', table_name='extracted_candidate_terms')
    op.drop_table('extracted_candidate_terms')

    op.drop_index('ix_extraction_runs_status', table_name='extraction_runs')
    op.drop_index('ix_extraction_runs_project_id', table_name='extraction_runs')
    op.drop_table('extraction_runs')
