"""add unban cases, one appeal per case and channel locks

Revision ID: a7d1c90b52e4
Revises: cf3a88de064a
Create Date: 2026-12-30 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'a7d1c90b52e4'
down_revision: Union[str, Sequence[str], None] = 'cf3a88de064a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("ALTER TYPE actiontype ADD VALUE IF NOT EXISTS 'UNBAN'")
    op.create_unique_constraint('uq_appeal_logs_case_id', 'appeal_logs', ['case_id'])
    op.add_column(
        'mod_settings',
        sa.Column('locked_channels', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    )
    op.alter_column('case_edits', 'edited_at', type_=sa.TIMESTAMP(timezone=True), existing_nullable=False)


def downgrade() -> None:
    """Downgrade schema."""
    # Postgres can't drop an enum value, so 'UNBAN' stays.
    op.alter_column('case_edits', 'edited_at', type_=sa.TIMESTAMP(), existing_nullable=False)
    op.drop_column('mod_settings', 'locked_channels')
    op.drop_constraint('uq_appeal_logs_case_id', 'appeal_logs', type_='unique')
