"""GitHub API client for repository operations."""

import httpx
import asyncio
from typing import Dict, List, Any, Optional
from datetime import datetime

import structlog

logger = structlog.get_logger()


class GitHubClient:
    """Client for GitHub API operations."""
    
    BASE_URL = "https://api.github.com"
    
    def __init__(
        self,
        token: Optional[str] = None,
        app_id: Optional[str] = None,
        private_key: Optional[str] = None,
    ):
        self.token = token
        self.app_id = app_id
        self.private_key = private_key
        self._installation_tokens: Dict[str, str] = {}
        self._client = httpx.AsyncClient(
            base_url=self.BASE_URL,
            headers=self._get_headers(),
            timeout=30.0,
        )
    
    def _get_headers(self) -> Dict[str, str]:
        """Get headers for API requests."""
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        
        return headers
    
    async def close(self):
        """Close the HTTP client."""
        await self._client.aclose()
    
    async def get_file_content(
        self,
        owner: str,
        repo: str,
        path: str,
        ref: Optional[str] = None
    ) -> Optional[str]:
        """Get file content from repository."""
        params = {"ref": ref} if ref else {}
        
        try:
            response = await self._client.get(
                f"/repos/{owner}/{repo}/contents/{path}",
                params=params,
            )
            
            if response.status_code == 200:
                import base64
                data = response.json()
                if "content" in data:
                    return base64.b64decode(data["content"]).decode("utf-8")
            
            return None
            
        except Exception as e:
            logger.error("Failed to get file content", error=str(e))
            return None
    
    async def get_commit_diff(
        self,
        owner: str,
        repo: str,
        sha: str,
    ) -> Optional[str]:
        """Get commit diff."""
        try:
            response = await self._client.get(
                f"/repos/{owner}/{repo}/commits/{sha}",
                params={"diff": " unified"},
            )
            
            if response.status_code == 200:
                return response.text
            
            return None
            
        except Exception as e:
            logger.error("Failed to get commit diff", error=str(e))
            return None
    
    async def get_pull_request_files(
        self,
        owner: str,
        repo: str,
        pr_number: int,
    ) -> List[Dict[str, Any]]:
        """Get files changed in a pull request."""
        try:
            response = await self._client.get(
                f"/repos/{owner}/{repo}/pulls/{pr_number}/files",
            )
            
            if response.status_code == 200:
                return response.json()
            
            return []
            
        except Exception as e:
            logger.error("Failed to get PR files", error=str(e))
            return []
    
    async def create_pull_request(
        self,
        owner: str,
        repo: str,
        title: str,
        body: str,
        head: str,
        base: str = "main",
        maintainer_can_modify: bool = True,
    ) -> Optional[Dict[str, Any]]:
        """Create a new pull request."""
        try:
            response = await self._client.post(
                f"/repos/{owner}/{repo}/pulls",
                json={
                    "title": title,
                    "body": body,
                    "head": head,
                    "base": base,
                    "maintainer_can_modify": maintainer_can_modify,
                },
            )
            
            if response.status_code == 201:
                logger.info("PR created successfully")
                return response.json()
            
            logger.warning("Failed to create PR", status=response.status_code)
            return None
            
        except Exception as e:
            logger.error("Failed to create PR", error=str(e))
            return None
    
    async def update_pull_request(
        self,
        owner: str,
        repo: str,
        pr_number: int,
        title: Optional[str] = None,
        body: Optional[str] = None,
        state: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Update a pull request."""
        try:
            data = {}
            if title is not None:
                data["title"] = title
            if body is not None:
                data["body"] = body
            if state is not None:
                data["state"] = state
            
            if not data:
                return None
            
            response = await self._client.patch(
                f"/repos/{owner}/{repo}/pulls/{pr_number}",
                json=data,
            )
            
            if response.status_code == 200:
                return response.json()
            
            return None
            
        except Exception as e:
            logger.error("Failed to update PR", error=str(e))
            return None
    
    async def create_pr_comment(
        self,
        owner: str,
        repo: str,
        pr_number: int,
        body: str,
        commit_id: Optional[str] = None,
        path: Optional[str] = None,
        line: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        """Create a comment on a pull request."""
        try:
            if path and line:
                # Review comment
                data = {
                    "body": body,
                    "commit_id": commit_id,
                    "path": path,
                    "line": line,
                    "side": "RIGHT",
                }
                response = await self._client.post(
                    f"/repos/{owner}/{repo}/pulls/{pr_number}/comments",
                    json=data,
                )
            else:
                # Issue comment
                data = {"body": body}
                response = await self._client.post(
                    f"/repos/{owner}/{repo}/issues/{pr_number}/comments",
                    json=data,
                )
            
            if response.status_code == 201:
                return response.json()
            
            return None
            
        except Exception as e:
            logger.error("Failed to create PR comment", error=str(e))
            return None
    
    async def create_pr_review(
        self,
        owner: str,
        repo: str,
        pr_number: int,
        body: str,
        event: str = "COMMENT",
        comments: Optional[List[Dict]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Create a review on a pull request."""
        try:
            data = {
                "body": body,
                "event": event,
            }
            
            if comments:
                data["comments"] = comments
            
            response = await self._client.post(
                f"/repos/{owner}/{repo}/pulls/{pr_number}/reviews",
                json=data,
            )
            
            if response.status_code == 200:
                return response.json()
            
            return None
            
        except Exception as e:
            logger.error("Failed to create PR review", error=str(e))
            return None
    
    async def add_pr_labels(
        self,
        owner: str,
        repo: str,
        pr_number: int,
        labels: List[str],
    ) -> bool:
        """Add labels to a pull request."""
        try:
            response = await self._client.post(
                f"/repos/{owner}/{repo}/issues/{pr_number}/labels",
                json={"labels": labels},
            )
            
            return response.status_code == 200
            
        except Exception as e:
            logger.error("Failed to add PR labels", error=str(e))
            return False
    
    async def request_reviewers(
        self,
        owner: str,
        repo: str,
        pr_number: int,
        reviewers: Optional[List[str]] = None,
        team_reviewers: Optional[List[str]] = None,
    ) -> bool:
        """Request reviewers for a pull request."""
        try:
            data = {}
            if reviewers:
                data["reviewers"] = reviewers
            if team_reviewers:
                data["team_reviewers"] = team_reviewers
            
            if not data:
                return False
            
            response = await self._client.post(
                f"/repos/{owner}/{repo}/pulls/{pr_number}/requested_reviewers",
                json=data,
            )
            
            return response.status_code == 200
            
        except Exception as e:
            logger.error("Failed to request reviewers", error=str(e))
            return False
    
    async def get_pr_reviews(
        self,
        owner: str,
        repo: str,
        pr_number: int,
    ) -> List[Dict[str, Any]]:
        """Get reviews for a pull request."""
        try:
            response = await self._client.get(
                f"/repos/{owner}/{repo}/pulls/{pr_number}/reviews",
            )
            
            if response.status_code == 200:
                return response.json()
            
            return []
            
        except Exception as e:
            logger.error("Failed to get PR reviews", error=str(e))
            return []
    
    async def get_pr_comments(
        self,
        owner: str,
        repo: str,
        pr_number: int,
    ) -> List[Dict[str, Any]]:
        """Get comments on a pull request."""
        try:
            response = await self._client.get(
                f"/repos/{owner}/{repo}/pulls/{pr_number}/comments",
            )
            
            if response.status_code == 200:
                return response.json()
            
            return []
            
        except Exception as e:
            logger.error("Failed to get PR comments", error=str(e))
            return []
    
    async def create_branch(
        self,
        owner: str,
        repo: str,
        branch: str,
        sha: str,
    ) -> bool:
        """Create a new branch."""
        try:
            response = await self._client.post(
                f"/repos/{owner}/{repo}/git/refs",
                json={
                    "ref": f"refs/heads/{branch}",
                    "sha": sha,
                },
            )
            
            return response.status_code == 201
            
        except Exception as e:
            logger.error("Failed to create branch", error=str(e))
            return False
    
    async def update_file(
        self,
        owner: str,
        repo: str,
        path: str,
        content: str,
        message: str,
        sha: str,
        branch: str = "main",
    ) -> bool:
        """Update a file in the repository."""
        try:
            import base64
            response = await self._client.put(
                f"/repos/{owner}/{repo}/contents/{path}",
                json={
                    "message": message,
                    "content": base64.b64encode(content.encode()).decode(),
                    "sha": sha,
                    "branch": branch,
                },
            )
            
            return response.status_code == 200
            
        except Exception as e:
            logger.error("Failed to update file", error=str(e))
            return False
    
    async def create_file(
        self,
        owner: str,
        repo: str,
        path: str,
        content: str,
        message: str,
        branch: str = "main",
    ) -> bool:
        """Create a new file in the repository."""
        try:
            import base64
            response = await self._client.put(
                f"/repos/{owner}/{repo}/contents/{path}",
                json={
                    "message": message,
                    "content": base64.b64encode(content.encode()).decode(),
                    "branch": branch,
                },
            )
            
            return response.status_code == 201
            
        except Exception as e:
            logger.error("Failed to create file", error=str(e))
            return False
    
    async def get_branch(
        self,
        owner: str,
        repo: str,
        branch: str,
    ) -> Optional[Dict[str, Any]]:
        """Get branch information."""
        try:
            response = await self._client.get(
                f"/repos/{owner}/{repo}/branches/{branch}",
            )
            
            if response.status_code == 200:
                return response.json()
            
            return None
            
        except Exception as e:
            logger.error("Failed to get branch", error=str(e))
            return None
