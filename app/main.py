import os
import subprocess

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.database import create_tables
from app.routers import config, github

app = FastAPI(
    title="GitHub Integration App",
    description="Browse and edit GitHub issues with style",
    version="1.0.0",
)

# Create DB tables on startup
create_tables()

# Routers
app.include_router(config.router)
app.include_router(github.router)

# Serve static frontend
app.mount("/static", StaticFiles(directory="static"), name="static")


def _compute_version() -> dict:
    """Return build/version info as {'commit': str, 'date': str}.

    Precedence:
    1. Environment variables (GIT_COMMIT, GIT_COMMIT_DATE)
    2. Git commands (rev-parse/show) if a .git directory exists
    3. Fallback: {'commit': 'unknown', 'date': ''}
    """
    env_commit = os.getenv("GIT_COMMIT")
    env_date = os.getenv("GIT_COMMIT_DATE")
    if env_commit:
        return {"commit": env_commit, "date": env_date or ""}

    # Skip git invocation if repo metadata is unavailable
    if not os.path.isdir(".git"):
        return {"commit": "unknown", "date": ""}

    try:
        commit = (
            subprocess.check_output(
                ["git", "rev-parse", "--short", "HEAD"], timeout=5
            )
            .decode()
            .strip()
        )
        date = (
            subprocess.check_output(
                ["git", "show", "-s", "--format=%cd", "--date=short", "HEAD"],
                timeout=5,
            )
            .decode()
            .strip()
        )
        return {"commit": commit, "date": date}
    except (
        subprocess.CalledProcessError,
        subprocess.TimeoutExpired,
        FileNotFoundError,
        PermissionError,
    ):
        return {"commit": "unknown", "date": ""}


_cached_version_info: dict | None = None


@app.get("/", include_in_schema=False)
async def serve_spa():
    return FileResponse("static/index.html")


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/api/version")
async def version():
    global _cached_version_info
    if _cached_version_info is None:
        _cached_version_info = _compute_version()
    return _cached_version_info
