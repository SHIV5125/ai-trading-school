"""Every test uses a separate database, so tests can never touch real trading records."""
import os

os.environ["DB_NAME"] = "trading_school_test"  # must be set before the app is imported

import pytest  # noqa: E402


@pytest.fixture
def empty_database():
    from app.config import settings
    from app.database.connection import Session, engine
    from app.database.create import create_database
    from app.database.tables import Base

    assert settings.db_name == engine.url.database == "trading_school_test"
    create_database()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield Session
    engine.dispose()
