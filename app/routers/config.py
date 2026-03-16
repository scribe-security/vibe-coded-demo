import hashlib
import hmac
import logging
import os
import secrets
from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel
from datetime import datetime, timezone
from cryptography.fernet import Fernet, InvalidToken

from app.database import get_db, Config
from app import github_client

router = APIRouter(prefix="/api/config", tags=["config"])
logger = logging.getLogger(__name__)

ENCRYPTION_KEY_ENV = "APP_ENCRYPTION_KEY"
ENCRYPTION_KEY_FILE = ".app_encryption_key"
_SESSION_TOKEN_HASH: str | None = None


class ApiKeyRequest(BaseModel):
    api_key: str


class ApiKeyResponse(BaseModel):
    configured: bool
    username: str | None = None
    avatar_url: str | None = None


def _get_fernet() -> Fernet:
    key = os.getenv(ENCRYPTION_KEY_ENV)
    if not key:
        key_path = ENCRYPTION_KEY_FILE
        if os.path.exists(key_path):
            with open(key_path, "r", encoding="utf-8") as fh:
                key = fh.read().strip()
        else:
            key = Fernet.generate_key().decode("utf-8")
            # SECURITY FIX: Persist a local encryption key (restricted permissions) so PATs remain encrypted at rest across restarts.
            with open(key_path, "w", encoding="utf-8") as fh:
                fh.write(key)
            try:
                os.chmod(key_path, 0o600)
            except OSError:
                logger.warning("Could not tighten permissions on %s", key_path)
    try:
        return Fernet(key.encode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Invalid server encryption key") from exc


def _encrypt_api_key(value: str) -> str:
    return _get_fernet().encrypt(value.encode("utf-8")).decode("utf-8")


def _decrypt_api_key(value: str) -> str | None:
    try:
        return _get_fernet().decrypt(value.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        logger.warning("Stored API key could not be decrypted")
        return None


def _hash_session_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _issue_session_token() -> str:
    global _SESSION_TOKEN_HASH
    token = secrets.token_urlsafe(32)
    _SESSION_TOKEN_HASH = _hash_session_token(token)
    return token


def _extract_bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, value = authorization.partition(" ")
    if scheme.lower() != "bearer" or not value.strip():
        return None
    return value.strip()


def _require_session_token(
    authorization: str | None = Header(default=None),
) -> str:
    token = _extract_bearer_token(authorization)
    # SECURITY FIX: Require an authenticated in-memory session token to prevent unauthenticated use of stored GitHub credentials.
    if not token or not _SESSION_TOKEN_HASH:
        raise HTTPException(status_code=401, detail="Unauthorized")
    if not hmac.compare_digest(_hash_session_token(token), _SESSION_TOKEN_HASH):
        raise HTTPException(status_code=401, detail="Unauthorized")
    return token


def _get_api_key(db: Session) -> str | None:
    row = db.query(Config).filter(Config.key == "github_api_key").first()
    return _decrypt_api_key(row.value) if row else None


@router.get("/status", response_model=ApiKeyResponse)
async def get_config_status(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    token = _extract_bearer_token(authorization)
    if (
        not token
        or not _SESSION_TOKEN_HASH
        or not hmac.compare_digest(_hash_session_token(token), _SESSION_TOKEN_HASH)
    ):
        return ApiKeyResponse(configured=False)
    api_key = _get_api_key(db)
    if not api_key:
        return ApiKeyResponse(configured=False)
    try:
        user = await github_client.get_authenticated_user(api_key)
        return ApiKeyResponse(
            configured=True,
            username=user.get("login"),
            avatar_url=user.get("avatar_url"),
        )
    except Exception:
        return ApiKeyResponse(configured=False)


@router.post("/api-key")
async def save_api_key(request: ApiKeyRequest, db: Session = Depends(get_db)):
    if not request.api_key or not request.api_key.strip():
        raise HTTPException(status_code=400, detail="API key cannot be empty")

    token = request.api_key.strip()

    # Validate key with GitHub
    try:
        user = await github_client.get_authenticated_user(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid GitHub API key")

    # Upsert
    row = db.query(Config).filter(Config.key == "github_api_key").first()
    if row:
        row.value = _encrypt_api_key(token)
        row.updated_at = datetime.now(timezone.utc)
    else:
        row = Config(key="github_api_key", value=_encrypt_api_key(token))
        db.add(row)
    db.commit()

    session_token = _issue_session_token()
    return {
        "success": True,
        "session_token": session_token,
        "username": user.get("login"),
        "avatar_url": user.get("avatar_url"),
    }


@router.delete("/api-key")
def delete_api_key(
    _: str = Depends(_require_session_token), db: Session = Depends(get_db)
):
    global _SESSION_TOKEN_HASH
    row = db.query(Config).filter(Config.key == "github_api_key").first()
    if row:
        db.delete(row)
        db.commit()
    _SESSION_TOKEN_HASH = None
    return {"success": True}


def get_current_api_key(
    _: str = Depends(_require_session_token), db: Session = Depends(get_db)
) -> str:
    api_key = _get_api_key(db)
    if not api_key:
        raise HTTPException(
            status_code=401, detail="GitHub API key not configured"
        )
    return api_key
