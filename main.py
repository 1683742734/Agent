"""Main application entry point for the Multi-Agent Code Review System."""

import asyncio
import logging
from typing import Dict, List, Any, Optional
from datetime import datetime
import yaml
from pathlib import Path

import structlog

from core import MessageBus, EventSystem
from core.models import AgentConfig
from agents.coordinator import Coordinator
from agents.specialists import (
    AnalyzerAgent,
    SecurityAgent,
    OptimizerAgent,
    PRGeneratorAgent,
    FeedbackAgent,
)
from github import GitHubWebhookHandler, GitHubClient, GitHubActions

logger = structlog.get_logger()


class MultiAgentReviewSystem:
    """Main system orchestrating all agents for automated code review."""
    
    def __init__(self, config_path: str = "config.yaml"):
        self.config = self._load_config(config_path)
        self.message_bus = MessageBus()
        self.event_system = EventSystem()
        self.coordinator: Optional[Coordinator] = None
        self.github_client: Optional[GitHubClient] = None
        self.github_actions: Optional[GitHubActions] = None
        self.webhook_handler: Optional[GitHubWebhookHandler] = None
        self.agents: Dict[str, Any] = {}
        self._initialized = False
    
    def _load_config(self, config_path: str) -> Dict[str, Any]:
        """Load configuration from YAML file."""
        try:
            with open(config_path, 'r') as f:
                config = yaml.safe_load(f)
            return config
        except FileNotFoundError:
            logger.warning("Config file not found, using defaults")
            return {}
        except Exception as e:
            logger.error("Failed to load config", error=str(e))
            return {}
    
    async def initialize(self):
        """Initialize the system and all agents."""
        if self._initialized:
            return
        
        logger.info("Initializing Multi-Agent Code Review System")
        
        await self.message_bus.start()
        
        self._setup_agents()
        self._setup_github_integration()
        
        self._initialized = True
        logger.info("System initialized successfully")
    
    def _setup_agents(self):
        """Initialize all agents."""
        agent_configs = self.config.get("agents", {})
        
        coordinator_config = AgentConfig.from_dict(
            agent_configs.get("coordinator", {})
        )
        self.coordinator = Coordinator(
            config=coordinator_config,
            message_bus=self.message_bus,
            event_system=self.event_system,
        )
        self.agents["coordinator"] = self.coordinator
        
        analyzer_config = AgentConfig.from_dict(
            agent_configs.get("analyzer", {})
        )
        analyzer = AnalyzerAgent(analyzer_config, self.message_bus)
        self.agents["analyzer"] = analyzer
        self.coordinator.register_agent(analyzer)
        
        security_config = AgentConfig.from_dict(
            agent_configs.get("security", {})
        )
        security = SecurityAgent(security_config, self.message_bus)
        self.agents["security"] = security
        self.coordinator.register_agent(security)
        
        optimizer_config = AgentConfig.from_dict(
            agent_configs.get("optimizer", {})
        )
        optimizer = OptimizerAgent(optimizer_config, self.message_bus)
        self.agents["optimizer"] = optimizer
        self.coordinator.register_agent(optimizer)
        
        pr_generator_config = AgentConfig.from_dict(
            agent_configs.get("pr_generator", {})
        )
        pr_generator = PRGeneratorAgent(pr_generator_config, self.message_bus)
        self.agents["pr_generator"] = pr_generator
        self.coordinator.register_agent(pr_generator)
        
        feedback_config = AgentConfig.from_dict(
            agent_configs.get("feedback", {})
        )
        feedback = FeedbackAgent(feedback_config, self.message_bus)
        self.agents["feedback"] = feedback
        self.coordinator.register_agent(feedback)
        
        logger.info(
            "Agents initialized",
            count=len(self.agents),
            agent_names=list(self.agents.keys()),
        )
    
    def _setup_github_integration(self):
        """Initialize GitHub integration components."""
        github_config = self.config.get("github", {})
        llm_config = self.config.get("llm", {})
        
        token = llm_config.get("api_key") or github_config.get("token")
        
        if token:
            self.github_client = GitHubClient(token=token)
            self.github_actions = GitHubActions(self.github_client)
            
            webhook_secret = github_config.get("webhook_secret")
            self.webhook_handler = GitHubWebhookHandler(webhook_secret=webhook_secret)
            
            self.webhook_handler.register_callback(
                "pull_request",
                self._handle_pull_request
            )
            self.webhook_handler.register_callback(
                "push",
                self._handle_push
            )
            
            logger.info("GitHub integration initialized")
    
    async def _handle_pull_request(self, payload: Any):
        """Handle pull request events."""
        pr_info = self.webhook_handler.extract_pr_info(payload)
        
        if payload.action in ("opened", "synchronize", "reopened"):
            await self.process_pr(pr_info)
    
    async def _handle_push(self, payload: Any):
        """Handle push events."""
        push_info = self.webhook_handler.extract_push_info(payload)
        logger.info("Push received", commits=len(push_info.get("commits", [])))
    
    async def process_pr(self, pr_info: Dict[str, Any]) -> Dict[str, Any]:
        """Process a pull request through the agent pipeline."""
        logger.info("Processing PR", pr_number=pr_info.get("number"))
        
        owner = pr_info.get("repository", {}).get("owner")
        repo = pr_info.get("repository", {}).get("name")
        pr_number = pr_info.get("number")
        head_sha = pr_info.get("head", {}).get("sha")
        
        if not self.github_client:
            return {"error": "GitHub client not configured"}
        
        files = await self.github_client.get_pull_request_files(
            owner, repo, pr_number
        )
        
        analysis_results = await self._run_analysis(files)
        
        if self.github_actions and head_sha:
            await self.github_actions.run_analysis_workflow(
                owner, repo, pr_number, head_sha, analysis_results
            )
        
        return analysis_results
    
    async def _run_analysis(self, files: List[Dict]) -> Dict[str, Any]:
        """Run analysis on changed files."""
        results = {
            "analysis": {},
            "security": {},
            "optimization": {},
        }
        
        for file_info in files:
            content = file_info.get("content", "")
            file_path = file_info.get("filename", "unknown")
            
            context = {
                "content": content,
                "file_path": file_path,
            }
            
            analyzer = self.agents.get("analyzer")
            if analyzer:
                results["analysis"] = await analyzer.analyze(context)
            
            security = self.agents.get("security")
            if security:
                results["security"] = await security.analyze(context)
            
            optimizer = self.agents.get("optimizer")
            if optimizer:
                results["optimization"] = await optimizer.analyze(context)
        
        return results
    
    async def generate_pr(
        self,
        analysis_results: Dict[str, Any],
        repository: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Generate a pull request with optimized code."""
        pr_generator = self.agents.get("pr_generator")
        if not pr_generator:
            return {"error": "PR generator not available"}
        
        context = {
            "analysis_results": analysis_results.get("analysis", {}),
            "security_results": analysis_results.get("security", {}),
            "optimization_results": analysis_results.get("optimization", {}),
        }
        
        result = await pr_generator.analyze(context)
        
        return result
    
    async def shutdown(self):
        """Shutdown the system gracefully."""
        logger.info("Shutting down system")
        
        if self.github_client:
            await self.github_client.close()
        
        await self.message_bus.stop()
        
        self._initialized = False
        logger.info("System shutdown complete")
    
    def get_system_status(self) -> Dict[str, Any]:
        """Get current system status."""
        return {
            "initialized": self._initialized,
            "agents": {
                name: agent.get_metrics() if hasattr(agent, 'get_metrics') else {}
                for name, agent in self.agents.items()
            },
            "message_bus": self.message_bus.get_stats(),
            "event_system": self.event_system.get_stats(),
        }


async def main():
    """Main entry point."""
    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.stdlib.PositionalArgumentsFormatter(),
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.UnicodeDecoder(),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )
    
    system = MultiAgentReviewSystem()
    
    try:
        await system.initialize()
        logger.info("System running")
        
        await asyncio.Event().wait()
        
    except KeyboardInterrupt:
        logger.info("Received interrupt signal")
    finally:
        await system.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
