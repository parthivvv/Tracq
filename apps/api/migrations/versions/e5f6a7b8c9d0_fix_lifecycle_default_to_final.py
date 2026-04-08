"""Fix gate_decisions.lifecycle default from 'open' to 'final'.

Stage 3 decisions are authoritative immediately — there is no
approval/override plane yet. Decisions created under the original
d4e5f6a7b8c9 migration defaulted to 'open', which incorrectly
implied they were mutable/pending.

This migration:
1. Changes the column default to 'final'
2. Backfills any existing 'open' rows to 'final'

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-04-02

"""

from alembic import op
import sqlalchemy as sa

revision = "e5f6a7b8c9d0"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE gate_decisions ALTER COLUMN lifecycle SET DEFAULT 'final'")
    op.execute("UPDATE gate_decisions SET lifecycle = 'final' WHERE lifecycle = 'open'")


def downgrade() -> None:
    op.execute("ALTER TABLE gate_decisions ALTER COLUMN lifecycle SET DEFAULT 'open'")
