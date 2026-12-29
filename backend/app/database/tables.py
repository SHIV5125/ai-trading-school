"""Database tables. Every change here needs a file in migrations/versions."""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Candle(Base):
    """One finished candle. Candles still forming are never stored."""

    __tablename__ = "candles"
    __table_args__ = (
        CheckConstraint("low <= open AND low <= close AND high >= open AND high >= close", name="candle_prices_valid"),
        CheckConstraint("low > 0 AND volume >= 0", name="candle_values_positive"),
    )

    symbol: Mapped[str] = mapped_column(String(20), primary_key=True)
    interval: Mapped[str] = mapped_column(String(5), primary_key=True)
    open_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    open: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    high: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    low: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    close: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    volume: Mapped[Decimal] = mapped_column(Numeric(28, 8))


class OrderBook(Base):
    """Money waiting to buy and sell one coin at one moment. Recorded 27 to 29 December 2026 only; nothing uses it now."""

    __tablename__ = "order_books"

    symbol: Mapped[str] = mapped_column(String(20), primary_key=True)
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    bid: Mapped[float]  # best price a buyer offers
    ask: Mapped[float]  # best price a seller accepts
    buyers: Mapped[dict] = mapped_column(JSONB)  # dollars within each % of the price: {"0.1": 52000, "5": null}
    sellers: Mapped[dict] = mapped_column(JSONB)


class Brain(Base):
    """A trained trader, or a council of several. Never changed after it is saved."""

    __tablename__ = "brains"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    members: Mapped[list] = mapped_column(JSONB)  # [{"style": "trend", "weights": [121 numbers], ...}, ...]
    settings: Mapped[dict] = mapped_column(JSONB)  # everything needed to train it again
    exam: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LiveTrader(Base):
    """A brain or an AI analyst trading live prices with its own fake account."""

    __tablename__ = "live_traders"
    __table_args__ = (CheckConstraint("(brain_id IS NULL) <> (analyst IS NULL)", name="brain_or_analyst"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    brain_id: Mapped[int | None] = mapped_column(ForeignKey("brains.id"))
    analyst: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))  # {"model": "qwen3.5:4b", "reads_news": true}
    first_candle: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # open time of its first candle


class LiveCandle(Base):
    """One trader's account and decision at the close of one candle. Rows are only ever added."""

    __tablename__ = "live_candles"

    trader_id: Mapped[int] = mapped_column(ForeignKey("live_traders.id"), primary_key=True)
    candle: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    equity: Mapped[float]
    cash: Mapped[float]
    positions: Mapped[dict] = mapped_column(JSONB)  # {"BTCUSDT": {"quantity": 0.1, "paid_price": 50000}}
    orders: Mapped[dict] = mapped_column(JSONB)  # {"BTCUSDT": 0.35} buys 35% of the account next; -1 sells
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LiveFill(Base):
    """One purchase or sale by a live trader. Rows are only ever added."""

    __tablename__ = "live_fills"

    trader_id: Mapped[int] = mapped_column(ForeignKey("live_traders.id"), primary_key=True)
    number: Mapped[int] = mapped_column(primary_key=True)  # 0, 1, 2... per trader
    candle: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    symbol: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(String(20))
    price: Mapped[float]
    quantity: Mapped[float]
    cash_change: Mapped[float]
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class NewsStory(Base):
    """One headline from a public news feed."""

    __tablename__ = "news_stories"

    id: Mapped[int] = mapped_column(primary_key=True)
    link: Mapped[str] = mapped_column(Text, unique=True)
    source: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LiveDecision(Base):
    """What an AI analyst chose before one candle closed, and why. Filled when the next candle opens."""

    __tablename__ = "live_decisions"

    trader_id: Mapped[int] = mapped_column(ForeignKey("live_traders.id"), primary_key=True)
    candle: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    choices: Mapped[dict] = mapped_column(JSONB)  # {"BTCUSDT": {"action": "buy", "percent": 25}}
    reason: Mapped[str] = mapped_column(Text)
    story_ids: Mapped[list] = mapped_column(JSONB)
    prompt: Mapped[str] = mapped_column(Text)  # exactly what it was shown
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
