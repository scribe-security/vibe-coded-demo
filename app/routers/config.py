import base64
import hashlib
import logging
import os

from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel
from datetime import datetime, timezone

from app.database import get_db, Config
from app import github_client

router = APIRouter(prefix="/api/config", tags=["config"])
logger = logging.getLogger(__name__)


class ApiKeyRequest(BaseModel):
    api_key: str


class ApiKeyResponse(BaseModel):
    configured: bool
    username: str | None = None
    avatar_url: str | None = None


def _cipher() -> Fernet:
    secret = os.getenv("APP_ENCRYPTION_KEY", "").strip()
    if not secret:
        raise RuntimeError("APP_ENCRYPTION_KEY is required")
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    key = base64.urlsafe_b64encode(digest)
    return Fernet(key)


def _get_api_key(db: Session) -> str | None:
    row = db.query(Config).filter(Config.key == "github_api_key").first()
    if not row:
        return None
    try:
        # SECURITY FIX: Decrypt token at read-time so it is never stored in plaintext at rest.
        return _cipher().decrypt(row.value.encode("utf-8")).decode("utf-8")
    except (InvalidToken, ValueError):
        logger.warning("Stored GitHub API key is invalid or unreadable")
        return None


@router.get("/status", response_model=ApiKeyResponse)
async def get_config_status(db: Session = Depends(get_db)):
    try:
        api_key = _get_api_key(db)
    except RuntimeError:
        raise HTTPException(status_code=500, detail="Server encryption key is not configured")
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

    try:
        encrypted_token = _cipher().encrypt(token.encode("utf-8")).decode("utf-8")
    except RuntimeError:
        raise HTTPException(status_code=500, detail="Server encryption key is not configured")

    # Upsert
    row = db.query(Config).filter(Config.key == "github_api_key").first()
    if row:
        # SECURITY FIX: Persist encrypted token instead of plaintext to reduce sensitive data exposure.
        row.value = encrypted_token
        row.updated_at = datetime.now(timezone.utc)
    else:
        # SECURITY FIX: Persist encrypted token instead of plaintext to reduce sensitive data exposure.
        row = Config(key="github_api_key", value=encrypted_token)
        db.add(row)
    db.commit()

    return {
        "success": True,
        "username": user.get("login"),
        "avatar_url": user.get("avatar_url"),
    }


@router.delete("/api-key")
def delete_api_key(db: Session = Depends(get_db)):
    row = db.query(Config).filter(Config.key == "github_api_key").first()
    if row:
        db.delete(row)
        db.commit()
    return {"success": True}


def get_current_api_key(db: Session = Depends(get_db)) -> str:
    try:
        api_key = _get_api_key(db)
    except RuntimeError:
        raise HTTPException(status_code=500, detail="Server encryption key is not configured")
    if not api_key:
        raise HTTPException(
            status_code=401, detail="GitHub API key not configured"
        )
    return api_key
