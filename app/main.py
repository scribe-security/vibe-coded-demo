import re
import os
import subprocess

from fastapi import FastAPI, Request, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.database import create_tables
from app.routers import config, github

app = FastAPI(
    title="GitHub Integration App",
    description="Browse and edit GitHub issues with style",
    version="1.0.0",
)

# SECURITY FIX: Restrict accepted Host headers to local development hosts to reduce host header attacks.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])

# Create DB tables on startup
create_tables()

# Routers
app.include_router(config.router)
app.include_router(github.router)

# Serve static frontend
app.mount("/static", StaticFiles(directory="static"), name="static")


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


def _is_same_origin(request: Request, header_value: str) -> bool:
    try:
        return header_value.split("//", 1)[1].split("/", 1)[0] == request.url.netloc
    except (IndexError, AttributeError):
        return False


@app.middleware("http")
async def add_security_headers_and_csrf_protection(request: Request, call_next):
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        origin = request.headers.get("origin")
        referer = request.headers.get("referer")
        if origin and not _is_same_origin(request, origin):
            # SECURITY FIX: Block cross-site state-changing requests to mitigate CSRF.
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"detail": "Cross-site request blocked"},
            )
        if not origin and referer and not _is_same_origin(request, referer):
            # SECURITY FIX: Enforce same-origin Referer fallback when Origin is absent.
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"detail": "Cross-site request blocked"},
            )

    response = await call_next(request)
    # SECURITY FIX: Add baseline browser hardening headers to reduce XSS/clickjacking/MIME sniffing risk.
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "img-src 'self' https: data:; "
        "connect-src 'self'; "
        "object-src 'none'; "
        "base-uri 'self'; "
        "frame-ancestors 'none'"
    )
    return response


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
