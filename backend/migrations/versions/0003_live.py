"""Create the live trading tables."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003"
down_revision = "0002"


def moment(name: str, **options) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, **options)


def number(name: str) -> sa.Column:
    return sa.Column(name, sa.Float, nullable=False)


def trader() -> sa.Column:
    return sa.Column("trader_id", sa.Integer, sa.ForeignKey("live_traders.id"), primary_key=True)


def upgrade() -> None:
    op.create_table(
        "live_traders",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(80), nullable=False, unique=True),
        sa.Column("brain_id", sa.Integer, sa.ForeignKey("brains.id"), nullable=False),
        moment("first_candle"),
    )
    op.create_table(
        "live_candles",
        trader(),
        moment("candle", primary_key=True),
        number("equity"),
        number("cash"),
        sa.Column("positions", JSONB, nullable=False),
        sa.Column("orders", JSONB, nullable=False),
        moment("recorded_at", server_default=sa.func.now()),
    )
    op.create_table(
        "live_fills",
        trader(),
        sa.Column("number", sa.Integer, primary_key=True, autoincrement=False),
        moment("candle"),
        sa.Column("symbol", sa.String(20), nullable=False),
        sa.Column("reason", sa.String(20), nullable=False),
        number("price"),
        number("quantity"),
        number("cash_change"),
        moment("recorded_at", server_default=sa.func.now()),
    )


def downgrade() -> None:
    for table in ("live_fills", "live_candles", "live_traders"):
        op.drop_table(table)
