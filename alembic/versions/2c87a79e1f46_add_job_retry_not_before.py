"""Persist the earliest time a deferred background job can start."""

import sqlalchemy as sa
from alembic import op

revision = "2c87a79e1f46"
down_revision = "0a15e593c403"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("job_control", sa.Column("not_before", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("job_control", "not_before")
