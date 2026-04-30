"""PR Generator agent for creating pull requests with optimized code and documentation."""

import re
from typing import Dict, List, Any, Optional
from dataclasses import dataclass
from datetime import datetime
from difflib import unified_diff

import structlog

from core.agent import Agent
from core.models import AgentConfig, AgentResponse, AgentStatus

logger = structlog.get_logger()


@dataclass
class Change:
    """Represents a code change."""
    file_path: str
    change_type: str
    original_lines: List[str]
    new_lines: List[str]
    description: str
    line_start: int
    line_end: int


@dataclass
class PRContent:
    """Content for a pull request."""
    title: str
    body: str
    changes: List[Change]
    summary: Dict[str, Any]
    labels: List[str]
    reviewers: List[str]


class PRGeneratorAgent(Agent):
    """Agent specialized in generating pull requests with optimizations."""
    
    def __init__(self, config: AgentConfig, message_bus: Any = None):
        super().__init__(config, message_bus)
        self.pr_templates = self._load_pr_templates()
    
    def _load_pr_templates(self) -> Dict[str, str]:
        """Load PR templates."""
        return {
            "standard": """## Summary
{summary}

## Changes Made
{changes}

## Testing
- [ ] Tests added/updated
- [ ] All tests passing
- [ ] Manual testing completed

## Checklist
- [ ] Code follows project style guidelines
- [ ] Documentation updated
- [ ] No breaking changes (or documented)
- [ ] Security considerations addressed

## Additional Notes
{notes}""",
            "security": """## Security Review

### Vulnerability Assessment
{security_summary}

### Changes Made
{changes}

### Compliance
- [ ] Security best practices followed
- [ ] No sensitive data exposed
- [ ] Input validation added
- [ ] Authentication/authorization reviewed

### Testing
- [ ] Security tests added
- [ ] Penetration testing completed
- [ ] No new attack vectors introduced
""",
            "performance": """## Performance Improvements

### Optimization Summary
{perf_summary}

### Metrics
| Metric | Before | After | Improvement |
|---------|--------|-------|-------------|
{metrics_table}

### Changes Made
{changes}

### Benchmark Results
{benchmark_results}
""",
        }
    
    async def analyze(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Analyze context and generate PR content."""
        analysis_results = context.get("analysis_results", {})
        security_results = context.get("security_results", {})
        optimization_results = context.get("optimization_results", {})
        
        changes = self._generate_changes(
            analysis_results,
            security_results,
            optimization_results
        )
        
        pr_content = self._create_pr_content(
            changes,
            analysis_results,
            security_results,
            optimization_results
        )
        
        return {
            "pr_content": {
                "title": pr_content.title,
                "body": pr_content.body,
                "labels": pr_content.labels,
                "reviewers": pr_content.reviewers,
            },
            "changes": [
                {
                    "file_path": c.file_path,
                    "change_type": c.change_type,
                    "description": c.description,
                    "diff": self._generate_diff(c),
                }
                for c in changes
            ],
            "summary": pr_content.summary,
            "confidence": self._calculate_confidence(analysis_results, security_results, optimization_results),
        }
    
    def _generate_changes(
        self,
        analysis: Dict,
        security: Dict,
        optimization: Dict
    ) -> List[Change]:
        """Generate code changes based on analysis results."""
        changes = []
        
        # Generate changes based on issues
        issues = analysis.get("analysis", {}).get("issues", [])
        for issue in issues:
            if issue.get("severity") in ("warning", "error"):
                changes.append(Change(
                    file_path=issue.get("file_path", "unknown"),
                    change_type="fix",
                    original_lines=[],
                    new_lines=[],
                    description=f"Fix: {issue.get('message')}",
                    line_start=issue.get("line", 0),
                    line_end=issue.get("line", 0),
                ))
        
        # Generate changes based on security vulnerabilities
        vulns = security.get("vulnerabilities", [])
        for vuln in vulns:
            if vuln.get("severity") in ("critical", "high"):
                changes.append(Change(
                    file_path=vuln.get("file_path", "unknown"),
                    change_type="security_fix",
                    original_lines=[],
                    new_lines=[],
                    description=f"Security Fix: {vuln.get('title')}",
                    line_start=vuln.get("line", 0),
                    line_end=vuln.get("line", 0),
                ))
        
        # Generate changes based on optimization suggestions
        suggestions = optimization.get("suggestions", [])
        for suggestion in suggestions:
            if suggestion.get("impact") in ("high", "medium"):
                changes.append(Change(
                    file_path=suggestion.get("file_path", "unknown"),
                    change_type="optimization",
                    original_lines=[suggestion.get("original_code", "")],
                    new_lines=[suggestion.get("suggested_code", "")],
                    description=f"Optimization: {suggestion.get('title')}",
                    line_start=suggestion.get("line", 0),
                    line_end=suggestion.get("line", 0),
                ))
        
        return changes
    
    def _create_pr_content(
        self,
        changes: List[Change],
        analysis: Dict,
        security: Dict,
        optimization: Dict
    ) -> PRContent:
        """Create comprehensive PR content."""
        summary = self._generate_summary(analysis, security, optimization)
        
        # Determine PR type and template
        has_security = security.get("risk_score", 0) > 30
        has_performance = optimization.get("performance_score", 100) < 80
        
        if has_security:
            template = self.pr_templates["security"]
        elif has_performance:
            template = self.pr_templates["performance"]
        else:
            template = self.pr_templates["standard"]
        
        # Generate title
        title = self._generate_title(summary, has_security, has_performance)
        
        # Generate body
        body = self._format_pr_body(template, summary, changes, security, optimization)
        
        # Determine labels
        labels = self._determine_labels(analysis, security, optimization)
        
        # Suggest reviewers
        reviewers = self._suggest_reviewers(analysis, security, optimization)
        
        return PRContent(
            title=title,
            body=body,
            changes=changes,
            summary=summary,
            labels=labels,
            reviewers=reviewers,
        )
    
    def _generate_summary(
        self,
        analysis: Dict,
        security: Dict,
        optimization: Dict
    ) -> Dict[str, Any]:
        """Generate summary of all changes."""
        analysis_summary = analysis.get("analysis", {})
        security_summary = security.get("summary", {})
        optimization_summary = optimization.get("metrics", {})
        
        return {
            "analysis": {
                "files_analyzed": len(set(
                    i.get("file_path", "") for i in analysis_summary.get("issues", [])
                )),
                "issues_found": len(analysis_summary.get("issues", [])),
                "patterns_detected": analysis_summary.get("patterns", []),
            },
            "security": {
                "vulnerabilities_found": sum(security_summary.values()),
                "risk_score": security.get("risk_score", 0),
                "critical_issues": security_summary.get("critical", 0),
            },
            "optimization": {
                "suggestions_count": len(optimization.get("suggestions", [])),
                "performance_score": optimization.get("performance_score", 100),
                "bottlenecks_fixed": len(optimization.get("bottlenecks", [])),
            },
        }
    
    def _generate_title(
        self,
        summary: Dict[str, Any],
        has_security: bool,
        has_performance: bool
    ) -> str:
        """Generate appropriate PR title."""
        parts = []
        
        if has_security:
            parts.append("Security")
        if has_performance:
            parts.append("Performance")
        
        if not parts:
            parts.append("Code Quality")
        
        parts.append("Improvements")
        
        total_changes = (
            summary["analysis"]["issues_found"] +
            summary["security"]["vulnerabilities_found"] +
            summary["optimization"]["suggestions_count"]
        )
        
        return f"{' & '.join(parts)} - {total_changes} improvements"
    
    def _format_pr_body(
        self,
        template: str,
        summary: Dict,
        changes: List[Change],
        security: Dict,
        optimization: Dict
    ) -> str:
        """Format PR body from template."""
        changes_text = self._format_changes_list(changes)
        
        body = template
        
        if "{summary}" in body:
            body = body.replace(
                "{summary}",
                self._format_summary_text(summary)
            )
        
        if "{changes}" in body:
            body = body.replace("{changes}", changes_text)
        
        if "{notes}" in body:
            body = body.replace("{notes}", "See detailed analysis below.")
        
        if "{security_summary}" in body:
            body = body.replace(
                "{security_summary}",
                f"Risk Score: {security.get('risk_score', 0)}/100\n"
                f"Vulnerabilities: {sum(security.get('summary', {}).values())}"
            )
        
        if "{perf_summary}" in body:
            body = body.replace(
                "{perf_summary}",
                f"Performance Score: {optimization.get('performance_score', 100)}/100\n"
                f"Optimizations: {len(optimization.get('suggestions', []))}"
            )
        
        if "{metrics_table}" in body:
            body = body.replace(
                "{metrics_table}",
                "| Metric | Value |\n|----------|--------|\n"
                f"| Performance Score | {optimization.get('performance_score', 'N/A')} |\n"
                f"| Risk Score | {security.get('risk_score', 'N/A')} |\n"
                f"| Issues Fixed | {summary['analysis']['issues_found']} |"
            )
        
        if "{benchmark_results}" in body:
            body = body.replace(
                "{benchmark_results}",
                "Benchmark results to be added after testing."
            )
        
        return body
    
    def _format_summary_text(self, summary: Dict) -> str:
        """Format summary as readable text."""
        lines = [
            "This PR addresses the following improvements:",
            "",
        ]
        
        if summary["analysis"]["issues_found"] > 0:
            lines.append(f"- **Code Analysis**: Fixed {summary['analysis']['issues_found']} issues")
        
        if summary["security"]["vulnerabilities_found"] > 0:
            lines.append(
                f"- **Security**: Addressed {summary['security']['vulnerabilities_found']} "
                f"vulnerabilities (Risk Score: {summary['security']['risk_score']})"
            )
        
        if summary["optimization"]["suggestions_count"] > 0:
            lines.append(
                f"- **Performance**: Applied {summary['optimization']['suggestions_count']} "
                f"optimizations (New Score: {summary['optimization']['performance_score']})"
            )
        
        return "\n".join(lines)
    
    def _format_changes_list(self, changes: List[Change]) -> str:
        """Format changes as a markdown list."""
        if not changes:
            return "No code changes generated."
        
        lines = []
        grouped = {}
        
        for change in changes:
            file_path = change.file_path
            if file_path not in grouped:
                grouped[file_path] = []
            grouped[file_path].append(change)
        
        for file_path, file_changes in grouped.items():
            lines.append(f"\n### {file_path}")
            for change in file_changes:
                emoji = {
                    "fix": "bug",
                    "security_fix": "lock",
                    "optimization": "zap",
                }.get(change.change_type, "wrench")
                
                lines.append(f"- [{emoji}] {change.description}")
        
        return "\n".join(lines)
    
    def _determine_labels(
        self,
        analysis: Dict,
        security: Dict,
        optimization: Dict
    ) -> List[str]:
        """Determine appropriate PR labels."""
        labels = ["automated-pr"]
        
        # Security label
        if security.get("risk_score", 0) > 30:
            labels.append("security")
        
        # Performance label
        if optimization.get("performance_score", 100) < 80:
            labels.append("performance")
        
        # Size label
        total_changes = len(analysis.get("issues", [])) + len(security.get("vulnerabilities", []))
        if total_changes > 10:
            labels.append("major-changes")
        elif total_changes > 3:
            labels.append("minor-changes")
        else:
            labels.append("patch")
        
        return labels
    
    def _suggest_reviewers(
        self,
        analysis: Dict,
        security: Dict,
        optimization: Dict
    ) -> List[str]:
        """Suggest reviewers based on change types."""
        reviewers = []
        
        if security.get("risk_score", 0) > 30:
            reviewers.append("security-team")
        
        if optimization.get("performance_score", 100) < 70:
            reviewers.append("performance-team")
        
        return reviewers if reviewers else ["default-reviewers"]
    
    def _generate_diff(self, change: Change) -> str:
        """Generate unified diff for a change."""
        if not change.original_lines and not change.new_lines:
            return f"// Line {change.line_start}: {change.description}"
        
        return "\n".join(
            unified_diff(
                change.original_lines,
                change.new_lines,
                fromfile=change.file_path,
                tofile=change.file_path,
                lineterm="",
            )
        )
    
    def _calculate_confidence(
        self,
        analysis: Dict,
        security: Dict,
        optimization: Dict
    ) -> float:
        """Calculate confidence score for generated PR."""
        confidence = 0.8
        
        # More issues = higher confidence
        total_issues = (
            len(analysis.get("issues", [])) +
            len(security.get("vulnerabilities", [])) +
            len(optimization.get("suggestions", []))
        )
        
        if total_issues > 5:
            confidence += 0.1
        
        # Check for security issues
        if security.get("risk_score", 0) > 50:
            confidence += 0.05
        
        return min(1.0, confidence)
    
    async def process_task(self, task: Dict[str, Any]) -> AgentResponse:
        """Process a PR generation task."""
        self.logger.info("Processing PR generation task", task_id=task.get("id"))
        
        try:
            result = await self.analyze(task)
            
            return AgentResponse(
                success=True,
                agent_name=self.config.name,
                task_id=task.get("id", "unknown"),
                result=result,
                confidence=result.get("confidence", 0.8),
                suggestions=[
                    "Review the generated PR content",
                    "Add specific test cases if needed",
                    "Verify changes don't break existing functionality",
                ],
            )
            
        except Exception as e:
            self.logger.error("PR generation failed", error=str(e))
            return AgentResponse(
                success=False,
                agent_name=self.config.name,
                task_id=task.get("id", "unknown"),
                error=str(e),
            )
