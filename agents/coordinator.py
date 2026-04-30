"""Coordinator agent for workflow orchestration and task management."""

import asyncio
import logging
from typing import Dict, List, Any, Optional, Set
from datetime import datetime
from dataclasses import dataclass, field
from enum import Enum
from uuid import uuid4

import structlog

from core.agent import Agent
from core.models import (
    AgentConfig,
    AgentMessage,
    AgentResponse,
    AgentStatus,
    MessageType,
    MessagePriority,
    TaskResult,
)
from core.event_system import EventSystem, EventType

logger = structlog.get_logger()


class TaskStatus(str, Enum):
    """Status of a task in the workflow."""
    PENDING = "pending"
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class TaskRequest:
    """Request structure for a new task."""
    task_id: str = field(default_factory=lambda: f"task_{uuid4().hex[:12]}")
    task_type: str = ""
    priority: int = 5
    payload: Dict[str, Any] = field(default_factory=dict)
    required_agents: List[str] = field(default_factory=list)
    dependencies: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=datetime.now)
    timeout: int = 300


@dataclass 
class WorkflowState:
    """Current state of a workflow execution."""
    workflow_id: str
    tasks: Dict[str, TaskRequest] = field(default_factory=dict)
    task_results: Dict[str, AgentResponse] = field(default_factory=dict)
    task_status: Dict[str, TaskStatus] = field(default_factory=dict)
    dependencies: Dict[str, List[str]] = field(default_factory=dict)
    current_iteration: int = 0
    max_iterations: int = 5
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    error: Optional[str] = None


