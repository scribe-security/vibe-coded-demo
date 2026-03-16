import logging
import re
import httpx
from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel
from typing import Optional

from app import github_client
from app.routers.config import get_current_api_key

router = APIRouter(prefix="/api/github", tags=["github"])
logger = logging.getLogger(__name__)
OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
REPO_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")


class UpdateIssueRequest(BaseModel):
    title: Optional[str] = None
    body: Optional[str] = None
    state: Optional[str] = None
    labels: Optional[list[str]] = None


class CreateCommentRequest(BaseModel):
    body: str


def _validate_owner_repo(owner: str, repo: str) -> None:
    # SECURITY FIX: Strictly validate owner/repo path params to reduce injection-like abuse and malformed upstream requests.
    if not OWNER_RE.fullmatch(owner) or not REPO_RE.fullmatch(repo):
        raise HTTPException(status_code=400, detail="Invalid repository identifier")


def _raise_upstream_error(exc: Exception) -> None:
    if isinstance(exc, httpx.HTTPStatusError):
        logger.warning("GitHub upstream status error: %s", exc.response.status_code)
    else:
        logger.warning("GitHub upstream request error", exc_info=True)
    # SECURITY FIX: Avoid leaking raw exception strings to clients while still logging details server-side for monitoring.
    raise HTTPException(status_code=502, detail="GitHub API request failed")


@router.get("/repos")
async def list_repositories(
    page: int = Query(1, ge=1),
    per_page: int = Query(30, ge=1, le=100),
    token: str = Depends(get_current_api_key),
):
    try:
        repos = await github_client.list_repos(token, page=page, per_page=per_page)
        return [
            {
                "id": r["id"],
                "full_name": r["full_name"],
                "name": r["name"],
                "owner": r["owner"]["login"],
                "description": r.get("description"),
                "private": r["private"],
                "open_issues_count": r["open_issues_count"],
                "updated_at": r["updated_at"],
                "html_url": r["html_url"],
                "language": r.get("language"),
                "stargazers_count": r.get("stargazers_count", 0),
                "forks_count": r.get("forks_count", 0),
            }
            for r in repos
        ]
    except (httpx.HTTPError, KeyError) as exc:
        _raise_upstream_error(exc)


@router.get("/repos/{owner}/{repo}/issues")
async def list_issues(
    owner: str = Path(...),
    repo: str = Path(...),
    state: str = Query("open", pattern="^(open|closed|all)$"),
    page: int = Query(1, ge=1),
    per_page: int = Query(30, ge=1, le=100),
    token: str = Depends(get_current_api_key),
):
    _validate_owner_repo(owner, repo)
    try:
        issues = await github_client.list_issues(
            token, owner, repo, state=state, page=page, per_page=per_page
        )
        return [
            {
                "number": i["number"],
                "title": i["title"],
                "state": i["state"],
                "body": i.get("body"),
                "user": i["user"]["login"],
                "user_avatar": i["user"]["avatar_url"],
                "created_at": i["created_at"],
                "updated_at": i["updated_at"],
                "html_url": i["html_url"],
                "labels": [
                    {"name": lbl["name"], "color": lbl["color"]}
                    for lbl in i.get("labels", [])
                ],
                "comments": i.get("comments", 0),
                "assignees": [a["login"] for a in i.get("assignees", [])],
            }
            for i in issues
            if "pull_request" not in i  # exclude PRs
        ]
    except (httpx.HTTPError, KeyError) as exc:
        _raise_upstream_error(exc)


@router.get("/repos/{owner}/{repo}/issues/{issue_number}")
async def get_issue(
    owner: str = Path(...),
    repo: str = Path(...),
    issue_number: int = Path(..., ge=1),
    token: str = Depends(get_current_api_key),
):
    _validate_owner_repo(owner, repo)
    try:
        i = await github_client.get_issue(token, owner, repo, issue_number)
        comments = await github_client.get_issue_comments(
            token, owner, repo, issue_number
        )
        return {
            "number": i["number"],
            "title": i["title"],
            "state": i["state"],
            "body": i.get("body") or "",
            "user": i["user"]["login"],
            "user_avatar": i["user"]["avatar_url"],
            "created_at": i["created_at"],
            "updated_at": i["updated_at"],
            "html_url": i["html_url"],
            "labels": [
                {"name": lbl["name"], "color": lbl["color"]}
                for lbl in i.get("labels", [])
            ],
            "comments_count": i.get("comments", 0),
            "comments": [
                {
                    "id": c["id"],
                    "user": c["user"]["login"],
                    "user_avatar": c["user"]["avatar_url"],
                    "body": c["body"],
                    "created_at": c["created_at"],
                }
                for c in comments
            ],
            "assignees": [a["login"] for a in i.get("assignees", [])],
        }
    except (httpx.HTTPError, KeyError) as exc:
        _raise_upstream_error(exc)


@router.patch("/repos/{owner}/{repo}/issues/{issue_number}")
async def update_issue(
    request: UpdateIssueRequest,
    owner: str = Path(...),
    repo: str = Path(...),
    issue_number: int = Path(..., ge=1),
    token: str = Depends(get_current_api_key),
):
    _validate_owner_repo(owner, repo)
    try:
        updated = await github_client.update_issue(
            token,
            owner,
            repo,
            issue_number,
            title=request.title,
            body=request.body,
            state=request.state,
            labels=request.labels,
        )
        return {
            "number": updated["number"],
            "title": updated["title"],
            "state": updated["state"],
            "body": updated.get("body") or "",
            "updated_at": updated["updated_at"],
            "html_url": updated["html_url"],
        }
    except (httpx.HTTPError, KeyError) as exc:
        _raise_upstream_error(exc)


@router.post("/repos/{owner}/{repo}/issues/{issue_number}/comments")
async def create_comment(
    request: CreateCommentRequest,
    owner: str = Path(...),
    repo: str = Path(...),
    issue_number: int = Path(..., ge=1),
    token: str = Depends(get_current_api_key),
):
    _validate_owner_repo(owner, repo)
    if not request.body or not request.body.strip():
        raise HTTPException(status_code=400, detail="Comment body cannot be empty")
    try:
        comment = await github_client.create_issue_comment(
            token, owner, repo, issue_number, request.body
        )
        return {
            "id": comment["id"],
            "user": comment["user"]["login"],
            "user_avatar": comment["user"]["avatar_url"],
            "body": comment["body"],
            "created_at": comment["created_at"],
            "html_url": comment["html_url"],
        }
    except (httpx.HTTPError, KeyError) as exc:
        _raise_upstream_error(exc)
