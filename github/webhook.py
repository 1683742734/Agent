"""GitHub webhook handler for processing repository events."""

import hmac
import hashlib
import json
import asyncio
from typing import Dict, List, Any, Optional, Callable
from datetime import datetime
from enum import Enum
from dataclasses import dataclass

import structlog

logger = structlog.get_logger()


class WebhookEvent(str, Enum):
    """GitHub webhook event types."""
    PULL_REQUEST = "pull_request"
    PUSH = "push"
    ISSUE_COMMENT = "issue_comment"
    PULL_REQUEST_REVIEW = "pull_request_review"
    PULL_REQUEST_REVIEW_COMMENT = "pull_request_review_comment"
    CHECK_RUN = "check_run"
    CHECK_SUITE = "check_suite"
    STATUS = "status"


@dataclass
class WebhookPayload:
    """Structured webhook payload."""
    event: WebhookEvent
    action: str
    repository: Dict[str, Any]
    sender: Dict[str, Any]
    data: Dict[str, Any]
    timestamp: datetime = None
    
    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.now()


class GitHubWebhookHandler:
    """Handler for GitHub webhooks."""
    
    def __init__(
        self,
        webhook_secret: Optional[str] = None,
        event_callbacks: Optional[Dict[WebhookEvent, Callable]] = None,
    ):
        self.webhook_secret = webhook_secret
        self.event_callbacks = event_callbacks or {}
        self.event_history: List[WebhookPayload] = []
        self._lock = asyncio.Lock()
    
    def verify_signature(
        self,
        payload: bytes,
        signature: str,
        event: str
    ) -> bool:
        """Verify the webhook signature."""
        if not self.webhook_secret:
            logger.warning("No webhook secret configured")
            return True
        
        if not signature:
            return False
        
        expected_signature = "sha256=" + hmac.new(
            self.webhook_secret.encode(),
            payload,
            hashlib.sha256
        ).hexdigest()
        
        return hmac.compare_digest(expected_signature, signature)
    
    async def handle_webhook(
        self,
        payload: bytes,
        headers: Dict[str, str],
    ) -> Optional[WebhookPayload]:
        """Handle an incoming webhook."""
        event_name = headers.get("X-GitHub-Event", "")
        delivery_id = headers.get("X-GitHub-Delivery", "")
        signature = headers.get("X-Hub-Signature-256", "")
        
        if not self.verify_signature(payload, signature, event_name):
            logger.warning("Invalid webhook signature", delivery_id=delivery_id)
            return None
        
        try:
            data = json.loads(payload.decode("utf-8"))
        except json.JSONDecodeError as e:
            logger.error("Invalid JSON in webhook payload", error=str(e))
            return None
        
        event = self._parse_event(event_name)
        action = data.get("action", "")
        
        webhook_payload = WebhookPayload(
            event=event,
            action=action,
            repository=data.get("repository", {}),
            sender=data.get("sender", {}),
            data=data,
        )
        
        async with self._lock:
            self.event_history.append(webhook_payload)
            if len(self.event_history) > 1000:
                self.event_history = self.event_history[-1000:]
        
        if event in self.event_callbacks:
            callback = self.event_callbacks[event]
            if asyncio.iscoroutinefunction(callback):
                await callback(webhook_payload)
            else:
                callback(webhook_payload)
        
        logger.info(
            "Webhook processed",
            event=event.value,
            action=action,
            delivery_id=delivery_id,
        )
        
        return webhook_payload
    
    def _parse_event(self, event_name: str) -> WebhookEvent:
        """Parse event name to WebhookEvent enum."""
        event_map = {
            "pull_request": WebhookEvent.PULL_REQUEST,
            "push": WebhookEvent.PUSH,
            "issue_comment": WebhookEvent.ISSUE_COMMENT,
            "pull_request_review": WebhookEvent.PULL_REQUEST_REVIEW,
            "pull_request_review_comment": WebhookEvent.PULL_REQUEST_REVIEW_COMMENT,
            "check_run": WebhookEvent.CHECK_RUN,
            "check_suite": WebhookEvent.CHECK_SUITE,
            "status": WebhookEvent.STATUS,
        }
        
        return event_map.get(event_name, WebhookEvent.PUSH)
    
    def register_callback(self, event: WebhookEvent, callback: Callable):
        """Register a callback for a specific event type."""
        self.event_callbacks[event] = callback
        logger.info("Callback registered", event=event.value)
    
    def unregister_callback(self, event: WebhookEvent):
        """Unregister callback for an event type."""
        if event in self.event_callbacks:
            del self.event_callbacks[event]
            logger.info("Callback unregistered", event=event.value)
    
    def extract_pr_info(self, payload: WebhookPayload) -> Dict[str, Any]:
        """Extract pull request information from payload."""
        pr_data = payload.data.get("pull_request", {})
        
        return {
            "number": pr_data.get("number"),
            "title": pr_data.get("title"),
            "body": pr_data.get("body"),
            "state": pr_data.get("state"),
            "author": pr_data.get("user", {}).get("login"),
            "head": {
                "sha": pr_data.get("head", {}).get("sha"),
                "ref": pr_data.get("head", {}).get("ref"),
            },
            "base": {
                "sha": pr_data.get("base", {}).get("sha"),
                "ref": pr_data.get("base", {}).get("ref"),
            },
            "changed_files": pr_data.get("changed_files"),
            "additions": pr_data.get("additions"),
            "deletions": pr_data.get("deletions"),
            "url": pr_data.get("html_url"),
            "repository": {
                "full_name": payload.repository.get("full_name"),
                "owner": payload.repository.get("owner", {}).get("login"),
                "name": payload.repository.get("name"),
            },
        }
    
    def extract_push_info(self, payload: WebhookPayload) -> Dict[str, Any]:
        """Extract push event information from payload."""
        return {
            "ref": payload.data.get("ref"),
            "before": payload.data.get("before"),
            "after": payload.data.get("after"),
            "commits": [
                {
                    "sha": c.get("id"),
                    "message": c.get("message"),
                    "author": c.get("author", {}).get("name"),
                    "timestamp": c.get("timestamp"),
                }
                for c in payload.data.get("commits", [])
            ],
            "pusher": payload.data.get("pusher", {}).get("name"),
            "repository": {
                "full_name": payload.repository.get("full_name"),
            },
        }
    
    def extract_review_info(self, payload: WebhookPayload) -> Dict[str, Any]:
        """Extract review information from payload."""
        review = payload.data.get("review", {})
        
        return {
            "state": review.get("state"),
            "body": review.get("body"),
            "author": review.get("user", {}).get("login"),
            "pr_number": payload.data.get("pull_request", {}).get("number"),
            "commit_sha": review.get("commit_id"),
            "comments": review.get("_links", {}).get("comments", {}).get("href"),
        }
    
    def get_event_history(
        self,
        event_type: Optional[WebhookEvent] = None,
        limit: int = 100
    ) -> List[WebhookPayload]:
        """Get webhook event history."""
        events = self.event_history
        
        if event_type:
            events = [e for e in events if e.event == event_type]
        
        return events[-limit:]
