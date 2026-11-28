import logging

from fastapi import FastAPI, HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.database import engine
from app.routers import posts, users


logger = logging.getLogger(__name__)

app = FastAPI(
    title="Meeps Users and Posts API",
    version="1.0.0",
)

app.include_router(users.router)
app.include_router(posts.router)


@app.get("/", tags=["application"])
def root():
    return {"status": "API is running"}


@app.get("/health", tags=["health"])
def health():
    """Liveness check: confirms that the API process is running."""
    return {"status": "healthy"}


@app.get("/ready", tags=["health"])
def ready():
    """Readiness check: confirms that the required database is reachable."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        logger.warning("Readiness check failed: database is unavailable")

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database unavailable",
        ) from None

    return {"status": "ready"}