class Coordinator(Agent):
    """Coordinator agent for orchestrating multi-agent workflows."""
    
    def __init__(
        self,
        config: AgentConfig,
        message_bus: Any,
        event_system: EventSystem,
    ):
        super().__init__(config, message_bus)
        self.event_system = event_system
        self.workflows: Dict[str, WorkflowState] = {}
        self.active_tasks: Dict[str, TaskRequest] = {}
        self.agent_registry: Dict[str, Agent] = {}
        self.task_queue: asyncio.PriorityQueue = asyncio.PriorityQueue()
        self._worker_tasks: List[asyncio.Task] = []
        self._max_parallel = 3
        self._lock = asyncio.Lock()
        
        self._register_coordinator_handlers()
    
    def _register_coordinator_handlers(self):
        """Register coordinator-specific message handlers."""
        self._handlers[MessageType.TASK] = self._handle_task_request
        self._handlers[MessageType.RESULT] = self._handle_result
        self._handlers[MessageType.CANCEL] = self._handle_cancel
    
    def register_agent(self, agent: Agent):
        """Register an agent with the coordinator."""
        self.agent_registry[agent.agent_id] = agent
        self.agent_registry[agent.config.name] = agent
        logger.info("Agent registered", agent_id=agent.agent_id, name=agent.config.name)
    
    def unregister_agent(self, agent_id: str):
        """Unregister an agent from the coordinator."""
        if agent_id in self.agent_registry:
            agent = self.agent_registry.pop(agent_id)
            if agent.config.name in self.agent_registry:
                self.agent_registry.pop(agent.config.name)
            logger.info("Agent unregistered", agent_id=agent_id)
    
    def get_available_agent(self, capability: str) -> Optional[Agent]:
        """Get an available agent with the required capability."""
        for agent in self.agent_registry.values():
            if agent.status == AgentStatus.IDLE and agent.can_handle(capability):
                return agent
        return None
    
    async def submit_task(self, task: TaskRequest) -> str:
        """Submit a new task to the coordinator."""
        async with self._lock:
            self.active_tasks[task.task_id] = task
            self.task_queue.put_nowait((task.priority, task.task_id))
        
        self.event_system.emit(
            EventType.TASK_SUBMITTED,
            source=self.agent_id,
            data={"task_id": task.task_id, "task_type": task.task_type},
        )
        
        logger.info("Task submitted", task_id=task.task_id, task_type=task.task_type)
        return task.task_id
    
    async def create_workflow(
        self,
        workflow_id: str,
        tasks: List[TaskRequest],
        max_iterations: int = 5,
    ) -> WorkflowState:
        """Create and initialize a new workflow."""
        workflow = WorkflowState(
            workflow_id=workflow_id,
            tasks={t.task_id: t for t in tasks},
            dependencies=self._build_dependency_graph(tasks),
            max_iterations=max_iterations,
        )
        
        for task in tasks:
            workflow.task_status[task.task_id] = TaskStatus.PENDING
        
        async with self._lock:
            self.workflows[workflow_id] = workflow
        
        self.event_system.emit(
            EventType.WORKFLOW_STARTED,
            source=self.agent_id,
            data={"workflow_id": workflow_id, "task_count": len(tasks)},
        )
        
        return workflow
    
    def _build_dependency_graph(self, tasks: List[TaskRequest]) -> Dict[str, List[str]]:
        """Build a dependency graph from task dependencies."""
        graph: Dict[str, List[str]] = {}
        for task in tasks:
            graph[task.task_id] = task.dependencies.copy()
        return graph
    
    async def execute_workflow(self, workflow_id: str) -> TaskResult:
        """Execute a complete workflow."""
        workflow = self.workflows.get(workflow_id)
        if not workflow:
            raise ValueError(f"Workflow not found: {workflow_id}")
        
        workflow.started_at = datetime.now()
        result = TaskResult(
            task_id=workflow_id,
            status=AgentStatus.RUNNING,
        )
        
        try:
            while workflow.current_iteration < workflow.max_iterations:
                completed = await self._execute_iteration(workflow)
                result.agent_results.extend(completed)
                
                if all(
                    status == TaskStatus.COMPLETED 
                    for status in workflow.task_status.values()
                ):
                    break
                
                workflow.current_iteration += 1
            
            pending = sum(
                1 for s in workflow.task_status.values() 
                if s not in (TaskStatus.COMPLETED, TaskStatus.FAILED)
            )
            
            if pending == 0:
                result.status = AgentStatus.COMPLETED
                result.aggregated_result = self._aggregate_results(workflow)
            else:
                result.status = AgentStatus.FAILED
                result.errors = [f"{pending} tasks incomplete after {workflow.max_iterations} iterations"]
            
        except Exception as e:
            result.status = AgentStatus.FAILED
            result.errors.append(str(e))
            workflow.error = str(e)
        finally:
            workflow.completed_at = datetime.now()
            result.total_duration = (
                workflow.completed_at - workflow.started_at
            ).total_seconds() if workflow.started_at else 0
        
        return result
    
    async def _execute_iteration(self, workflow: WorkflowState) -> List[AgentResponse]:
        """Execute one iteration of the workflow."""
        ready_tasks = self._get_ready_tasks(workflow)
        results = []
        
        if not ready_tasks:
            return results
        
        tasks_to_run = ready_tasks[:self._max_parallel]
        
        async with asyncio.TaskGroup() as tg:
            for task in tasks_to_run:
                workflow.task_status[task.task_id] = TaskStatus.RUNNING
                tg.create_task(self._execute_single_task(workflow, task))
        
        return results
    
    def _get_ready_tasks(self, workflow: WorkflowState) -> List[TaskRequest]:
        """Get tasks that are ready to execute based on dependencies."""
        ready = []
        for task_id, status in workflow.task_status.items():
            if status != TaskStatus.PENDING:
                continue
            
            task = workflow.tasks[task_id]
            dependencies = workflow.dependencies.get(task_id, [])
            
            if all(
                workflow.task_status.get(dep) == TaskStatus.COMPLETED
                for dep in dependencies
            ):
                ready.append(task)
        
        return sorted(ready, key=lambda t: t.priority)
    
    async def _execute_single_task(
        self,
        workflow: WorkflowState,
        task: TaskRequest,
    ) -> AgentResponse:
        """Execute a single task."""
        try:
            required_capability = task.task_type
            agent = self.get_available_agent(required_capability)
            
            if not agent:
                for cap in task.required_agents:
                    agent = self.get_available_agent(cap)
                    if agent:
                        break
            
            if not agent:
                raise RuntimeError(f"No available agent for task {task.task_id}")
            
            response = await agent.execute(task.payload)
            workflow.task_results[task.task_id] = response
            workflow.task_status[task.task_id] = (
                TaskStatus.COMPLETED if response.success else TaskStatus.FAILED
            )
            
            return response
            
        except Exception as e:
            logger.error("Task execution failed", task_id=task.task_id, error=str(e))
            workflow.task_status[task.task_id] = TaskStatus.FAILED
            return AgentResponse(
                success=False,
                agent_name=self.config.name,
                task_id=task.task_id,
                error=str(e),
            )
    
    def _aggregate_results(self, workflow: WorkflowState) -> Dict[str, Any]:
        """Aggregate results from all tasks in the workflow."""
        aggregated = {
            "workflow_id": workflow.workflow_id,
            "iterations": workflow.current_iteration,
            "total_tasks": len(workflow.tasks),
            "completed_tasks": sum(
                1 for s in workflow.task_status.values()
                if s == TaskStatus.COMPLETED
            ),
            "failed_tasks": sum(
                1 for s in workflow.task_status.values()
                if s == TaskStatus.FAILED
            ),
            "results": {},
        }
        
        for task_id, response in workflow.task_results.items():
            aggregated["results"][task_id] = {
                "success": response.success,
                "result": response.result,
                "confidence": response.confidence,
                "suggestions": response.suggestions,
            }
        
        return aggregated
    
    async def _handle_task_request(self, message: AgentMessage) -> AgentResponse:
        """Handle incoming task requests."""
        task = TaskRequest(
            task_type=message.content.get("task_type", "default"),
            priority=message.content.get("priority", 5),
            payload=message.content.get("payload", {}),
            required_agents=message.content.get("required_agents", []),
        )
        
        task_id = await self.submit_task(task)
        
        return AgentResponse(
            success=True,
            agent_name=self.config.name,
            task_id=task_id,
            result={"status": "queued", "task_id": task_id},
        )
    
    async def _handle_result(self, message: AgentMessage) -> AgentResponse:
        """Handle result messages from agents."""
        return AgentResponse(
            success=True,
            agent_name=self.config.name,
            task_id=message.id,
        )
    
    async def _handle_cancel(self, message: AgentMessage) -> AgentResponse:
        """Handle task cancellation requests."""
        task_id = message.content.get("task_id")
        
        if task_id in self.active_tasks:
            self.active_tasks.pop(task_id)
            return AgentResponse(
                success=True,
                agent_name=self.config.name,
                task_id=task_id,
                result={"status": "cancelled"},
            )
        
        return AgentResponse(
            success=False,
            agent_name=self.config.name,
            task_id=task_id or message.id,
            error="Task not found",
        )
    
    async def process_task(self, task: Dict[str, Any]) -> AgentResponse:
        """Process a task (required by base class)."""
        task_type = task.get("task_type", "default")
        payload = task.get("payload", task)
        
        required_capability = task_type
        agent = self.get_available_agent(required_capability)
        
        if not agent:
            return AgentResponse(
                success=False,
                agent_name=self.config.name,
                task_id=task.get("id", "unknown"),
                error=f"No agent available for capability: {required_capability}",
            )
        
        return await agent.execute(payload)
    
    async def analyze(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Analyze context and return insights."""
        return {
            "registered_agents": len(self.agent_registry),
            "active_tasks": len(self.active_tasks),
            "active_workflows": len(self.workflows),
            "available_capabilities": [
                cap 
                for agent in self.agent_registry.values() 
                for cap in agent.config.capabilities
            ],
        }
    
    def get_workflow_status(self, workflow_id: str) -> Optional[Dict[str, Any]]:
        """Get status of a workflow."""
        workflow = self.workflows.get(workflow_id)
        if not workflow:
            return None
        
        return {
            "workflow_id": workflow_id,
            "status": {
                task_id: status.value 
                for task_id, status in workflow.task_status.items()
            },
            "current_iteration": workflow.current_iteration,
            "max_iterations": workflow.max_iterations,
            "started_at": workflow.started_at.isoformat() if workflow.started_at else None,
            "completed_at": workflow.completed_at.isoformat() if workflow.completed_at else None,
            "error": workflow.error,
        }
