import httpx
from typing import Optional


GITHUB_API_BASE = "https://api.github.com"
GITHUB_TIMEOUT = httpx.Timeout(10.0, connect=5.0)


def _headers(token: str) -> dict:
    return {
        "Authorization": f"token {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


async def get_authenticated_user(token: str) -> dict:
    # SECURITY FIX: Use explicit upstream timeouts to reduce denial-of-service risk from hung external requests.
    async with httpx.AsyncClient(timeout=GITHUB_TIMEOUT) as client:
        response = await client.get(
            f"{GITHUB_API_BASE}/user",
            headers=_headers(token),
        )
        response.raise_for_status()
        return response.json()


async def list_repos(token: str, page: int = 1, per_page: int = 30) -> list:
    async with httpx.AsyncClient(timeout=GITHUB_TIMEOUT) as client:
        response = await client.get(
            f"{GITHUB_API_BASE}/user/repos",
            headers=_headers(token),
            params={
                "sort": "updated",
                "per_page": per_page,
                "page": page,
                "affiliation": "owner,collaborator,organization_member",
            },
        )
        response.raise_for_status()
        return response.json()


async def list_issues(
    token: str,
    owner: str,
    repo: str,
    state: str = "open",
    page: int = 1,
    per_page: int = 30,
) -> list:
    async with httpx.AsyncClient(timeout=GITHUB_TIMEOUT) as client:
        response = await client.get(
            f"{GITHUB_API_BASE}/repos/{owner}/{repo}/issues",
            headers=_headers(token),
            params={"state": state, "per_page": per_page, "page": page},
        )
        response.raise_for_status()
        return response.json()


async def get_issue(token: str, owner: str, repo: str, issue_number: int) -> dict:
    async with httpx.AsyncClient(timeout=GITHUB_TIMEOUT) as client:
        response = await client.get(
            f"{GITHUB_API_BASE}/repos/{owner}/{repo}/issues/{issue_number}",
            headers=_headers(token),
        )
        response.raise_for_status()
        return response.json()


async def update_issue(
    token: str,
    owner: str,
    repo: str,
    issue_number: int,
    title: Optional[str] = None,
    body: Optional[str] = None,
    state: Optional[str] = None,
    labels: Optional[list] = None,
) -> dict:
    payload = {}
    if title is not None:
        payload["title"] = title
    if body is not None:
        payload["body"] = body
    if state is not None:
        payload["state"] = state
    if labels is not None:
        payload["labels"] = labels

    async with httpx.AsyncClient(timeout=GITHUB_TIMEOUT) as client:
        response = await client.patch(
            f"{GITHUB_API_BASE}/repos/{owner}/{repo}/issues/{issue_number}",
            headers=_headers(token),
            json=payload,
        )
        response.raise_for_status()
        return response.json()


async def get_issue_comments(
    token: str, owner: str, repo: str, issue_number: int
) -> list:
    async with httpx.AsyncClient(timeout=GITHUB_TIMEOUT) as client:
        response = await client.get(
            f"{GITHUB_API_BASE}/repos/{owner}/{repo}/issues/{issue_number}/comments",
            headers=_headers(token),
        )
        response.raise_for_status()
        return response.json()


async def create_issue_comment(
    token: str, owner: str, repo: str, issue_number: int, body: str
) -> dict:
    async with httpx.AsyncClient(timeout=GITHUB_TIMEOUT) as client:
        response = await client.post(
            f"{GITHUB_API_BASE}/repos/{owner}/{repo}/issues/{issue_number}/comments",
            headers=_headers(token),
            json={"body": body},
        )
        response.raise_for_status()
        return response.json()
