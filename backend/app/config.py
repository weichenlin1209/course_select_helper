"""Runtime configuration (reads environment / .env; never committed)."""
from __future__ import annotations

from pathlib import Path
from urllib.parse import quote_plus

from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Full URL wins when explicitly set to a non-empty value. Otherwise it is
    # built from the POSTGRES_* parts below (recommended; avoids password drift).
    database_url: str = ""
    postgres_user: str = "course"
    postgres_password: str = "change_me"
    postgres_db: str = "course_helper"
    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432

    seeds_dir: Path = _BACKEND_DIR.parent / "seeds"
    static_dir: Path | None = _BACKEND_DIR / "static"
    app_title: str = "Course Helper API"
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    def model_post_init(self, __context: object) -> None:
        if not self.database_url:
            user = quote_plus(self.postgres_user)
            pw = quote_plus(self.postgres_password)
            self.database_url = (
                f"postgresql+asyncpg://{user}:{pw}"
                f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
            )


settings = Settings()
