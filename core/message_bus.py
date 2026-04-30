"""Message bus for inter-agent communication."""

import asyncio
from typing import Dict, List, Optional, Callable, Any
from collections import defaultdict
from datetime import datetime
from uuid import uuid4

import structlog

from .models import AgentMessage, MessageType, MessagePriority

logger = structlog.get_logger()


class MessageBus:
    """Message bus for asynchronous agent communication."""
    
    def __init__(self, max_queue_size: int = 1000):
        self.max_queue_size = max_queue_size
        self._subscribers: Dict[str, List[Callable]] = defaultdict(list)
        self._queues: Dict[str, asyncio.Queue] = defaultdict(
            lambda: asyncio.Queue(maxsize=max_queue_size)
        )
        self._message_history: List[AgentMessage] = []
        self._max_history = 10000
        self._running = False
        self._dispatcher_task: Optional[asyncio.Task] = None
        self._lock = asyncio.Lock()
        
    async def start(self):
        """Start the message bus."""
        if self._running:
            return
        
        self._running = True
        self._dispatcher_task = asyncio.create_task(self._dispatch_loop())
        logger.info("Message bus started")
    
    async def stop(self):
        """Stop the message bus."""
        self._running = False
        
        if self._dispatcher_task:
            self._dispatcher_task.cancel()
            try:
                await self._dispatcher_task
            except asyncio.CancelledError:
                pass
        
        logger.info("Message bus stopped")
    
    def subscribe(self, agent_id: str, callback: Callable):
        """Subscribe an agent to messages."""
        self._subscribers[agent_id].append(callback)
        logger.debug("Agent subscribed", agent_id=agent_id)
    
    def unsubscribe(self, agent_id: str, callback: Callable):
        """Unsubscribe an agent from messages."""
        if agent_id in self._subscribers:
            self._subscribers[agent_id].remove(callback)
            logger.debug("Agent unsubscribed", agent_id=agent_id)
    
    async def publish(self, message: AgentMessage) -> str:
        """Publish a message to the bus."""
        async with self._lock:
            self._message_history.append(message)
            if len(self._message_history) > self._max_history:
                self._message_history = self._message_history[-self._max_history:]
        
        for recipient in message.recipients:
            if recipient in self._queues:
                try:
                    self._queues[recipient].put_nowait(message)
                except asyncio.QueueFull:
                    logger.warning("Queue full, dropping message", recipient=recipient)
        
        logger.debug(
            "Message published",
            message_id=message.id,
            sender=message.sender,
            recipients=message.recipients,
            message_type=message.message_type,
        )
        
        return message.id
    
    async def send(
        self,
        sender: str,
        recipient: str,
        message_type: MessageType,
        content: Dict[str, Any],
        priority: MessagePriority = MessagePriority.NORMAL,
    ) -> str:
        """Send a direct message to a recipient."""
        message = AgentMessage(
            sender=sender,
            recipients=[recipient],
            message_type=message_type,
            priority=priority,
            content=content,
        )
        
        return await self.publish(message)
    
    async def receive(self, agent_id: str, timeout: Optional[float] = None) -> Optional[AgentMessage]:
        """Receive a message for an agent."""
        if agent_id not in self._queues:
            self._queues[agent_id] = asyncio.Queue(maxsize=self.max_queue_size)
        
        try:
            if timeout:
                message = await asyncio.wait_for(
                    self._queues[agent_id].get(),
                    timeout=timeout
                )
            else:
                message = await self._queues[agent_id].get()
            
            return message
            
        except asyncio.TimeoutError:
            return None
    
    async def broadcast(
        self,
        sender: str,
        message_type: MessageType,
        content: Dict[str, Any],
        exclude: Optional[List[str]] = None,
    ) -> List[str]:
        """Broadcast a message to all subscribers."""
        message = AgentMessage(
            sender=sender,
            recipients=list(self._subscribers.keys()),
            message_type=message_type,
            content=content,
        )
        
        if exclude:
            message.recipients = [r for r in message.recipients if r not in exclude]
        
        return [await self.publish(message)]
    
    async def request(
        self,
        sender: str,
        recipient: str,
        query: Dict[str, Any],
        timeout: float = 30.0,
    ) -> Optional[Dict[str, Any]]:
        """Send a request and wait for response."""
        correlation_id = f"req_{uuid4().hex[:12]}"
        response_received = asyncio.Event()
        response_data: Dict[str, Any] = {}
        
        async def response_handler(message: AgentMessage):
            if message.correlation_id == correlation_id:
                response_data["message"] = message
                response_received.set()
        
        self.subscribe(f"{sender}_response_{correlation_id}", response_handler)
        
        try:
            await self.send(
                sender=sender,
                recipient=recipient,
                message_type=MessageType.QUERY,
                content=query,
                priority=MessagePriority.HIGH,
            )
            
            await asyncio.wait_for(response_received.wait(), timeout=timeout)
            return response_data.get("message")
            
        except asyncio.TimeoutError:
            logger.warning("Request timed out", recipient=recipient, correlation_id=correlation_id)
            return None
        finally:
            self.unsubscribe(f"{sender}_response_{correlation_id}", response_handler)
    
    async def _dispatch_loop(self):
        """Main dispatch loop for processing messages."""
        while self._running:
            try:
                await asyncio.sleep(0.01)
                
                for agent_id, callbacks in list(self._subscribers.items()):
                    while not self._queues[agent_id].empty():
                        try:
                            message = self._queues[agent_id].get_nowait()
                            
                            for callback in callbacks:
                                try:
                                    if asyncio.iscoroutinefunction(callback):
                                        await callback(message)
                                    else:
                                        callback(message)
                                except Exception as e:
                                    logger.error(
                                        "Callback error",
                                        agent_id=agent_id,
                                        error=str(e)
                                    )
                                    
                        except asyncio.QueueEmpty:
                            break
                            
            except Exception as e:
                logger.error("Dispatch loop error", error=str(e))
    
    def get_message_history(
        self,
        sender: Optional[str] = None,
        recipient: Optional[str] = None,
        message_type: Optional[MessageType] = None,
        limit: int = 100,
    ) -> List[AgentMessage]:
        """Get message history with optional filters."""
        messages = self._message_history
        
        if sender:
            messages = [m for m in messages if m.sender == sender]
        
        if recipient:
            messages = [m for m in messages if recipient in m.recipients]
        
        if message_type:
            messages = [m for m in messages if m.message_type == message_type]
        
        return messages[-limit:]
    
    def get_stats(self) -> Dict[str, Any]:
        """Get message bus statistics."""
        return {
            "total_messages": len(self._message_history),
            "active_subscribers": len(self._subscribers),
            "queue_sizes": {
                agent_id: queue.qsize()
                for agent_id, queue in self._queues.items()
            },
            "running": self._running,
        }
