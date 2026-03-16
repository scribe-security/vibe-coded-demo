from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel
from datetime import datetime, timezone

from app.database import get_db, Config
from app import github_client

router = APIRouter(prefix="/api/config", tags=["config"])


class ApiKeyRequest(BaseModel):
    api_key: str


class ApiKeyResponse(BaseModel):
    configured: bool
    username: str | None = None
    avatar_url: str | None = None


def _get_api_key(db: Session) -> str | None:
    row = db.query(Config).filter(Config.key == "github_api_key").first()
    return row.value if row else None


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

    # Validate key with GitHub
    try:
        user = await github_client.get_authenticated_user(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid GitHub API key")

    # Upsert
    row = db.query(Config).filter(Config.key == "github_api_key").first()
    if row:
        row.value = token
        row.updated_at = datetime.now(timezone.utc)
    else:
        row = Config(key="github_api_key", value=token)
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
    api_key = _get_api_key(db)
    if not api_key:
        raise HTTPException(
            status_code=401, detail="GitHub API key not configured"
        )
    return api_key
