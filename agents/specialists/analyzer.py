"""Code analyzer agent for understanding code structure and patterns."""

import re
from typing import Dict, List, Any, Optional, Set
from dataclasses import dataclass
from collections import defaultdict
import ast

import structlog

from core.agent import Agent
from core.models import AgentConfig, AgentResponse, AgentStatus

logger = structlog.get_logger()


@dataclass
class CodeAnalysis:
    """Results from code analysis."""
    file_path: str
    language: str
    lines_of_code: int
    complexity: int
    functions: List[Dict[str, Any]]
    classes: List[Dict[str, Any]]
    imports: List[str]
    dependencies: List[str]
    patterns: List[str]
    issues: List[Dict[str, Any]]


class AnalyzerAgent(Agent):
    """Agent specialized in code analysis and understanding."""
    
    PATTERNS = {
        "singleton": r"class\s+\w+.*:\s*\n.*_instance",
        "factory": r"def\s+(create|build|make|generate)\w*",
        "observer": r"(add|remove|notify).*listener",
        "strategy": r"class\s+\w*Strategy",
        "decorator": r"@.*decorator",
        "async_pattern": r"async\s+(def|for|with)",
        "comprehension": r"\[.*for.*in.*\]",
        "context_manager": r"def\s+__enter__|with\s+",
    }
    
    def __init__(self, config: AgentConfig, message_bus: Any = None):
        super().__init__(config, message_bus)
        self.analysis_cache: Dict[str, CodeAnalysis] = {}
        self.language_patterns = {
            "python": self._analyze_python,
            "javascript": self._analyze_javascript,
            "typescript": self._analyze_javascript,
            "java": self._analyze_java,
            "go": self._analyze_go,
            "rust": self._analyze_rust,
        }
    
    async def analyze(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Perform comprehensive code analysis."""
        code_content = context.get("content", "")
        file_path = context.get("file_path", "unknown")
        language = context.get("language", self._detect_language(file_path))
        
        analyzer = self.language_patterns.get(language, self._analyze_generic)
        analysis = await analyzer(code_content, file_path)
        
        patterns_found = self._detect_patterns(code_content)
        analysis.patterns.extend(patterns_found)
        
        analysis.issues.extend(self._detect_code_issues(code_content, language))
        
        return {
            "analysis": {
                "language": analysis.language,
                "lines_of_code": analysis.lines_of_code,
                "complexity": analysis.complexity,
                "functions": analysis.functions,
                "classes": analysis.classes,
                "imports": analysis.imports,
                "dependencies": analysis.dependencies,
                "patterns": analysis.patterns,
                "issues": analysis.issues,
            },
            "metrics": self._calculate_metrics(analysis),
            "recommendations": self._generate_recommendations(analysis),
        }
    
    async def _analyze_python(self, content: str, file_path: str) -> CodeAnalysis:
        """Analyze Python code using AST."""
        analysis = CodeAnalysis(
            file_path=file_path,
            language="python",
            lines_of_code=len(content.splitlines()),
            complexity=0,
            functions=[],
            classes=[],
            imports=[],
            dependencies=[],
            patterns=[],
            issues=[],
        )
        
        try:
            tree = ast.parse(content)
            
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef):
                    complexity = self._calculate_cyclomatic_complexity(node)
                    analysis.complexity += complexity
                    analysis.functions.append({
                        "name": node.name,
                        "line": node.lineno,
                        "args": [arg.arg for arg in node.args.args],
                        "complexity": complexity,
                        "is_async": isinstance(node, ast.AsyncFunctionDef),
                    })
                
                elif isinstance(node, ast.ClassDef):
                    methods = [
                        n.name for n in node.body 
                        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                    ]
                    analysis.classes.append({
                        "name": node.name,
                        "line": node.lineno,
                        "methods": methods,
                    })
                
                elif isinstance(node, ast.Import):
                    for alias in node.names:
                        analysis.imports.append(alias.name)
                
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        analysis.imports.append(node.module)
            
            analysis.dependencies = self._extract_dependencies(content, "python")
            
        except SyntaxError as e:
            analysis.issues.append({
                "type": "syntax_error",
                "message": str(e),
                "line": e.lineno,
            })
        
        return analysis
    
    async def _analyze_javascript(self, content: str, file_path: str) -> CodeAnalysis:
        """Analyze JavaScript/TypeScript code."""
        analysis = CodeAnalysis(
            file_path=file_path,
            language="javascript",
            lines_of_code=len(content.splitlines()),
            complexity=0,
            functions=[],
            classes=[],
            imports=[],
            dependencies=[],
            patterns=[],
            issues=[],
        )
        
        func_pattern = r"(?:function\s+(\w+)|(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?\(|(\w+)\s*:\s*(?:async\s*)?\()"
        for match in re.finditer(func_pattern, content):
            func_name = match.group(1) or match.group(2) or match.group(3)
            if func_name:
                line_num = content[:match.start()].count('\n') + 1
                analysis.functions.append({
                    "name": func_name,
                    "line": line_num,
                })
                analysis.complexity += self._estimate_complexity(content, match.start(), match.end())
        
        import_pattern = r"(?:import|from|require)\s+['\"]([^'\"]+)['\"]"
        analysis.imports = re.findall(import_pattern, content)
        
        class_pattern = r"class\s+(\w+)(?:\s+extends\s+(\w+))?"
        for match in re.finditer(class_pattern, content):
            line_num = content[:match.start()].count('\n') + 1
            analysis.classes.append({
                "name": match.group(1),
                "line": line_num,
                "extends": match.group(2),
            })
        
        analysis.dependencies = self._extract_dependencies(content, "javascript")
        
        return analysis
    
    async def _analyze_java(self, content: str, file_path: str) -> CodeAnalysis:
        """Analyze Java code."""
        analysis = CodeAnalysis(
            file_path=file_path,
            language="java",
            lines_of_code=len(content.splitlines()),
            complexity=0,
            functions=[],
            classes=[],
            imports=[],
            dependencies=[],
            patterns=[],
            issues=[],
        )
        
        method_pattern = r"(?:public|private|protected)?\s*(?:static)?\s*\w+\s+(\w+)\s*\("
        for match in re.finditer(method_pattern, content):
            line_num = content[:match.start()].count('\n') + 1
            analysis.functions.append({
                "name": match.group(1),
                "line": line_num,
            })
        
        import_pattern = r"import\s+([\w.]+);"
        analysis.imports = re.findall(import_pattern, content)
        
        class_pattern = r"(?:class|interface|enum)\s+(\w+)"
        for match in re.finditer(class_pattern, content):
            line_num = content[:match.start()].count('\n') + 1
            analysis.classes.append({
                "name": match.group(1),
                "line": line_num,
            })
        
        return analysis
    
    async def _analyze_go(self, content: str, file_path: str) -> CodeAnalysis:
        """Analyze Go code."""
        analysis = CodeAnalysis(
            file_path=file_path,
            language="go",
            lines_of_code=len(content.splitlines()),
            complexity=0,
            functions=[],
            classes=[],  # Go doesn't have classes, but has structs
            imports=[],
            dependencies=[],
            patterns=[],
            issues=[],
        )
        
        func_pattern = r"func\s+(?:\(\w+\s+\*?\w+\)\s*)?(\w+)\s*\("
        for match in re.finditer(func_pattern, content):
            line_num = content[:match.start()].count('\n') + 1
            analysis.functions.append({
                "name": match.group(1),
                "line": line_num,
            })
        
        import_pattern = r"import\s+(?:\(\s*)?[\"\']([^\"\']+)[\"\']\s*(?:\))?"
        analysis.imports = re.findall(import_pattern, content)
        
        struct_pattern = r"type\s+(\w+)\s+struct"
        for match in re.finditer(struct_pattern, content):
            line_num = content[:match.start()].count('\n') + 1
            analysis.classes.append({
                "name": match.group(1),
                "line": line_num,
                "type": "struct",
            })
        
        return analysis
    
    async def _analyze_rust(self, content: str, file_path: str) -> CodeAnalysis:
        """Analyze Rust code."""
        analysis = CodeAnalysis(
            file_path=file_path,
            language="rust",
            lines_of_code=len(content.splitlines()),
            complexity=0,
            functions=[],
            classes=[],  # Rust uses structs and impls
            imports=[],
            dependencies=[],
            patterns=[],
            issues=[],
        )
        
        func_pattern = r"(?:pub\s+)?(?:async\s+)?fn\s+(\w+)"
        for match in re.finditer(func_pattern, content):
            line_num = content[:match.start()].count('\n') + 1
            analysis.functions.append({
                "name": match.group(1),
                "line": line_num,
            })
        
        use_pattern = r"use\s+([\w:]+)"
        analysis.imports = re.findall(use_pattern, content)
        
        struct_pattern = r"struct\s+(\w+)"
        for match in re.finditer(struct_pattern, content):
            line_num = content[:match.start()].count('\n') + 1
            analysis.classes.append({
                "name": match.group(1),
                "line": line_num,
                "type": "struct",
            })
        
        impl_pattern = r"impl\s+(?:<[^>]+>\s*)?(\w+)"
        for match in re.finditer(impl_pattern, content):
            analysis.patterns.append("impl_pattern")
            break
        
        return analysis
    
    async def _analyze_generic(self, content: str, file_path: str) -> CodeAnalysis:
        """Generic analysis for unknown languages."""
        return CodeAnalysis(
            file_path=file_path,
            language="unknown",
            lines_of_code=len(content.splitlines()),
            complexity=0,
            functions=[],
            classes=[],
            imports=[],
            dependencies=[],
            patterns=self._detect_patterns(content),
            issues=[],
        )
    
    def _detect_language(self, file_path: str) -> str:
        """Detect programming language from file extension."""
        ext_map = {
            ".py": "python",
            ".js": "javascript",
            ".ts": "typescript",
            ".jsx": "javascript",
            ".tsx": "typescript",
            ".java": "java",
            ".go": "go",
            ".rs": "rust",
            ".cpp": "cpp",
            ".c": "c",
            ".h": "c",
            ".hpp": "cpp",
            ".cs": "csharp",
            ".rb": "ruby",
            ".php": "php",
            ".swift": "swift",
            ".kt": "kotlin",
        }
        
        for ext, lang in ext_map.items():
            if file_path.endswith(ext):
                return lang
        
        return "unknown"
    
    def _detect_patterns(self, content: str) -> List[str]:
        """Detect design patterns in code."""
        patterns_found = []
        
        for pattern_name, pattern_regex in self.PATTERNS.items():
            if re.search(pattern_regex, content, re.MULTILINE):
                patterns_found.append(pattern_name)
        
        return patterns_found
    
    def _detect_code_issues(self, content: str, language: str) -> List[Dict[str, Any]]:
        """Detect common code issues."""
        issues = []
        lines = content.split('\n')
        
        for i, line in enumerate(lines, 1):
            if len(line) > 120:
                issues.append({
                    "type": "line_too_long",
                    "message": f"Line exceeds 120 characters ({len(line)} chars)",
                    "line": i,
                    "severity": "warning",
                })
            
            if re.match(r'^\s*$', line):
                continue
            if line.endswith((' ', '\t')):
                issues.append({
                    "type": "trailing_whitespace",
                    "message": "Line has trailing whitespace",
                    "line": i,
                    "severity": "info",
                })
        
        if language == "python":
            if "except:" in content and "except Exception" not in content:
                issues.append({
                    "type": "bare_except",
                    "message": "Bare except clause used",
                    "severity": "warning",
                })
            
            if re.search(r"from\s+\w+\s+import\s+\*", content):
                issues.append({
                    "type": "wildcard_import",
                    "message": "Wildcard import used",
                    "severity": "info",
                })
        
        return issues
    
    def _calculate_cyclomatic_complexity(self, node: ast.FunctionDef) -> int:
        """Calculate cyclomatic complexity for Python AST node."""
        complexity = 1
        
        for child in ast.walk(node):
            if isinstance(child, (ast.If, ast.While, ast.For, ast.AsyncFor)):
                complexity += 1
            elif isinstance(child, ast.BoolOp):
                complexity += len(child.values) - 1
        
        return complexity
    
    def _estimate_complexity(self, content: str, start: int, end: int) -> int:
        """Estimate complexity for non-Python code."""
        snippet = content[start:end]
        complexity = 1
        
        complexity += snippet.count('if')
        complexity += snippet.count('for')
        complexity += snippet.count('while')
        complexity += snippet.count('case')
        
        return max(1, complexity)
    
    def _extract_dependencies(self, content: str, language: str) -> List[str]:
        """Extract external dependencies from code."""
        deps = []
        
        if language == "python":
            req_match = re.findall(r'(?:import|from)\s+([\w.]+)', content)
            standard_lib = {
                'os', 'sys', 're', 'json', 'math', 'datetime', 'time',
                'collections', 'itertools', 'functools', 'typing', 'pathlib',
            }
            deps = [d for d in req_match if d.split('.')[0] not in standard_lib]
        
        elif language in ("javascript", "typescript"):
            dep_patterns = [
                r"from\s+['\"]([^'\"]+)['\"]",
                r"require\s*\(\s*['\"]([^'\"]+)['\"]\s*\)",
                r"import\s+['\"]([^'\"]+)['\"]",
            ]
            for pattern in dep_patterns:
                deps.extend(re.findall(pattern, content))
        
        return list(set(deps))
    
    def _calculate_metrics(self, analysis: CodeAnalysis) -> Dict[str, Any]:
        """Calculate code quality metrics."""
        avg_func_complexity = 0
        if analysis.functions:
            avg_func_complexity = sum(
                f.get("complexity", 1) for f in analysis.functions
            ) / len(analysis.functions)
        
        return {
            "lines_of_code": analysis.lines_of_code,
            "function_count": len(analysis.functions),
            "class_count": len(analysis.classes),
            "import_count": len(analysis.imports),
            "dependency_count": len(analysis.dependencies),
            "pattern_count": len(analysis.patterns),
            "issue_count": len(analysis.issues),
            "avg_function_complexity": round(avg_func_complexity, 2),
            "maintainability_score": self._calculate_maintainability(analysis),
        }
    
    def _calculate_maintainability(self, analysis: CodeAnalysis) -> float:
        """Calculate maintainability index (0-100)."""
        if analysis.lines_of_code == 0:
            return 100.0
        
        volume = analysis.lines_of_code * (1 + analysis.complexity / 100)
        maintainability = max(0, min(100, 171 - 5.2 * (volume ** 0.5) - 0.23 * analysis.complexity))
        
        return round(maintainability, 2)
    
    def _generate_recommendations(self, analysis: CodeAnalysis) -> List[str]:
        """Generate improvement recommendations."""
        recommendations = []
        
        if analysis.lines_of_code > 500:
            recommendations.append(
                f"File has {analysis.lines_of_code} lines. Consider splitting into smaller modules."
            )
        
        avg_complexity = sum(f.get("complexity", 1) for f in analysis.functions) / max(1, len(analysis.functions))
        if avg_complexity > 10:
            recommendations.append(
                f"Average function complexity is {avg_complexity:.1f}. Consider refactoring complex functions."
            )
        
        if len(analysis.imports) > 30:
            recommendations.append(
                f"File has {len(analysis.imports)} imports. Consider consolidating or restructuring."
            )
        
        high_complexity = [f for f in analysis.functions if f.get("complexity", 1) > 15]
        if high_complexity:
            recommendations.append(
                f"{len(high_complexity)} function(s) have high complexity. Review for refactoring."
            )
        
        if analysis.patterns:
            recommendations.append(
                f"Detected patterns: {', '.join(analysis.patterns)}"
            )
        
        return recommendations
    
    async def process_task(self, task: Dict[str, Any]) -> AgentResponse:
        """Process an analysis task."""
        self.logger.info("Processing analysis task", task_id=task.get("id"))
        
        try:
            result = await self.analyze(task)
            
            issues_count = len(result.get("analysis", {}).get("issues", []))
            high_complexity = sum(
                1 for f in result.get("analysis", {}).get("functions", [])
                if f.get("complexity", 1) > 10
            )
            
            confidence = 1.0
            if issues_count > 10:
                confidence -= 0.1
            if high_complexity > 5:
                confidence -= 0.1
            
            return AgentResponse(
                success=True,
                agent_name=self.config.name,
                task_id=task.get("id", "unknown"),
                result=result,
                confidence=max(0.5, confidence),
                suggestions=result.get("recommendations", []),
            )
            
        except Exception as e:
            self.logger.error("Analysis failed", error=str(e))
            return AgentResponse(
                success=False,
                agent_name=self.config.name,
                task_id=task.get("id", "unknown"),
                error=str(e),
            )
