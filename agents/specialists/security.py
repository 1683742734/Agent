"""Security scanner agent for vulnerability detection and risk assessment."""

import re
from typing import Dict, List, Any, Optional
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

import structlog

from core.agent import Agent
from core.models import AgentConfig, AgentResponse, AgentStatus

logger = structlog.get_logger()


class Severity(str, Enum):
    """Vulnerability severity levels."""
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


@dataclass
class Vulnerability:
    """Represents a detected vulnerability."""
    cwe_id: Optional[str]
    title: str
    description: str
    severity: Severity
    line: int
    code_snippet: str
    remediation: str
    references: List[str]


class SecurityAgent(Agent):
    """Agent specialized in security scanning and vulnerability detection."""
    
    # Security vulnerability patterns
    SQL_INJECTION_PATTERNS = [
        (r'execute\s*\(\s*["\'].*%s.*["\']', "SQL query with string formatting"),
        (r'cursor\.execute\s*\([^,]+,\s*\[.*\)', "Potential SQL injection via list parameters"),
        (r'"\s*\+\s*\w+\s*\+\s*".*sql', "SQL concatenation with user input"),
        (r'f["\'].*SELECT.*\{', "F-string SQL query construction"),
    ]
    
    XSS_PATTERNS = [
        (r'innerHTML\s*=\s*\w+', "Direct DOM manipulation with innerHTML"),
        (r'dangerouslySetInnerHTML', "React dangerous inner HTML"),
        (r'document\.write\s*\(', "Dynamic document.write usage"),
        (r'\.html\s*\(\s*\w+\s*\)', "jQuery HTML injection"),
    ]
    
    AUTH_PATTERNS = [
        (r'if\s*\(\s*user\s*==\s*["\']admin["\']', "Hardcoded admin check"),
        (r'password\s*==\s*["\']', "Hardcoded password comparison"),
        (r'MD5\s*\(', "MD5 hash usage (insecure)"),
        (r'SHA1\s*\(', "SHA1 hash usage (deprecated)"),
    ]
    
    PATTERN_PATTERNS = [
        (r'eval\s*\(', "Use of eval() function"),
        (r'exec\s*\(', "Use of exec() function"),
        (r'__import__\s*\(', "Dynamic import usage"),
        (r'os\.system\s*\(', "System command execution"),
        (r'subprocess\.call\s*\([^,]+shell\s*=\s*True', "Shell command injection"),
    ]
    
    CRYPTO_PATTERNS = [
        (r'crypto\.createCipher', "Weak crypto cipher (deprecated)"),
        (r'math\.random\s*\(\)', "Math.random for security purposes"),
        (r'SecureRandom\(\)', "Missing cryptographically secure random"),
    ]
    
    SENSITIVE_DATA_PATTERNS = [
        (r'api[_-]?key\s*=\s*["\'][^"\']{10,}["\']', "Hardcoded API key"),
        (r'secret\s*=\s*["\'][^"\']{10,}["\']', "Hardcoded secret"),
        (r'password\s*=\s*["\'][^"\']{6,}["\']', "Hardcoded password"),
        (r'token\s*=\s*["\'][^"\']{20,}["\']', "Hardcoded token"),
        (r'private[_-]?key\s*=', "Hardcoded private key"),
    ]
    
    def __init__(self, config: AgentConfig, message_bus: Any = None):
        super().__init__(config, message_bus)
        self.cwe_database = self._load_cwe_database()
    
    def _load_cwe_database(self) -> Dict[str, Dict[str, str]]:
        """Load CWE vulnerability database."""
        return {
            "CWE-89": {
                "name": "SQL Injection",
                "description": "The application constructs an SQL query with external input without neutralizing special characters.",
                "remediation": "Use parameterized queries or ORM frameworks.",
            },
            "CWE-79": {
                "name": "Cross-site Scripting (XSS)",
                "description": "The application includes user input in web pages without proper validation or encoding.",
                "remediation": "Use output encoding and Content Security Policy.",
            },
            "CWE-798": {
                "name": "Use of Hard-coded Credentials",
                "description": "The code contains hard-coded credentials for authentication.",
                "remediation": "Use environment variables or secure secret management.",
            },
            "CWE-94": {
                "name": "Code Injection",
                "description": "The application executes user-supplied code without proper validation.",
                "remediation": "Avoid dynamic code execution; use safe APIs.",
            },
            "CWE-310": {
                "name": "Cryptographic Issues",
                "description": "Use of weak or broken cryptographic algorithms.",
                "remediation": "Use strong, up-to-date cryptographic libraries.",
            },
            "CWE-312": {
                "name": "Cleartext Storage of Sensitive Information",
                "description": "Sensitive information is stored in plaintext.",
                "remediation": "Encrypt sensitive data at rest.",
            },
            "CWE-78": {
                "name": "OS Command Injection",
                "description": "The application executes OS commands with external input without sanitization.",
                "remediation": "Use parameterized APIs instead of shell commands.",
            },
            "CWE-601": {
                "name": "Open Redirect",
                "description": "The application redirects users to untrusted external sites.",
                "remediation": "Validate and whitelist redirect destinations.",
            },
        }
    
    async def analyze(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Perform security analysis on code."""
        code_content = context.get("content", "")
        file_path = context.get("file_path", "unknown")
        language = context.get("language", "unknown")
        
        vulnerabilities = []
        vulnerabilities.extend(self._check_sql_injection(code_content, language))
        vulnerabilities.extend(self._check_xss(code_content, language))
        vulnerabilities.extend(self._check_authentication(code_content, language))
        vulnerabilities.extend(self._check_dangerous_patterns(code_content, language))
        vulnerabilities.extend(self._check_crypto_issues(code_content, language))
        vulnerabilities.extend(self._check_sensitive_data(code_content, language))
        
        risk_score = self._calculate_risk_score(vulnerabilities)
        compliance_checks = self._check_compliance(code_content, language)
        
        return {
            "vulnerabilities": [self._vuln_to_dict(v) for v in vulnerabilities],
            "risk_score": risk_score,
            "summary": {
                "critical": len([v for v in vulnerabilities if v.severity == Severity.CRITICAL]),
                "high": len([v for v in vulnerabilities if v.severity == Severity.HIGH]),
                "medium": len([v for v in vulnerabilities if v.severity == Severity.MEDIUM]),
                "low": len([v for v in vulnerabilities if v.severity == Severity.LOW]),
                "info": len([v for v in vulnerabilities if v.severity == Severity.INFO]),
            },
            "compliance": compliance_checks,
            "recommendations": self._generate_security_recommendations(vulnerabilities, risk_score),
        }
    
    def _check_sql_injection(self, content: str, language: str) -> List[Vulnerability]:
        """Check for SQL injection vulnerabilities."""
        vulnerabilities = []
        lines = content.split('\n')
        
        for i, line in enumerate(lines, 1):
            for pattern, description in self.SQL_INJECTION_PATTERNS:
                if re.search(pattern, line, re.IGNORECASE):
                    vulnerabilities.append(Vulnerability(
                        cwe_id="CWE-89",
                        title="Potential SQL Injection",
                        description=description,
                        severity=Severity.HIGH,
                        line=i,
                        code_snippet=line.strip(),
                        remediation=self.cwe_database.get("CWE-89", {}).get("remediation", ""),
                        references=["https://owasp.org/www-community/attacks/SQL_Injection"],
                    ))
        
        return vulnerabilities
    
    def _check_xss(self, content: str, language: str) -> List[Vulnerability]:
        """Check for XSS vulnerabilities."""
        vulnerabilities = []
        lines = content.split('\n')
        
        for i, line in enumerate(lines, 1):
            for pattern, description in self.XSS_PATTERNS:
                if re.search(pattern, line, re.IGNORECASE):
                    vulnerabilities.append(Vulnerability(
                        cwe_id="CWE-79",
                        title="Potential Cross-site Scripting (XSS)",
                        description=description,
                        severity=Severity.MEDIUM,
                        line=i,
                        code_snippet=line.strip(),
                        remediation=self.cwe_database.get("CWE-79", {}).get("remediation", ""),
                        references=["https://owasp.org/www-community/attacks/xss/"],
                    ))
        
        return vulnerabilities
    
    def _check_authentication(self, content: str, language: str) -> List[Vulnerability]:
        """Check for authentication-related issues."""
        vulnerabilities = []
        lines = content.split('\n')
        
        for i, line in enumerate(lines, 1):
            for pattern, description in self.AUTH_PATTERNS:
                if re.search(pattern, line, re.IGNORECASE):
                    vulnerabilities.append(Vulnerability(
                        cwe_id="CWE-798",
                        title="Use of Hard-coded Credentials",
                        description=description,
                        severity=Severity.HIGH,
                        line=i,
                        code_snippet=line.strip(),
                        remediation=self.cwe_database.get("CWE-798", {}).get("remediation", ""),
                        references=["https://owasp.org/www-project-top-ten/2017/A3-2017-sensitive-data-exposure"],
                    ))
        
        return vulnerabilities
    
    def _check_dangerous_patterns(self, content: str, language: str) -> List[Vulnerability]:
        """Check for dangerous code patterns."""
        vulnerabilities = []
        lines = content.split('\n')
        
        for i, line in enumerate(lines, 1):
            for pattern, description in self.PATTERN_PATTERNS:
                if re.search(pattern, line, re.IGNORECASE):
                    vulnerabilities.append(Vulnerability(
                        cwe_id="CWE-94",
                        title="Code Injection Risk",
                        description=description,
                        severity=Severity.CRITICAL,
                        line=i,
                        code_snippet=line.strip(),
                        remediation=self.cwe_database.get("CWE-94", {}).get("remediation", ""),
                        references=["https://owasp.org/www-community/attacks/Code_Injection"],
                    ))
        
        return vulnerabilities
    
    def _check_crypto_issues(self, content: str, language: str) -> List[Vulnerability]:
        """Check for cryptographic issues."""
        vulnerabilities = []
        lines = content.split('\n')
        
        for i, line in enumerate(lines, 1):
            for pattern, description in self.CRYPTO_PATTERNS:
                if re.search(pattern, line, re.IGNORECASE):
                    vulnerabilities.append(Vulnerability(
                        cwe_id="CWE-310",
                        title="Cryptographic Issue",
                        description=description,
                        severity=Severity.MEDIUM,
                        line=i,
                        code_snippet=line.strip(),
                        remediation=self.cwe_database.get("CWE-310", {}).get("remediation", ""),
                        references=["https://owasp.org/www-project-top-ten/2017/A3-2017-sensitive-data-exposure"],
                    ))
        
        return vulnerabilities
    
    def _check_sensitive_data(self, content: str, language: str) -> List[Vulnerability]:
        """Check for exposed sensitive data."""
        vulnerabilities = []
        lines = content.split('\n')
        
        for i, line in enumerate(lines, 1):
            for pattern, description in self.SENSITIVE_DATA_PATTERNS:
                match = re.search(pattern, line, re.IGNORECASE)
                if match:
                    # Mask the actual value in the snippet
                    masked_line = re.sub(r'["\'][^"\']{3,}["\']', '***REDACTED***', line)
                    vulnerabilities.append(Vulnerability(
                        cwe_id="CWE-312",
                        title="Potential Exposure of Sensitive Information",
                        description=description,
                        severity=Severity.INFO,
                        line=i,
                        code_snippet=masked_line.strip(),
                        remediation=self.cwe_database.get("CWE-312", {}).get("remediation", ""),
                        references=["https://owasp.org/www-project-top-ten/2017/A3-2017-sensitive-data-exposure"],
                    ))
        
        return vulnerabilities
    
    def _calculate_risk_score(self, vulnerabilities: List[Vulnerability]) -> float:
        """Calculate overall risk score (0-100)."""
        if not vulnerabilities:
            return 0.0
        
        weights = {
            Severity.CRITICAL: 25,
            Severity.HIGH: 15,
            Severity.MEDIUM: 7,
            Severity.LOW: 3,
            Severity.INFO: 1,
        }
        
        total_risk = sum(weights.get(v.severity, 1) for v in vulnerabilities)
        return min(100, total_risk)
    
    def _check_compliance(self, content: str, language: str) -> Dict[str, Any]:
        """Check code against security compliance standards."""
        checks = {
            "has_https_redirect": bool(re.search(r'https', content, re.IGNORECASE)),
            "has_security_headers": bool(re.search(r'(X-Frame-Options|X-Content-Type-Options|CSP)', content)),
            "has_input_validation": bool(re.search(r'(validate|sanitize|escape|encode)', content, re.IGNORECASE)),
            "has_error_handling": bool(re.search(r'try\s*:|catch|except', content)),
            "has_logging": bool(re.search(r'log|logger|debug', content, re.IGNORECASE)),
            "has_rate_limiting": bool(re.search(r'rate[_-]?limit|throttle', content, re.IGNORECASE)),
        }
        
        return {
            "checks": checks,
            "compliance_score": round(sum(checks.values()) / len(checks) * 100, 1),
        }
    
    def _generate_security_recommendations(
        self,
        vulnerabilities: List[Vulnerability],
        risk_score: float
    ) -> List[str]:
        """Generate security improvement recommendations."""
        recommendations = []
        
        if risk_score >= 70:
            recommendations.append("CRITICAL: High risk score detected. Immediate security review required.")
        
        critical_vulns = [v for v in vulnerabilities if v.severity == Severity.CRITICAL]
        if critical_vulns:
            recommendations.append(
                f"Address {len(critical_vulns)} critical vulnerabilities immediately, "
                "particularly code injection risks."
            )
        
        high_vulns = [v for v in vulnerabilities if v.severity == Severity.HIGH]
        if high_vulns:
            recommendations.append(
                f"Review {len(high_vulns)} high-severity issues, "
                "focusing on SQL injection and hardcoded credentials."
            )
        
        if not any(v.cwe_id == "CWE-312" for v in vulnerabilities):
            recommendations.append(
                "No hardcoded secrets detected. Continue using secure secret management."
            )
        
        recommendations.append("Implement security testing in CI/CD pipeline.")
        recommendations.append("Enable dependency scanning for third-party libraries.")
        
        return recommendations
    
    def _vuln_to_dict(self, vuln: Vulnerability) -> Dict[str, Any]:
        """Convert vulnerability to dictionary."""
        return {
            "cwe_id": vuln.cwe_id,
            "title": vuln.title,
            "description": vuln.description,
            "severity": vuln.severity.value,
            "line": vuln.line,
            "code_snippet": vuln.code_snippet,
            "remediation": vuln.remediation,
            "references": vuln.references,
        }
    
    async def process_task(self, task: Dict[str, Any]) -> AgentResponse:
        """Process a security scanning task."""
        self.logger.info("Processing security scan", task_id=task.get("id"))
        
        try:
            result = await self.analyze(task)
            
            risk_score = result.get("risk_score", 0)
            critical_count = result.get("summary", {}).get("critical", 0)
            
            confidence = 0.95
            if risk_score > 70:
                confidence = 0.90
            
            return AgentResponse(
                success=True,
                agent_name=self.config.name,
                task_id=task.get("id", "unknown"),
                result=result,
                confidence=confidence,
                suggestions=result.get("recommendations", []),
            )
            
        except Exception as e:
            self.logger.error("Security scan failed", error=str(e))
            return AgentResponse(
                success=False,
                agent_name=self.config.name,
                task_id=task.get("id", "unknown"),
                error=str(e),
            )
