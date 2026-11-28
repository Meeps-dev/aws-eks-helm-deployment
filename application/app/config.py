import json
import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


PROJECT_ROOT = Path(__file__).resolve().parents[1]

load_dotenv(PROJECT_ROOT / ".env", override=False)


class Settings:
    def __init__(self) -> None:
        database_url = os.getenv("DATABASE_URL", "").strip()
        secret_file = os.getenv("DATABASE_SECRET_FILE", "").strip()

        if database_url and secret_file:
            raise RuntimeError(
                "Configure either DATABASE_URL or "
                "DATABASE_SECRET_FILE, not both."
            )

        if secret_file:
            database_url = self._read_secret_file(secret_file)

        if not database_url:
            raise RuntimeError(
                "DATABASE_URL environment variable is required."
            )

        try:
            make_url(database_url)
        except ArgumentError:
            raise RuntimeError(
                "Invalid database connection URL."
            ) from None

        self.DATABASE_URL: str = database_url

    @staticmethod
    def _read_secret_file(secret_file: str) -> str:
        try:
            contents = Path(secret_file).read_text(
                encoding="utf-8"
            )
            payload = json.loads(contents)
        except (OSError, UnicodeError, ValueError):
            raise RuntimeError(
                "Unable to read database secret file."
            ) from None

        if not isinstance(payload, dict):
            raise RuntimeError(
                "Database secret must contain a JSON object."
            )

        database_url = payload.get("database_url")

        if (
            not isinstance(database_url, str)
            or not database_url.strip()
        ):
            raise RuntimeError(
                "Database secret is missing a valid database_url."
            )

        return database_url.strip()


settings = Settings()