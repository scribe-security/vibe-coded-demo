from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import Config, get_db
from app import github_client
from app.security import decrypt_value, encrypt_value

router = APIRouter(prefix="/api/config", tags=["config"])


class ApiKeyRequest(BaseModel):
    api_key: str


class ApiKeyResponse(BaseModel):
    configured: bool
    username: Optional[str] = None
    avatar_url: Optional[str] = None


def _get_encrypted_row(db: Session) -> Optional[Config]:
    """Return the Config row that stores the GitHub API key, if any."""
    return db.query(Config).filter(Config.key == "github_api_key").first()


def _decrypt_token(value: str) -> Optional[str]:
    """Attempt to decrypt a stored token.

    If decryption fails (e.g., value was stored in plaintext in an older
    version), return None so the caller may handle migration.
    """
    try:
        return decrypt_value(value)
    except Exception:
        return None


def _get_api_key(db: Session) -> Optional[str]:
    row = _get_encrypted_row(db)
    if not row:
        return None

    # First try decrypting. If decryption fails, treat it as legacy plaintext
    # and transparently migrate by encrypting the value.
    decrypted = _decrypt_token(row.value)
    if decrypted is not None:
        return decrypted

    # Legacy plaintext – encrypt in-place for forward security
    try:
        encrypted = encrypt_value(row.value)
        row.value = encrypted
        row.updated_at = datetime.now(timezone.utc)
        db.commit()
    except Exception:
        # Even if migration fails, return the plaintext to keep the app working
        pass
    return row.value


@router.get("/status", response_model=ApiKeyResponse)
async def get_config_status(db: Session = Depends(get_db)):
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

    # Validate key with GitHub to ensure it works before persisting.
    try:
        user = await github_client.get_authenticated_user(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid GitHub API key")

    encrypted_token = encrypt_value(token)

    # Upsert the encrypted token
    row = _get_encrypted_row(db)
    if row:
        row.value = encrypted_token
        row.updated_at = datetime.now(timezone.utc)
    else:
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
    row = _get_encrypted_row(db)
    if row:
        db.delete(row)
        db.commit()
    return {"success": True}


def get_current_api_key(db: Session = Depends(get_db)) -> str:
    api_key = _get_api_key(db)
    if not api_key:
        raise HTTPException(status_code=401, detail="GitHub API key not configured")
    return api_key
