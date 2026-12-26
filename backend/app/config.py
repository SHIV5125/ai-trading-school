"""All settings in one place. Values come from backend/.env."""
from datetime import datetime, timezone
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=Path(__file__).parents[1] / ".env", extra="ignore")

    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "trading_school"
    db_user: str = "postgres"
    db_password: SecretStr = SecretStr("")

    symbols: tuple[str, ...] = ("BTCUSDT", "ETHUSDT")
    interval: str = "4h"
    history_start: datetime = datetime(2017, 8, 17, tzinfo=timezone.utc)

    def database_url(self, name: str | None = None) -> URL:
        return URL.create(
            "postgresql+pg8000", self.db_user, self.db_password.get_secret_value(),
            self.db_host, self.db_port, name or self.db_name,
        )


settings = Settings()
