"""create notification outbox table

Revision ID: 0003_notification_outbox
Revises: 0002_phase2
Create Date: 2026-09-04 01:15:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '0003_notification_outbox'
down_revision: Union[str, None] = '0002_phase2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'notification_outbox',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('event_type', sa.String(length=100), nullable=False),
        sa.Column('aggregate_type', sa.String(length=100), nullable=False),
        sa.Column('aggregate_id', sa.Uuid(), nullable=False),
        sa.Column('payload', sa.JSON(), nullable=False),
        sa.Column('status', sa.String(length=50), nullable=False, server_default='PENDING'),
        sa.Column('attempt_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('error_log', sa.Text(), nullable=True),
        sa.Column('available_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('processed_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_notification_outbox_event_type', 'notification_outbox', ['event_type'])
    op.create_index('ix_notification_outbox_aggregate_id', 'notification_outbox', ['aggregate_id'])
    op.create_index('ix_notification_outbox_status', 'notification_outbox', ['status'])
    op.create_index('ix_notification_outbox_available_at', 'notification_outbox', ['available_at'])


def downgrade() -> None:
    op.drop_index('ix_notification_outbox_available_at', table_name='notification_outbox')
    op.drop_index('ix_notification_outbox_status', table_name='notification_outbox')
    op.drop_index('ix_notification_outbox_aggregate_id', table_name='notification_outbox')
    op.drop_index('ix_notification_outbox_event_type', table_name='notification_outbox')
    op.drop_table('notification_outbox')
