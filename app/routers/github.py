import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel
from typing import Optional

from app import github_client
from app.routers.config import get_current_api_key

router = APIRouter(prefix="/api/github", tags=["github"])
logger = logging.getLogger(__name__)


class UpdateIssueRequest(BaseModel):
    title: Optional[str] = None
    body: Optional[str] = None
    state: Optional[str] = None
    labels: Optional[list[str]] = None


class CreateCommentRequest(BaseModel):
    body: str


def _github_error_response(exc: Exception, operation: str) -> HTTPException:
    if isinstance(exc, httpx.HTTPStatusError):
        status_code = exc.response.status_code
        logger.warning("GitHub API %s failed with status %s", operation, status_code)
        if status_code in {401, 403}:
            # SECURITY FIX: Return generic upstream auth errors to avoid leaking backend details.
            return HTTPException(status_code=502, detail="GitHub authentication failed")
        if status_code == 404:
            # SECURITY FIX: Normalize not-found responses to avoid overexposing upstream internals.
            return HTTPException(status_code=404, detail="Resource not found")
    logger.exception("GitHub API %s failed", operation)
    # SECURITY FIX: Avoid returning raw exception strings that may expose sensitive internals.
    return HTTPException(status_code=502, detail="GitHub request failed")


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
    except Exception as exc:
        raise _github_error_response(exc, "list_repositories")


@router.get("/repos/{owner}/{repo}/issues")
async def list_issues(
    owner: str = Path(..., pattern=r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$"),
    repo: str = Path(..., pattern=r"^[A-Za-z0-9._-]{1,100}$"),
    state: str = Query("open", pattern="^(open|closed|all)$"),
    page: int = Query(1, ge=1),
    per_page: int = Query(30, ge=1, le=100),
    token: str = Depends(get_current_api_key),
):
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
    except Exception as exc:
        raise _github_error_response(exc, "list_issues")


@router.get("/repos/{owner}/{repo}/issues/{issue_number}")
async def get_issue(
    owner: str = Path(..., pattern=r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$"),
    repo: str = Path(..., pattern=r"^[A-Za-z0-9._-]{1,100}$"),
    issue_number: int = Path(..., ge=1),
    token: str = Depends(get_current_api_key),
):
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
    except Exception as exc:
        raise _github_error_response(exc, "get_issue")


@router.patch("/repos/{owner}/{repo}/issues/{issue_number}")
async def update_issue(
    request: UpdateIssueRequest,
    owner: str = Path(..., pattern=r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$"),
    repo: str = Path(..., pattern=r"^[A-Za-z0-9._-]{1,100}$"),
    issue_number: int = Path(..., ge=1),
    token: str = Depends(get_current_api_key),
):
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
    except Exception as exc:
        raise _github_error_response(exc, "update_issue")


@router.post("/repos/{owner}/{repo}/issues/{issue_number}/comments")
async def create_comment(
    request: CreateCommentRequest,
    owner: str = Path(..., pattern=r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$"),
    repo: str = Path(..., pattern=r"^[A-Za-z0-9._-]{1,100}$"),
    issue_number: int = Path(..., ge=1),
    token: str = Depends(get_current_api_key),
):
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
    except Exception as exc:
        raise _github_error_response(exc, "create_comment")
