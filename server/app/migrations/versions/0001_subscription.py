"""
What spaces take from other spaces.

The table refers to the one of spaces, which the library ``purveyor``
creates before.
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "subscription",
        sa.Column("space_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(63), nullable=False),
        sa.Column("everything", sa.Boolean(), nullable=False),
        sa.Column("kits", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["space_id"],
            ["purveyor_space.id"],
            name="subscription_of_space",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("space_id", "provider"),
    )
    op.create_index("subscription_to_provider", "subscription", ["provider"])


def downgrade() -> None:
    op.drop_table("subscription")
