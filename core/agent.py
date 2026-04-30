"""Base agent class for all specialized agents."""

import asyncio
import logging
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Callable
from datetime import datetime
from uuid import uuid4

import structlog

from .models import (
    AgentConfig,
    AgentMessage,
    AgentResponse,
    AgentStatus,
    MessageType,
    MessagePriority,
)

logger = structlog.get_logger()


class Agent(ABC):
    """Base class for all agents in the system."""
    
    def __init__(
        self,
        config: AgentConfig,
        message_bus: Optional[Any] = None,
    ):
        self.config = config
        self.agent_id = f"{config.name}_{uuid4().hex[:8]}"
        self.status = AgentStatus.IDLE
        self.message_bus = message_bus
        self.logger = logger.bind(agent=self.agent_id)
        self._handlers: Dict[MessageType, Callable] = {}
        self._current_task: Optional[str] = None
        self._task_start_time: Optional[datetime] = None
        self._metrics: Dict[str, Any] = {
            "tasks_processed": 0,
            "tasks_succeeded": 0,
            "tasks_failed": 0,
            "total_processing_time": 0.0,
        }
        
        self._register_default_handlers()
    
    def _register_default_handlers(self):
        """Register default message handlers."""
        self._handlers[MessageType.STATUS] = self._handle_status_request
        self._handlers[MessageType.HEARTBEAT] = self._handle_heartbeat
    
    @abstractmethod
    async def process_task(self, task: Dict[str, Any]) -> AgentResponse:
        """
        Process a task and return the result.
        Subclasses must implement this method.
        """
        pass
    
    @abstractmethod
    async def analyze(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Perform analysis on the given context.
        Subclasses must implement this method.
        """
        pass
    
    async def _handle_status_request(self, message: AgentMessage) -> AgentResponse:
        """Handle status request messages."""
        return AgentResponse(
            success=True,
            agent_name=self.config.name,
            task_id=message.id,
            result={
                "status": self.status.value,
                "current_task": self._current_task,
                "metrics": self._metrics,
            },
        )
    
    async def _handle_heartbeat(self, message: AgentMessage) -> AgentResponse:
        """Handle heartbeat messages."""
        return AgentResponse(
            success=True,
            agent_name=self.config.name,
            task_id=message.id,
            result={"status": self.status.value, "alive": True},
        )
    
    async def send_message(
        self,
        recipients: List[str],
        message_type: MessageType,
        content: Dict[str, Any],
        priority: MessagePriority = MessagePriority.NORMAL,
        correlation_id: Optional[str] = None,
    ) -> str:
        """Send a message to other agents."""
        if self.message_bus is None:
            self.logger.warning("No message bus available")
            return ""
        
        message = AgentMessage(
            sender=self.agent_id,
            recipients=recipients,
            message_type=message_type,
            priority=priority,
            content=content,
            correlation_id=correlation_id,
        )
        
        await self.message_bus.publish(message)
        return message.id
    
    async def receive_message(self, message: AgentMessage) -> Optional[AgentResponse]:
        """Receive and process a message."""
        handler = self._handlers.get(message.message_type)
        if handler:
            return await handler(message)
        
        if message.message_type == MessageType.TASK:
            return await self._handle_task(message)
        
        return None
    
    async def _handle_task(self, message: AgentMessage) -> AgentResponse:
        """Handle incoming task messages."""
        self.logger.info("Received task", task_id=message.id)
        self._current_task = message.id
        self._task_start_time = datetime.now()
        self.status = AgentStatus.RUNNING
        
        try:
            response = await self.process_task(message.content)
            self._metrics["tasks_processed"] += 1
            self._metrics["tasks_succeeded"] += 1
            
            if self._task_start_time:
                duration = (datetime.now() - self._task_start_time).total_seconds()
                self._metrics["total_processing_time"] += duration
            
            self.status = AgentStatus.IDLE
            return response
            
        except Exception as e:
            self.logger.error("Task failed", error=str(e))
            self._metrics["tasks_processed"] += 1
            self._metrics["tasks_failed"] += 1
            self.status = AgentStatus.FAILED
            
            return AgentResponse(
                success=False,
                agent_name=self.config.name,
                task_id=message.id,
                error=str(e),
            )
        finally:
            self._current_task = None
    
    async def execute(self, task: Dict[str, Any]) -> AgentResponse:
        """Execute a task with the agent."""
        self.logger.info("Executing task", task_type=type(task).__name__)
        start_time = datetime.now()
        
        try:
            response = await self.process_task(task)
            
            if self._task_start_time:
                duration = (datetime.now() - self._task_start_time).total_seconds()
                response.metrics["duration"] = duration
            
            return response
            
        except Exception as e:
            self.logger.error("Execution failed", error=str(e))
            return AgentResponse(
                success=False,
                agent_name=self.config.name,
                task_id=task.get("id", "unknown"),
                error=str(e),
            )
    
    async def start(self):
        """Start the agent."""
        self.logger.info("Starting agent")
        self.status = AgentStatus.RUNNING
    
    async def stop(self):
        """Stop the agent."""
        self.logger.info("Stopping agent")
        self.status = AgentStatus.STOPPED
    
    def get_metrics(self) -> Dict[str, Any]:
        """Get agent metrics."""
        return {
            **self._metrics,
            "status": self.status.value,
            "agent_id": self.agent_id,
        }
    
    def can_handle(self, capability: str) -> bool:
        """Check if agent has the required capability."""
        return capability in self.config.capabilities
