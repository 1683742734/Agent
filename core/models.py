"""Agent configuration and data models."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional, List, Dict
from datetime import datetime
from pydantic import BaseModel, Field


class AgentStatus(str, Enum):
    """Agent operational status."""
    IDLE = "idle"
    RUNNING = "running"
    WAITING = "waiting"
    COMPLETED = "completed"
    FAILED = "failed"
    STOPPED = "stopped"


class TaskPriority(str, Enum):
    """Task priority levels."""
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass
class AgentConfig:
    """Configuration for an agent instance."""
    name: str
    capabilities: List[str] = field(default_factory=list)
    priority: int = 5
    timeout: int = 300
    max_retries: int = 3
    model: str = "gpt-4-turbo-preview"
    temperature: float = 0.7
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AgentConfig":
        return cls(
            name=data.get("name", "Unknown"),
            capabilities=data.get("capabilities", []),
            priority=data.get("priority", 5),
            timeout=data.get("timeout", 300),
            max_retries=data.get("max_retries", 3),
            model=data.get("model", "gpt-4-turbo-preview"),
            temperature=data.get("temperature", 0.7),
        )


class MessageType(str, Enum):
    """Types of messages between agents."""
    TASK = "task"
    RESULT = "result"
    STATUS = "status"
    QUERY = "query"
    RESPONSE = "response"
    HEARTBEAT = "heartbeat"
    ERROR = "error"
    CANCEL = "cancel"


class MessagePriority(str, Enum):
    """Message priority levels."""
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"


class AgentMessage(BaseModel):
    """Message structure for agent communication."""
    id: str = Field(default_factory=lambda: f"msg_{datetime.now().timestamp()}")
    sender: str
    recipients: List[str] = Field(default_factory=list)
    message_type: MessageType
    priority: MessagePriority = MessagePriority.NORMAL
    content: Dict[str, Any] = Field(default_factory=dict)
    metadata: Dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=datetime.now)
    correlation_id: Optional[str] = None
    reply_to: Optional[str] = None
    
    class Config:
        use_enum_values = True


class AgentResponse(BaseModel):
    """Response structure from agent operations."""
    success: bool
    agent_name: str
    task_id: str
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    metrics: Dict[str, Any] = Field(default_factory=dict)
    confidence: float = 0.0
    suggestions: List[str] = Field(default_factory=list)
    timestamp: datetime = Field(default_factory=datetime.now)
    
    class Config:
        use_enum_values = True


class TaskResult(BaseModel):
    """Aggregated task result."""
    task_id: str
    status: AgentStatus
    agent_results: List[AgentResponse] = Field(default_factory=list)
    aggregated_result: Dict[str, Any] = Field(default_factory=dict)
    total_duration: float = 0.0
    errors: List[str] = Field(default_factory=list)
    recommendations: List[str] = Field(default_factory=list)
