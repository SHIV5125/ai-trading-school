"""Add order books: how much money is waiting to buy and sell near the current price."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    op.create_table(
        "order_books",
        sa.Column("symbol", sa.String(20), primary_key=True),
        sa.Column("taken_at", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("bid", sa.Float, nullable=False),
        sa.Column("ask", sa.Float, nullable=False),
        sa.Column("buyers", JSONB, nullable=False),
        sa.Column("sellers", JSONB, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("order_books")
