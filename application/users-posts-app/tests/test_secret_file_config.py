import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.config import Settings


@pytest.fixture(autouse=True)
def isolate_configuration(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_SECRET_FILE", raising=False)


def test_settings_read_mounted_secret(monkeypatch, tmp_path):
    database_url = (
        "postgresql://example:p%40ss%25word"
        "@localhost:5432/example"
    )

    secret = tmp_path / "database.json"

    secret.write_text(
        json.dumps({"database_url": database_url})
    )

    monkeypatch.setenv("DATABASE_SECRET_FILE", str(secret))

    assert Settings().DATABASE_URL == database_url


def test_settings_reject_both_sources(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///test.db")

    monkeypatch.setenv(
        "DATABASE_SECRET_FILE",
        str(tmp_path / "database.json"),
    )

    with pytest.raises(RuntimeError, match="not both"):
        Settings()


def test_settings_reject_missing_file(monkeypatch, tmp_path):
    monkeypatch.setenv(
        "DATABASE_SECRET_FILE",
        str(tmp_path / "missing.json"),
    )

    with pytest.raises(
        RuntimeError,
        match="Unable to read database secret file",
    ):
        Settings()


@pytest.mark.parametrize(
    "contents",
    [
        "{invalid-json",
        "[]",
        "{}",
        '{"database_url": null}',
        '{"database_url": ""}',
        '{"database_url": "   "}',
        '{"database_url": 123}',
        '{"database_url": "NOT_CONFIGURED"}',
    ],
)
def test_settings_reject_invalid_secret(
    monkeypatch, tmp_path, contents
):
    secret = tmp_path / "database.json"
    secret.write_text(contents)

    monkeypatch.setenv("DATABASE_SECRET_FILE", str(secret))

    with pytest.raises(RuntimeError):
        Settings()


def test_configuration_errors_do_not_expose_secret(
    monkeypatch, tmp_path
):
    secret = tmp_path / "database.json"
    secret.write_text(
        '{"database_url":"synthetic-sensitive-marker"}'
    )

    monkeypatch.setenv("DATABASE_SECRET_FILE", str(secret))

    with pytest.raises(RuntimeError) as error:
        Settings()

    assert "synthetic-sensitive-marker" not in str(error.value)


def test_alembic_accepts_mounted_secret(tmp_path):
    secret = tmp_path / "database.json"

    secret.write_text(
        json.dumps({
            "database_url": (
                "postgresql://example:p%40ss%25word"
                "@127.0.0.1:5432/example"
            )
        })
    )

    env = os.environ.copy()
    env["DATABASE_URL"] = ""
    env["DATABASE_SECRET_FILE"] = str(secret)

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "upgrade",
            "head",
            "--sql",
        ],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, (
        "Alembic failed to process mounted configuration"
    )

    assert "CREATE TABLE" in result.stdout
