import re
import os
import subprocess

from fastapi import FastAPI, Request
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


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    # SECURITY FIX: Add baseline browser hardening headers to reduce XSS, MIME sniffing, framing, and referrer leakage risks.
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), camera=(), microphone=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' https://fonts.googleapis.com 'unsafe-inline'; "
        "font-src 'self' https://fonts.gstatic.com; "
        "img-src 'self' https: data:; "
        "connect-src 'self'; object-src 'none'; "
        "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    )
    return response


GIT_COMMAND_TIMEOUT = 5
COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _sanitize_commit(value: str | None) -> str | None:
    if value:
        stripped = value.strip()
        if COMMIT_RE.match(stripped):
            return stripped
    return None


def _sanitize_date(value: str | None) -> str | None:
    if value:
        stripped = value.strip()
        if DATE_RE.match(stripped):
            return stripped
    return None


def _compute_version() -> dict:
    """Return build/version info as {'commit': str, 'date': str}.

    Precedence:
    1. Environment variables (GIT_COMMIT, GIT_COMMIT_DATE)
    2. Git commands (rev-parse/show) if a .git directory exists
    3. Fallback: {'commit': 'unknown', 'date': ''}
    """
    env_commit = _sanitize_commit(os.getenv("GIT_COMMIT"))
    env_date = _sanitize_date(os.getenv("GIT_COMMIT_DATE"))
    if env_commit:
        return {"commit": env_commit, "date": env_date or ""}

    # Skip git invocation if repo metadata is unavailable
    if not os.path.isdir(".git"):
        return {"commit": "unknown", "date": ""}

    try:
        commit = (
            subprocess.check_output(
                ["git", "rev-parse", "--short", "HEAD"], timeout=GIT_COMMAND_TIMEOUT
            )
            .decode()
            .strip()
        )
        commit = commit if _sanitize_commit(commit) else "unknown"
        date = (
            subprocess.check_output(
                ["git", "show", "-s", "--format=%cd", "--date=short", "HEAD"],
                timeout=GIT_COMMAND_TIMEOUT,
            )
            .decode()
            .strip()
        )
        date = date if _sanitize_date(date) else ""
        return {"commit": commit, "date": date}
    except (
        subprocess.CalledProcessError,
        subprocess.TimeoutExpired,
        FileNotFoundError,
        PermissionError,
    ):
        return {"commit": "unknown", "date": ""}


CACHED_VERSION_INFO: dict | None = None


@app.get("/", include_in_schema=False)
async def serve_spa():
    return FileResponse("static/index.html")


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/api/version")
async def version():
    global CACHED_VERSION_INFO
    if CACHED_VERSION_INFO is None:
        CACHED_VERSION_INFO = _compute_version()
    return CACHED_VERSION_INFO
