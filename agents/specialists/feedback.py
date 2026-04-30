"""Feedback agent for handling human-AI iterative refinement and collaboration."""

import re
from typing import Dict, List, Any, Optional, Set
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

import structlog

from core.agent import Agent
from core.models import AgentConfig, AgentResponse, AgentStatus

logger = structlog.get_logger()


class FeedbackType(str, Enum):
    """Types of feedback from human reviewers."""
    APPROVE = "approve"
    REQUEST_CHANGES = "request_changes"
    COMMENT = "comment"
    REJECT = "reject"


class FeedbackStatus(str, Enum):
    """Status of feedback processing."""
    PENDING = "pending"
    PROCESSING = "processing"
    ADDRESSED = "addressed"
    DISMISSED = "dismissed"


@dataclass
class FeedbackItem:
    """Represents a single feedback item."""
    feedback_id: str
    feedback_type: FeedbackType
    author: str
    content: str
    file_path: Optional[str]
    line_number: Optional[int]
    timestamp: datetime
    status: FeedbackStatus = FeedbackStatus.PENDING
    replies: List["FeedbackItem"] = None
    
    def __post_init__(self):
        if self.replies is None:
            self.replies = []


@dataclass
class Revision:
    """Represents a revision based on feedback."""
    revision_id: str
    feedback_id: str
    changes: List[Dict[str, Any]]
    description: str
    created_at: datetime


