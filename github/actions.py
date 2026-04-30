"""GitHub Actions integration for CI/CD workflows."""

import asyncio
from typing import Dict, List, Any, Optional
from dataclasses import dataclass

import structlog

from .client import GitHubClient
from .webhook import WebhookPayload

logger = structlog.get_logger()


@dataclass
class CheckRunResult:
    """Result of a check run."""
    conclusion: str
    title: str
    summary: str
    annotations: List[Dict[str, Any]]


class GitHubActions:
    """Integration with GitHub Actions for automated workflows."""
    
    def __init__(self, github_client: GitHubClient):
        self.client = github_client
        self.active_checks: Dict[str, CheckRunResult] = {}
    
    async def create_check_run(
        self,
        owner: str,
        repo: str,
        name: str,
        head_sha: str,
        details_url: Optional[str] = None,
    ) -> Optional[int]:
        """Create a check run for GitHub Actions."""
        try:
            response = await self.client._client.post(
                f"/repos/{owner}/{repo}/check-runs",
                json={
                    "name": name,
                    "head_sha": head_sha,
                    "status": "in_progress",
                    "details_url": details_url or "https://example.com",
                },
            )
            
            if response.status_code == 201:
                data = response.json()
                return data.get("id")
            
            return None
            
        except Exception as e:
            logger.error("Failed to create check run", error=str(e))
            return None
    
    async def complete_check_run(
        self,
        owner: str,
        repo: str,
        check_run_id: int,
        conclusion: str,
        title: str,
        summary: str,
        annotations: Optional[List[Dict[str, Any]]] = None,
    ):
        """Complete a check run with results."""
        try:
            data = {
                "name": title,
                "status": "completed",
                "conclusion": conclusion,
                "output": {
                    "title": title,
                    "summary": summary,
                },
            }
            
            if annotations:
                data["output"]["annotations"] = annotations[:50]
            
            response = await self.client._client.patch(
                f"/repos/{owner}/{repo}/check-runs/{check_run_id}",
                json=data,
            )
            
            return response.status_code == 200
            
        except Exception as e:
            logger.error("Failed to complete check run", error=str(e))
            return False
    
    async def run_analysis_workflow(
        self,
        owner: str,
        repo: str,
        pr_number: int,
        head_sha: str,
        analysis_results: Dict[str, Any],
    ) -> CheckRunResult:
        """Run analysis workflow and create a check run."""
        conclusions = []
        annotations = []
        
        # Process security results
        security = analysis_results.get("security", {})
        risk_score = security.get("risk_score", 0)
        
        if risk_score > 70:
            conclusions.append("failure")
            for vuln in security.get("vulnerabilities", [])[:10]:
                annotations.append({
                    "path": vuln.get("file_path", "unknown"),
                    "start_line": vuln.get("line", 1),
                    "end_line": vuln.get("line", 1),
                    "annotation_level": "failure",
                    "message": f"[Security] {vuln.get('title')}: {vuln.get('description')}",
                    "title": vuln.get("title", "Security Issue"),
                })
        elif risk_score > 30:
            conclusions.append("neutral")
        else:
            conclusions.append("success")
        
        # Process optimization results
        optimization = analysis_results.get("optimization", {})
        perf_score = optimization.get("performance_score", 100)
        
        if perf_score < 70:
            conclusions.append("failure")
            for bottleneck in optimization.get("bottlenecks", [])[:5]:
                annotations.append({
                    "path": bottleneck.get("file_path", "unknown"),
                    "start_line": bottleneck.get("line", 1),
                    "end_line": bottleneck.get("line", 1),
                    "annotation_level": "warning",
                    "message": f"[Performance] {bottleneck.get('description')}",
                    "title": "Performance Bottleneck",
                })
        
        # Determine overall conclusion
        if "failure" in conclusions:
            final_conclusion = "failure"
        elif "neutral" in conclusions:
            final_conclusion = "neutral"
        else:
            final_conclusion = "success"
        
        summary = self._generate_summary(analysis_results)
        title = self._generate_check_title(analysis_results)
        
        # Create the check run
        check_run_id = await self.create_check_run(
            owner, repo, "Code Analysis", head_sha
        )
        
        if check_run_id:
            await self.complete_check_run(
                owner, repo, check_run_id,
                final_conclusion, title, summary, annotations
            )
        
        return CheckRunResult(
            conclusion=final_conclusion,
            title=title,
            summary=summary,
            annotations=annotations,
        )
    
    def _generate_summary(self, results: Dict[str, Any]) -> str:
        """Generate summary for check run."""
        lines = ["## Code Analysis Results\n"]
        
        # Security summary
        security = results.get("security", {})
        risk_score = security.get("risk_score", 0)
        summary = security.get("summary", {})
        
        lines.append("### Security Analysis")
        lines.append(f"- Risk Score: {risk_score}/100")
        lines.append(f"- Critical Issues: {summary.get('critical', 0)}")
        lines.append(f"- High Issues: {summary.get('high', 0)}")
        lines.append(f"- Medium Issues: {summary.get('medium', 0)}")
        lines.append("")
        
        # Optimization summary
        optimization = results.get("optimization", {})
        perf_score = optimization.get("performance_score", 100)
        suggestions = optimization.get("suggestions", [])
        
        lines.append("### Performance Analysis")
        lines.append(f"- Performance Score: {perf_score}/100")
        lines.append(f"- Optimization Suggestions: {len(suggestions)}")
        lines.append(f"- Bottlenecks Found: {len(optimization.get('bottlenecks', []))}")
        lines.append("")
        
        # Analysis summary
        analysis = results.get("analysis", {})
        issues = analysis.get("issues", [])
        
        lines.append("### Code Quality")
        lines.append(f"- Issues Found: {len(issues)}")
        lines.append(f"- Patterns Detected: {', '.join(analysis.get('patterns', [])[:5])}")
        
        return "\n".join(lines)
    
    def _generate_check_title(self, results: Dict[str, Any]) -> str:
        """Generate title for check run."""
        security = results.get("security", {})
        optimization = results.get("optimization", {})
        
        parts = []
        
        risk_score = security.get("risk_score", 0)
        if risk_score > 70:
            parts.append("Security Issues")
        elif risk_score > 30:
            parts.append("Security Concerns")
        
        perf_score = optimization.get("performance_score", 100)
        if perf_score < 70:
            parts.append("Performance Issues")
        
        if not parts:
            parts = ["Code Analysis Passed"]
        
        return " | ".join(parts)
    
    async def post_pr_review_comment(
        self,
        owner: str,
        repo: str,
        pr_number: int,
        analysis_results: Dict[str, Any],
    ):
        """Post analysis results as PR review comments."""
        security = analysis_results.get("security", {})
        
        for vuln in security.get("vulnerabilities", [])[:20]:
            await self.client.create_pr_comment(
                owner=owner,
                repo=repo,
                pr_number=pr_number,
                body=self._format_vulnerability_comment(vuln),
                commit_id=analysis_results.get("commit_sha"),
                path=vuln.get("file_path"),
                line=vuln.get("line"),
            )
        
        optimization = analysis_results.get("optimization", {})
        
        for suggestion in optimization.get("suggestions", [])[:20]:
            await self.client.create_pr_comment(
                owner=owner,
                repo=repo,
                pr_number=pr_number,
                body=self._format_suggestion_comment(suggestion),
                commit_id=analysis_results.get("commit_sha"),
                path=suggestion.get("file_path"),
                line=suggestion.get("line"),
            )
    
    def _format_vulnerability_comment(self, vuln: Dict) -> str:
        """Format vulnerability as a comment."""
        severity_emoji = {
            "critical": ":rotating_light:",
            "high": ":warning:",
            "medium": ":large_yellow_circle:",
            "low": ":information_source:",
            "info": ":memo:",
        }.get(vuln.get("severity", "info"), ":warning:")
        
        return f"""{severity_emoji} **{vuln.get('title', 'Security Issue')}**

**Severity:** {vuln.get('severity', 'unknown').upper()}
**CWE:** {vuln.get('cwe_id', 'N/A')}

{vuln.get('description', '')}

**Remediation:**
{vuln.get('remediation', 'Review and fix this issue.')}
"""
    
    def _format_suggestion_comment(self, suggestion: Dict) -> str:
        """Format optimization suggestion as a comment."""
        impact_emoji = {
            "high": ":zap:",
            "medium": ":wrench:",
            "low": ":art:",
        }.get(suggestion.get("impact", "low"), ":art:")
        
        return f"""{impact_emoji} **{suggestion.get('title', 'Optimization Suggestion')}**

**Category:** {suggestion.get('category', 'general')}
**Impact:** {suggestion.get('impact', 'unknown')}

{suggestion.get('description', '')}

**Estimated Improvement:** {suggestion.get('estimated_improvement', 'N/A')}
"""
