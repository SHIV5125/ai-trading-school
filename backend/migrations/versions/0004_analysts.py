"""Add AI analysts: language models that trade, the news they read and the reasons they give."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004"
down_revision = "0003"


def moment(name: str, **options) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, **options)


def upgrade() -> None:
    op.alter_column("live_traders", "brain_id", nullable=True)
    op.add_column("live_traders", sa.Column("analyst", JSONB))
    op.create_check_constraint("brain_or_analyst", "live_traders", "(brain_id IS NULL) <> (analyst IS NULL)")
    op.create_table(
        "news_stories",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("link", sa.Text, nullable=False, unique=True),
        sa.Column("source", sa.String(40), nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("summary", sa.Text, nullable=False),
        moment("published_at", index=True),
        moment("first_seen", server_default=sa.func.now()),
    )
    op.create_table(
        "live_decisions",
        sa.Column("trader_id", sa.Integer, sa.ForeignKey("live_traders.id"), primary_key=True),
        moment("candle", primary_key=True),
        sa.Column("choices", JSONB, nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("story_ids", JSONB, nullable=False),
        sa.Column("prompt", sa.Text, nullable=False),
        moment("recorded_at", server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("live_decisions")
    op.drop_table("news_stories")
    op.drop_constraint("brain_or_analyst", "live_traders")
    op.drop_column("live_traders", "analyst")
    op.alter_column("live_traders", "brain_id", nullable=False)
