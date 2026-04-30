"""API server module for HTTP endpoints."""

import asyncio
from typing import Dict, Any, Optional
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, BackgroundTasks, Header
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
import uvicorn

import structlog

from main import MultiAgentReviewSystem

logger = structlog.get_logger()

system: Optional[MultiAgentReviewSystem] = None

app = FastAPI(
    title="Multi-Agent Code Review API",
    description="API for automated code analysis and review using multi-agent collaboration",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class AnalysisRequest(BaseModel):
    """Request model for code analysis."""
    content: str = Field(..., description="Code content to analyze")
    file_path: str = Field(default="unknown", description="File path for context")
    language: Optional[str] = Field(default=None, description="Programming language")
    include_security: bool = Field(default=True, description="Include security analysis")
    include_optimization: bool = Field(default=True, description="Include optimization suggestions")


class AnalysisResponse(BaseModel):
    """Response model for analysis results."""
    analysis: Dict[str, Any]
    security: Optional[Dict[str, Any]] = None
    optimization: Optional[Dict[str, Any]] = None
    confidence: float
    recommendations: list


class PRProcessRequest(BaseModel):
    """Request model for PR processing."""
    repository: Dict[str, Any] = Field(..., description="Repository information")
    pr_number: int = Field(..., description="Pull request number")
    head_sha: str = Field(..., description="Head commit SHA")


class WebhookRequest(BaseModel):
    """Request model for webhook events."""
    event: str
    action: str
    payload: Dict[str, Any]


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan context manager."""
    global system
    system = MultiAgentReviewSystem()
    await system.initialize()
    logger.info("API server started")
    
    yield
    
    await system.shutdown()
    logger.info("API server stopped")


app.router.lifespan_context = lifespan


@app.get("/")
async def root():
    """Root endpoint."""
    return {
        "name": "Multi-Agent Code Review API",
        "version": "1.0.0",
        "status": "running",
    }


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    if system:
        return {"status": "healthy", "system": system.get_system_status()}
    return {"status": "initializing"}


@app.get("/status")
async def get_status():
    """Get system status."""
    if not system:
        raise HTTPException(status_code=503, detail="System not initialized")
    
    return system.get_system_status()


@app.post("/analyze", response_model=AnalysisResponse)
async def analyze_code(request: AnalysisRequest):
    """Analyze code content."""
    if not system:
        raise HTTPException(status_code=503, detail="System not initialized")
    
    context = {
        "content": request.content,
        "file_path": request.file_path,
        "language": request.language,
    }
    
    results = {}
    recommendations = []
    confidence = 1.0
    
    if hasattr(system.agents.get("analyzer"), "analyze"):
        analyzer = system.agents["analyzer"]
        results["analysis"] = await analyzer.analyze(context)
        recommendations.extend(results["analysis"].get("recommendations", []))
    
    if request.include_security and hasattr(system.agents.get("security"), "analyze"):
        security = system.agents["security"]
        results["security"] = await security.analyze(context)
        recommendations.extend(results["security"].get("recommendations", []))
        confidence *= results["security"].get("confidence", 0.9)
    
    if request.include_optimization and hasattr(system.agents.get("optimizer"), "analyze"):
        optimizer = system.agents["optimizer"]
        results["optimization"] = await optimizer.analyze(context)
        recommendations.extend(results["optimization"].get("recommendations", []))
        confidence *= results["optimization"].get("confidence", 0.85)
    
    return AnalysisResponse(
        analysis=results.get("analysis", {}),
        security=results.get("security"),
        optimization=results.get("optimization"),
        confidence=confidence,
        recommendations=recommendations[:10],
    )


@app.post("/process-pr")
async def process_pull_request(
    request: PRProcessRequest,
    background_tasks: BackgroundTasks,
):
    """Process a pull request."""
    if not system:
        raise HTTPException(status_code=503, detail="System not initialized")
    
    pr_info = {
        "number": request.pr_number,
        "repository": request.repository,
        "head": {"sha": request.head_sha},
    }
    
    background_tasks.add_task(system.process_pr, pr_info)
    
    return {
        "status": "processing",
        "pr_number": request.pr_number,
        "message": "PR analysis started in background",
    }


@app.post("/webhook")
async def handle_webhook(
    request: WebhookRequest,
    background_tasks: BackgroundTasks,
    x_github_event: Optional[str] = Header(None),
    x_hub_signature_256: Optional[str] = Header(None),
    x_github_delivery: Optional[str] = Header(None),
):
    """Handle GitHub webhook events."""
    if not system or not system.webhook_handler:
        raise HTTPException(status_code=503, detail="GitHub integration not configured")
    
    import json
    import httpx
    
    payload = json.dumps(request.payload).encode()
    headers = {
        "X-GitHub-Event": x_github_event or request.event,
        "X-Hub-Signature-256": x_hub_signature_256 or "",
        "X-GitHub-Delivery": x_github_delivery or "",
    }
    
    result = await system.webhook_handler.handle_webhook(payload, headers)
    
    if result is None:
        raise HTTPException(status_code=401, detail="Invalid webhook signature")
    
    return {
        "status": "received",
        "event": result.event.value,
        "action": result.action,
        "delivery_id": x_github_delivery,
    }


@app.get("/agents")
async def list_agents():
    """List all registered agents."""
    if not system:
        raise HTTPException(status_code=503, detail="System not initialized")
    
    agents_info = {}
    for name, agent in system.agents.items():
        agents_info[name] = {
            "name": agent.config.name if hasattr(agent, "config") else name,
            "status": agent.status.value if hasattr(agent, "status") else "unknown",
            "capabilities": agent.config.capabilities if hasattr(agent, "config") else [],
        }
    
    return {"agents": agents_info}


@app.post("/feedback")
async def submit_feedback(
    task_id: str,
    feedback_type: str,
    content: str,
    author: str,
    file_path: Optional[str] = None,
    line_number: Optional[int] = None,
):
    """Submit feedback for a task."""
    if not system:
        raise HTTPException(status_code=503, detail="System not initialized")
    
    feedback_agent = system.agents.get("feedback")
    if not feedback_agent:
        raise HTTPException(status_code=503, detail="Feedback agent not available")
    
    from agents.specialists.feedback import FeedbackItem, FeedbackType as FBType
    
    feedback = FeedbackItem(
        feedback_id=f"fb_{task_id}_{author}",
        feedback_type=FBType(feedback_type),
        author=author,
        content=content,
        file_path=file_path,
        line_number=line_number,
        timestamp=asyncio.get_event_loop().time(),
    )
    
    feedback_agent.add_feedback(task_id, feedback)
    
    return {"status": "received", "feedback_id": feedback.feedback_id}


def run_server(host: str = "0.0.0.0", port: int = 8000):
    """Run the API server."""
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    run_server()
