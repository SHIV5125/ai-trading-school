"""Creates the empty database if it does not exist. Run: python -m app.database.create"""
from sqlalchemy import create_engine, text

from app.config import settings


def create_database() -> bool:
    admin = create_engine(settings.database_url("postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as db:
        if db.scalar(text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": settings.db_name}):
            return False
        name = admin.dialect.identifier_preparer.quote(settings.db_name)
        db.execute(text(f"CREATE DATABASE {name}"))
        return True


if __name__ == "__main__":
    print("Database created" if create_database() else "Database already exists")