class FeedbackAgent(Agent):
    """Agent specialized in handling human feedback and iterative refinement."""
    
    def __init__(self, config: AgentConfig, message_bus: Any = None):
        super().__init__(config, message_bus)
        self.feedback_history: Dict[str, List[FeedbackItem]] = {}
        self.revisions: Dict[str, List[Revision]] = {}
        self.approval_thresholds = {
            "approve": 2,
            "request_changes": 1,
            "reject": 1,
        }
    
    async def analyze(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Analyze feedback and generate refinement suggestions."""
        feedback_items = context.get("feedback", [])
        current_code = context.get("current_code", "")
        analysis_results = context.get("analysis_results", {})
        
        processed_feedback = self._process_feedback(feedback_items)
        
        sentiment = self._analyze_sentiment(processed_feedback)
        patterns = self._identify_feedback_patterns(processed_feedback)
        revisions = self._generate_revision_suggestions(
            processed_feedback,
            current_code,
            analysis_results
        )
        
        approval_status = self._calculate_approval_status(processed_feedback)
        
        return {
            "feedback_summary": {
                "total": len(feedback_items),
                "by_type": self._count_by_type(processed_feedback),
                "by_status": self._count_by_status(processed_feedback),
            },
            "sentiment_analysis": sentiment,
            "patterns": patterns,
            "revisions": [self._revision_to_dict(r) for r in revisions],
            "approval_status": approval_status,
            "recommendations": self._generate_recommendations(processed_feedback, patterns),
        }
    
    def _process_feedback(self, feedback_items: List[Dict]) -> List[FeedbackItem]:
        """Process raw feedback into structured items."""
        processed = []
        
        for item in feedback_items:
            feedback_type = self._parse_feedback_type(item.get("type", ""))
            
            processed.append(FeedbackItem(
                feedback_id=item.get("id", f"fb_{len(processed)}"),
                feedback_type=feedback_type,
                author=item.get("author", "anonymous"),
                content=item.get("content", ""),
                file_path=item.get("file_path"),
                line_number=item.get("line_number"),
                timestamp=datetime.fromisoformat(item.get("timestamp", datetime.now().isoformat())),
            ))
        
        return processed
    
    def _parse_feedback_type(self, type_str: str) -> FeedbackType:
        """Parse feedback type string."""
        type_map = {
            "approve": FeedbackType.APPROVE,
            "approved": FeedbackType.APPROVE,
            "request_changes": FeedbackType.REQUEST_CHANGES,
            "changes_requested": FeedbackType.REQUEST_CHANGES,
            "comment": FeedbackType.COMMENT,
            "reject": FeedbackType.REJECT,
            "rejected": FeedbackType.REJECT,
        }
        
        return type_map.get(type_str.lower(), FeedbackType.COMMENT)
    
    def _analyze_sentiment(self, feedback_items: List[FeedbackItem]) -> Dict[str, Any]:
        """Analyze sentiment of feedback."""
        positive_keywords = {
            "good", "great", "excellent", "love", "perfect", "nice",
            "well", "better", "improved", "thanks", "thank", "appreciate",
        }
        
        negative_keywords = {
            "bad", "wrong", "issue", "problem", "bug", "error", "fail",
            "broken", "terrible", "hate", "disappointing", "concern",
        }
        
        positive_count = 0
        negative_count = 0
        neutral_count = 0
        
        for item in feedback_items:
            content_lower = item.content.lower()
            
            has_positive = any(kw in content_lower for kw in positive_keywords)
            has_negative = any(kw in content_lower for kw in negative_keywords)
            
            if has_positive and not has_negative:
                positive_count += 1
            elif has_negative and not has_positive:
                negative_count += 1
            else:
                neutral_count += 1
        
        total = len(feedback_items) or 1
        
        return {
            "positive": positive_count,
            "negative": negative_count,
            "neutral": neutral_count,
            "sentiment_score": round((positive_count - negative_count) / total, 2),
            "overall": (
                "positive" if positive_count > negative_count
                else "negative" if negative_count > positive_count
                else "neutral"
            ),
        }
    
    def _identify_feedback_patterns(self, feedback_items: List[FeedbackItem]) -> List[str]:
        """Identify common patterns in feedback."""
        patterns = []
        file_groups: Dict[str, List[FeedbackItem]] = {}
        
        for item in feedback_items:
            if item.file_path:
                if item.file_path not in file_groups:
                    file_groups[item.file_path] = []
                file_groups[item.file_path].append(item)
        
        for file_path, items in file_groups.items():
            if len(items) > 2:
                patterns.append(f"Multiple feedback on {file_path}: {len(items)} items")
        
        # Pattern: repeated similar feedback
        content_hashes: Dict[str, int] = {}
        for item in feedback_items:
            key = self._normalize_content(item.content)
            if key:
                content_hashes[key] = content_hashes.get(key, 0) + 1
        
        repeated = [k for k, v in content_hashes.items() if v > 1]
        if repeated:
            patterns.append(f"Repeated feedback detected: {len(repeated)} unique patterns")
        
        # Pattern: focus areas
        code_related = sum(
            1 for f in feedback_items
            if any(keyword in f.content.lower() for keyword in ["code", "function", "method", "class"])
        )
        if code_related > len(feedback_items) * 0.5:
            patterns.append("Focus on code quality issues")
        
        security_related = sum(
            1 for f in feedback_items
            if any(keyword in f.content.lower() for keyword in ["security", "vulnerable", "safe", "risk"])
        )
        if security_related > 0:
            patterns.append(f"Security concerns raised: {security_related} items")
        
        return patterns
    
    def _normalize_content(self, content: str) -> str:
        """Normalize content for pattern matching."""
        normalized = re.sub(r'[^\w\s]', '', content.lower())
        normalized = re.sub(r'\s+', ' ', normalized).strip()
        return normalized[:50] if normalized else ""
    
    def _generate_revision_suggestions(
        self,
        feedback_items: List[FeedbackItem],
        current_code: str,
        analysis_results: Dict
    ) -> List[Revision]:
        """Generate revision suggestions based on feedback."""
        revisions = []
        
        for item in feedback_items:
            if item.feedback_type == FeedbackType.REQUEST_CHANGES:
                changes = self._extract_changes_from_feedback(item, current_code)
                
                if changes:
                    revisions.append(Revision(
                        revision_id=f"rev_{item.feedback_id}",
                        feedback_id=item.feedback_id,
                        changes=changes,
                        description=f"Address feedback: {item.content[:100]}",
                        created_at=datetime.now(),
                    ))
        
        return revisions
    
    def _extract_changes_from_feedback(
        self,
        feedback: FeedbackItem,
        current_code: str
    ) -> List[Dict[str, Any]]:
        """Extract specific code changes from feedback."""
        changes = []
        
        content = feedback.content.lower()
        
        if any(word in content for word in ["rename", "renamed", "name"]):
            changes.append({
                "type": "rename",
                "target": "identifiers",
                "suggestion": "Consider renaming variables/functions for clarity",
            })
        
        if any(word in content for word in ["extract", "split", "separate"]):
            changes.append({
                "type": "refactor",
                "target": "functions",
                "suggestion": "Consider extracting long functions into smaller units",
            })
        
        if any(word in content for word in ["add", "missing", "lack"]):
            changes.append({
                "type": "add",
                "target": "validation",
                "suggestion": "Consider adding input validation or error handling",
            })
        
        if any(word in content for word in ["document", "doc", "comment"]):
            changes.append({
                "type": "document",
                "target": "documentation",
                "suggestion": "Add documentation or comments",
            })
        
        if any(word in content for word in ["test", "testing"]):
            changes.append({
                "type": "add",
                "target": "tests",
                "suggestion": "Add or update tests",
            })
        
        return changes
    
    def _calculate_approval_status(self, feedback_items: List[FeedbackItem]) -> Dict[str, Any]:
        """Calculate overall approval status based on feedback."""
        votes = {ft.value: 0 for ft in FeedbackType}
        
        for item in feedback_items:
            votes[item.feedback_type.value] += 1
        
        approves = votes.get("approve", 0)
        changes_requested = votes.get("request_changes", 0)
        rejects = votes.get("reject", 0)
        
        # Determine status
        if rejects >= self.approval_thresholds["reject"]:
            status = "rejected"
        elif approves >= self.approval_thresholds["approve"]:
            status = "approved"
        elif changes_requested >= self.approval_thresholds["request_changes"]:
            status = "changes_requested"
        elif approves > 0:
            status = "partially_approved"
        else:
            status = "pending"
        
        return {
            "status": status,
            "votes": votes,
            "approval_score": self._calculate_approval_score(approves, changes_requested, rejects),
            "reviewers_count": len(set(f.author for f in feedback_items)),
        }
    
    def _calculate_approval_score(
        self,
        approves: int,
        changes_requested: int,
        rejects: int
    ) -> float:
        """Calculate approval score (0-1)."""
        if not approves and not changes_requested and not rejects:
            return 0.5  # Neutral
        
        total = approves + changes_requested + rejects
        
        # Weight: approve = +1, changes_requested = 0, reject = -1
        score = (approves - rejects) / total
        
        return round((score + 1) / 2, 2)  # Normalize to 0-1
    
    def _count_by_type(self, feedback_items: List[FeedbackItem]) -> Dict[str, int]:
        """Count feedback by type."""
        counts = {ft.value: 0 for ft in FeedbackType}
        for item in feedback_items:
            counts[item.feedback_type.value] += 1
        return counts
    
    def _count_by_status(self, feedback_items: List[FeedbackItem]) -> Dict[str, int]:
        """Count feedback by status."""
        counts = {fs.value: 0 for fs in FeedbackStatus}
        for item in feedback_items:
            counts[item.status.value] += 1
        return counts
    
    def _generate_recommendations(
        self,
        feedback_items: List[FeedbackItem],
        patterns: List[str]
    ) -> List[str]:
        """Generate recommendations based on feedback analysis."""
        recommendations = []
        
        if len(feedback_items) == 0:
            recommendations.append("No feedback received yet. Awaiting reviewer input.")
            return recommendations
        
        status = self._calculate_approval_status(feedback_items)
        
        if status["status"] == "approved":
            recommendations.append("All required approvals received. Ready to merge.")
        elif status["status"] == "rejected":
            recommendations.append("PR has been rejected. Consider addressing concerns and resubmitting.")
        elif status["status"] == "changes_requested":
            recommendations.append("Changes requested. Address feedback before requesting re-review.")
        
        sentiment = self._analyze_sentiment(feedback_items)
        if sentiment["negative"] > sentiment["positive"]:
            recommendations.append(
                "Negative feedback detected. Review concerns carefully before proceeding."
            )
        
        if patterns:
            recommendations.append(f"Identified patterns: {', '.join(patterns[:3])}")
        
        # Specific recommendations based on feedback type counts
        type_counts = self._count_by_type(feedback_items)
        if type_counts.get("comment", 0) > 5:
            recommendations.append("Many comments received. Consider addressing all before merging.")
        
        return recommendations
    
    def _revision_to_dict(self, revision: Revision) -> Dict[str, Any]:
        """Convert revision to dictionary."""
        return {
            "revision_id": revision.revision_id,
            "feedback_id": revision.feedback_id,
            "changes": revision.changes,
            "description": revision.description,
            "created_at": revision.created_at.isoformat(),
        }
    
    async def process_task(self, task: Dict[str, Any]) -> AgentResponse:
        """Process a feedback handling task."""
        self.logger.info("Processing feedback task", task_id=task.get("id"))
        
        try:
            result = await self.analyze(task)
            
            approval_status = result.get("approval_status", {})
            status = approval_status.get("status", "pending")
            
            return AgentResponse(
                success=True,
                agent_name=self.config.name,
                task_id=task.get("id", "unknown"),
                result=result,
                confidence=0.9,
                suggestions=result.get("recommendations", []),
            )
            
        except Exception as e:
            self.logger.error("Feedback processing failed", error=str(e))
            return AgentResponse(
                success=False,
                agent_name=self.config.name,
                task_id=task.get("id", "unknown"),
                error=str(e),
            )
    
    def add_feedback(self, task_id: str, feedback: FeedbackItem):
        """Add feedback to the history."""
        if task_id not in self.feedback_history:
            self.feedback_history[task_id] = []
        
        self.feedback_history[task_id].append(feedback)
    
    def get_feedback_history(self, task_id: str) -> List[FeedbackItem]:
        """Get feedback history for a task."""
        return self.feedback_history.get(task_id, [])
    
    def update_feedback_status(
        self,
        task_id: str,
        feedback_id: str,
        new_status: FeedbackStatus
    ):
        """Update status of a feedback item."""
        if task_id in self.feedback_history:
            for feedback in self.feedback_history[task_id]:
                if feedback.feedback_id == feedback_id:
                    feedback.status = new_status
                    break
