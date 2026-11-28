import os
import tempfile
from pathlib import Path


# Create an isolated database for this pytest session.
_TEST_DB_DIRECTORY = tempfile.TemporaryDirectory(prefix="meeps-pytest-")
_TEST_DB_PATH = Path(_TEST_DB_DIRECTORY.name) / "test.db"

# Override any existing database URL before importing application modules.
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB_PATH}"

from app.database import Base, engine  # noqa: E402


def pytest_configure(config):
    """Create the test database schema before tests run."""
    import app.models.post  # noqa: F401
    import app.models.user  # noqa: F401

    Base.metadata.create_all(bind=engine)


def pytest_unconfigure(config):
    """Dispose of the engine and delete the temporary database."""
    engine.dispose()
    _TEST_DB_DIRECTORY.cleanup()
