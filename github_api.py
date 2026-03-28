import os
import logging
import aiohttp
from typing import Optional
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("github-api")

GITHUB_API_BASE = "https://api.github.com"


def get_github_token() -> str:
    """Get GitHub token from environment."""
    return os.environ.get("GITHUB_TOKEN", "")


async def _github_request(
    method: str,
    endpoint: str,
    headers: dict = None,
    json_data: dict = None,
) -> dict:
    """Make authenticated GitHub API request."""
    token = get_github_token()
    if not token:
        return {"error": "GitHub token not configured"}

    url = f"{GITHUB_API_BASE}{endpoint}"
    auth_headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github.v3+json",
    }
    if headers:
        auth_headers.update(headers)

    try:
        async with aiohttp.ClientSession() as session:
            async with session.request(
                method,
                url,
                headers=auth_headers,
                json=json_data,
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                text = await resp.text()
                if resp.status >= 400:
                    logger.error(f"[GITHUB] API error {resp.status}: {text[:200]}")
                    return {"error": f"HTTP {resp.status}", "details": text[:200]}
                try:
                    data = await resp.json()
                    return {"success": True, "data": data}
                except Exception:
                    return {"success": True, "text": text}
    except Exception as e:
        logger.error(f"[GITHUB] Request failed: {e}")
        return {"error": str(e)}


async def get_user() -> dict:
    """Get authenticated user info."""
    return await _github_request("GET", "/user")


async def list_repos() -> dict:
    """List repositories for authenticated user."""
    return await _github_request("GET", "/user/repos?sort=updated&per_page=20")


async def get_repo(owner: str, repo: str) -> dict:
    """Get repository details."""
    return await _github_request("GET", f"/repos/{owner}/{repo}")


async def list_issues(owner: str, repo: str, state: str = "open") -> dict:
    """List issues in a repository."""
    return await _github_request("GET", f"/repos/{owner}/{repo}/issues?state={state}")


async def create_issue(
    owner: str,
    repo: str,
    title: str,
    body: str = "",
    labels: list = None,
) -> dict:
    """Create a new issue."""
    data = {"title": title, "body": body}
    if labels:
        data["labels"] = labels
    return await _github_request(
        "POST", f"/repos/{owner}/{repo}/issues", json_data=data
    )


async def get_issue(owner: str, repo: str, issue_number: int) -> dict:
    """Get a specific issue."""
    return await _github_request("GET", f"/repos/{owner}/{repo}/issues/{issue_number}")


async def list_pulls(owner: str, repo: str, state: str = "open") -> dict:
    """List pull requests."""
    return await _github_request("GET", f"/repos/{owner}/{repo}/pulls?state={state}")


async def get_pull_request(owner: str, repo: str, pull_number: int) -> dict:
    """Get a specific pull request."""
    return await _github_request("GET", f"/repos/{owner}/{repo}/pulls/{pull_number}")


async def search_issues(query: str) -> dict:
    """Search issues and pull requests."""
    return await _github_request("GET", f"/search/issues?q={query}")
