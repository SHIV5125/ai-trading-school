"""Create the candles table."""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.create_table(
        "candles",
        sa.Column("symbol", sa.String(20), primary_key=True),
        sa.Column("interval", sa.String(5), primary_key=True),
        sa.Column("open_time", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("open", sa.Numeric(20, 8), nullable=False),
        sa.Column("high", sa.Numeric(20, 8), nullable=False),
        sa.Column("low", sa.Numeric(20, 8), nullable=False),
        sa.Column("close", sa.Numeric(20, 8), nullable=False),
        sa.Column("volume", sa.Numeric(28, 8), nullable=False),
        sa.CheckConstraint("low <= open AND low <= close AND high >= open AND high >= close", name="candle_prices_valid"),
        sa.CheckConstraint("low > 0 AND volume >= 0", name="candle_values_positive"),
    )


def downgrade() -> None:
    op.drop_table("candles")
