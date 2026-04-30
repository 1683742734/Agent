"""Event system for system-wide notifications."""

import asyncio
from typing import Dict, List, Callable, Any, Optional
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from uuid import uuid4

import structlog

logger = structlog.get_logger()


class EventType(str, Enum):
    """System event types."""
    AGENT_STARTED = "agent_started"
    AGENT_STOPPED = "agent_stopped"
    AGENT_ERROR = "agent_error"
    TASK_SUBMITTED = "task_submitted"
    TASK_COMPLETED = "task_completed"
    TASK_FAILED = "task_failed"
    WORKFLOW_STARTED = "workflow_started"
    WORKFLOW_COMPLETED = "workflow_completed"
    WORKFLOW_FAILED = "workflow_failed"
    ANALYSIS_COMPLETED = "analysis_completed"
    SECURITY_SCAN_COMPLETED = "security_scan_completed"
    OPTIMIZATION_COMPLETED = "optimization_completed"
    PR_CREATED = "pr_created"
    FEEDBACK_RECEIVED = "feedback_received"
    SYSTEM_ERROR = "system_error"


@dataclass
class Event:
    """System event structure."""
    id: str = field(default_factory=lambda: f"evt_{uuid4().hex[:12]}")
    event_type: EventType = EventType.SYSTEM_ERROR
    source: str = ""
    data: Dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)
    correlation_id: Optional[str] = None


class EventSystem:
    """Central event distribution system."""
    
    def __init__(self):
        self._handlers: Dict[EventType, List[Callable]] = {}
        self._event_history: List[Event] = []
        self._max_history = 5000
        self._lock = asyncio.Lock()
        
    def subscribe(self, event_type: EventType, handler: Callable):
        """Subscribe to an event type."""
        if event_type not in self._handlers:
            self._handlers[event_type] = []
        
        self._handlers[event_type].append(handler)
        logger.debug("Handler subscribed", event_type=event_type.value)
    
    def unsubscribe(self, event_type: EventType, handler: Callable):
        """Unsubscribe from an event type."""
        if event_type in self._handlers:
            try:
                self._handlers[event_type].remove(handler)
                logger.debug("Handler unsubscribed", event_type=event_type.value)
            except ValueError:
                pass
    
    async def publish(self, event: Event) -> str:
        """Publish an event to all subscribers."""
        async with self._lock:
            self._event_history.append(event)
            if len(self._event_history) > self._max_history:
                self._event_history = self._event_history[-self._max_history:]
        
        handlers = self._handlers.get(event.event_type, [])
        results = []
        
        for handler in handlers:
            try:
                if asyncio.iscoroutinefunction(handler):
                    result = await handler(event)
                else:
                    result = handler(event)
                results.append(result)
            except Exception as e:
                logger.error(
                    "Event handler error",
                    event_type=event.event_type.value,
                    error=str(e)
                )
        
        logger.debug(
            "Event published",
            event_id=event.id,
            event_type=event.event_type.value,
            handlers_count=len(handlers),
        )
        
        return event.id
    
    def emit(
        self,
        event_type: EventType,
        source: str,
        data: Dict[str, Any] = None,
        correlation_id: Optional[str] = None,
    ) -> Event:
        """Emit a new event."""
        event = Event(
            event_type=event_type,
            source=source,
            data=data or {},
            correlation_id=correlation_id,
        )
        
        asyncio.create_task(self.publish(event))
        return event
    
    def get_history(
        self,
        event_type: Optional[EventType] = None,
        source: Optional[str] = None,
        limit: int = 100,
    ) -> List[Event]:
        """Get event history with optional filters."""
        events = self._event_history
        
        if event_type:
            events = [e for e in events if e.event_type == event_type]
        
        if source:
            events = [e for e in events if e.source == source]
        
        return events[-limit:]
    
    def get_stats(self) -> Dict[str, Any]:
        """Get event system statistics."""
        event_counts = {}
        for event in self._event_history:
            event_type = event.event_type.value
            event_counts[event_type] = event_counts.get(event_type, 0) + 1
        
        return {
            "total_events": len(self._event_history),
            "event_counts": event_counts,
            "subscribed_types": len(self._handlers),
        }
