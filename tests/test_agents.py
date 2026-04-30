"""Tests for the multi-agent code review system."""

import asyncio
import pytest

from core import MessageBus, EventSystem, AgentStatus
from core.models import AgentConfig, AgentMessage, MessageType
from agents.coordinator import Coordinator, TaskRequest
from agents.specialists import (
    AnalyzerAgent,
    SecurityAgent,
    OptimizerAgent,
)


@pytest.fixture
async def message_bus():
    """Create a message bus for testing."""
    bus = MessageBus()
    await bus.start()
    yield bus
    await bus.stop()


@pytest.fixture
async def event_system():
    """Create an event system for testing."""
    return EventSystem()


@pytest.fixture
def analyzer_config():
    """Create analyzer agent config."""
    return AgentConfig(
        name="Analyzer",
        capabilities=["ast_parsing", "pattern_detection", "code_metrics"],
        priority=2,
        timeout=60,
    )


@pytest.fixture
def security_config():
    """Create security agent config."""
    return AgentConfig(
        name="SecurityScanner",
        capabilities=["vulnerability_scan", "static_analysis"],
        priority=2,
        timeout=60,
    )


@pytest.fixture
def coordinator_config():
    """Create coordinator config."""
    return AgentConfig(
        name="Coordinator",
        priority=1,
        timeout=120,
    )


@pytest.mark.asyncio
async def test_analyzer_agent(analyzer_config, message_bus):
    """Test analyzer agent can process code."""
    agent = AnalyzerAgent(analyzer_config, message_bus)
    
    code = """
def calculate_sum(numbers):
    total = 0
    for num in numbers:
        total = total + num
    return total
"""
    
    context = {
        "content": code,
        "file_path": "test.py",
        "language": "python",
    }
    
    result = await agent.analyze(context)
    
    assert result is not None
    assert "analysis" in result
    assert result["analysis"]["language"] == "python"
    assert result["analysis"]["lines_of_code"] > 0


@pytest.mark.asyncio
async def test_security_agent(security_config, message_bus):
    """Test security agent can detect vulnerabilities."""
    agent = SecurityAgent(security_config, message_bus)
    
    code = """
password = "hardcoded_password_123"
query = "SELECT * FROM users WHERE id = " + user_id
"""
    
    context = {
        "content": code,
        "file_path": "test.py",
        "language": "python",
    }
    
    result = await agent.analyze(context)
    
    assert result is not None
    assert "vulnerabilities" in result
    assert len(result["vulnerabilities"]) > 0


@pytest.mark.asyncio
async def test_optimizer_agent(message_bus):
    """Test optimizer agent can suggest improvements."""
    config = AgentConfig(
        name="Optimizer",
        capabilities=["performance_analysis", "refactoring_suggestions"],
        priority=3,
    )
    agent = OptimizerAgent(config, message_bus)
    
    code = """
for i in range(len(items)):
    print(items[i])
"""
    
    context = {
        "content": code,
        "file_path": "test.py",
        "language": "python",
    }
    
    result = await agent.analyze(context)
    
    assert result is not None
    assert "suggestions" in result


@pytest.mark.asyncio
async def test_coordinator_registration(coordinator_config, message_bus, event_system):
    """Test coordinator can register agents."""
    coordinator = Coordinator(coordinator_config, message_bus, event_system)
    
    analyzer_config = AgentConfig(
        name="Analyzer",
        capabilities=["ast_parsing"],
        priority=2,
    )
    analyzer = AnalyzerAgent(analyzer_config, message_bus)
    
    coordinator.register_agent(analyzer)
    
    assert "Analyzer" in coordinator.agent_registry
    assert "ast_parsing" in coordinator.agent_registry["Analyzer"].config.capabilities


@pytest.mark.asyncio
async def test_message_bus_publish_subscribe(message_bus):
    """Test message bus publish/subscribe."""
    received = []
    
    async def handler(message):
        received.append(message)
    
    message_bus.subscribe("test_agent", handler)
    
    message = AgentMessage(
        sender="sender",
        recipients=["test_agent"],
        message_type=MessageType.TASK,
        content={"test": "data"},
    )
    
    await message_bus.publish(message)
    
    await asyncio.sleep(0.1)
    
    assert len(received) > 0


@pytest.mark.asyncio
async def test_task_submission(coordinator_config, message_bus, event_system):
    """Test coordinator can submit tasks."""
    coordinator = Coordinator(coordinator_config, message_bus, event_system)
    
    task = TaskRequest(
        task_type="analyze",
        priority=5,
        payload={"content": "test", "file_path": "test.py"},
    )
    
    task_id = await coordinator.submit_task(task)
    
    assert task_id is not None
    assert task_id in coordinator.active_tasks


@pytest.mark.asyncio
async def test_event_system():
    """Test event system can emit and handle events."""
    from core.event_system import EventType
    
    event_system = EventSystem()
    received = []
    
    async def handler(event):
        received.append(event)
    
    event_system.subscribe(EventType.TASK_SUBMITTED, handler)
    
    event_system.emit(
        EventType.TASK_SUBMITTED,
        source="test",
        data={"task_id": "123"},
    )
    
    await asyncio.sleep(0.1)
    
    assert len(received) > 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
