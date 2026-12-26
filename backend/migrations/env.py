"""Alembic entry point. Run from backend/: alembic upgrade head"""
from alembic import context

from app.database.connection import engine
from app.database.tables import Base

with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
