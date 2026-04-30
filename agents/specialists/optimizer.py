"""Performance optimizer agent for code efficiency and optimization suggestions."""

import re
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass
from datetime import datetime

import structlog

from core.agent import Agent
from core.models import AgentConfig, AgentResponse, AgentStatus

logger = structlog.get_logger()


@dataclass
class OptimizationSuggestion:
    """Represents a performance optimization suggestion."""
    category: str
    title: str
    description: str
    line: int
    original_code: str
    suggested_code: str
    impact: str
    estimated_improvement: str


class OptimizerAgent(Agent):
    """Agent specialized in performance optimization and code efficiency."""
    
    # Performance anti-patterns
    LOOP_OPTIMIZATIONS = [
        (
            r'for\s+\w+\s+in\s+range\s*\(\s*len\s*\(\s*(\w+)\s*\)\s*\).*?\[\s*\w+\s*\]',
            "Use enumerate() instead of range(len()) for iteration",
            "enumerate",
        ),
        (
            r'\[\s*\w+\s+for\s+\w+\s+in\s+\w+\s+if\s+\w+\s+in\s+\w+\s*\]',
            "Consider using set intersection for membership testing",
            "set_lookup",
        ),
    ]
    
    DATA_STRUCTURE_HINTS = [
        ("list.append", "list.extend", "Use extend() instead of multiple append() calls"),
        ("dict.keys()", "in dict", "Use 'in dict' instead of 'in dict.keys()'"),
        ("dict.values()", "dict.items()", "Use items() when iterating over key-value pairs"),
        ("str + ", "str.join()", "Use str.join() for string concatenation in loops"),
    ]
    
    def __init__(self, config: AgentConfig, message_bus: Any = None):
        super().__init__(config, message_bus)
        self.language_optimizers = {
            "python": self._optimize_python,
            "javascript": self._optimize_javascript,
            "typescript": self._optimize_javascript,
            "java": self._optimize_java,
        }
    
    async def analyze(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Perform performance analysis on code."""
        code_content = context.get("content", "")
        file_path = context.get("file_path", "unknown")
        language = context.get("language", self._detect_language(file_path))
        
        metrics = self._collect_metrics(code_content, language)
        bottlenecks = self._identify_bottlenecks(code_content, language)
        suggestions = self._generate_suggestions(code_content, language)
        
        memory_analysis = self._analyze_memory_usage(code_content, language)
        algorithmic_complexity = self._estimate_complexity(code_content, language)
        
        return {
            "metrics": metrics,
            "bottlenecks": bottlenecks,
            "suggestions": [self._suggestion_to_dict(s) for s in suggestions],
            "memory_analysis": memory_analysis,
            "algorithmic_complexity": algorithmic_complexity,
            "performance_score": self._calculate_performance_score(metrics, bottlenecks),
            "recommendations": self._generate_recommendations(suggestions, metrics),
        }
    
    def _collect_metrics(self, content: str, language: str) -> Dict[str, Any]:
        """Collect code performance metrics."""
        lines = content.split('\n')
        code_lines = [l for l in lines if l.strip() and not l.strip().startswith('#')]
        
        loops = self._count_loops(content)
        conditionals = self._count_conditionals(content)
        function_calls = self._count_function_calls(content)
        list_comprehensions = self._count_comprehensions(content)
        
        nested_depth = self._calculate_nesting_depth(content)
        
        return {
            "total_lines": len(lines),
            "code_lines": len(code_lines),
            "loop_count": loops,
            "conditional_count": conditionals,
            "function_call_count": function_calls,
            "list_comprehension_count": list_comprehensions,
            "max_nesting_depth": nested_depth,
            "comment_ratio": round((len(lines) - len(code_lines)) / max(1, len(lines)), 3),
        }
    
    def _count_loops(self, content: str) -> int:
        """Count loop constructs in code."""
        patterns = [
            r'\bfor\s+\w+',
            r'\bwhile\s+\w+',
            r'\.forEach\s*\(',
            r'\.map\s*\(',
            r'\.filter\s*\(',
        ]
        
        count = 0
        for pattern in patterns:
            count += len(re.findall(pattern, content))
        
        return count
    
    def _count_conditionals(self, content: str) -> int:
        """Count conditional statements."""
        patterns = [
            r'\bif\s+',
            r'\belif\s+',
            r'\belse\s*:',
            r'\?\s*\w+\s*:',
        ]
        
        count = 0
        for pattern in patterns:
            count += len(re.findall(pattern, content))
        
        return count
    
    def _count_function_calls(self, content: str) -> int:
        """Count function/method calls."""
        patterns = [
            r'\w+\s*\(',
            r'\.\w+\s*\(',
        ]
        
        return sum(len(re.findall(p, content)) for p in patterns)
    
    def _count_comprehensions(self, content: str) -> int:
        """Count list/set/dict comprehensions."""
        patterns = [
            r'\[[^\]]*\s+for\s+\w+\s+in\s+[^\]]+\]',
            r'\{[^\}]*\s+for\s+\w+\s+in\s+[^\}]+\}',
            r'\(\s*[^\)]*\s+for\s+\w+\s+in\s+[^\)]+\s+\)',
        ]
        
        count = 0
        for pattern in patterns:
            count += len(re.findall(pattern, content))
        
        return count
    
    def _calculate_nesting_depth(self, content: str) -> int:
        """Calculate maximum nesting depth."""
        max_depth = 0
        current_depth = 0
        
        for char in content:
            if char == '{' or char == '(' or char == '[':
                current_depth += 1
                max_depth = max(max_depth, current_depth)
            elif char == '}' or char == ')' or char == ']':
                current_depth = max(0, current_depth - 1)
        
        return max_depth
    
    def _identify_bottlenecks(self, content: str, language: str) -> List[Dict[str, Any]]:
        """Identify potential performance bottlenecks."""
        bottlenecks = []
        lines = content.split('\n')
        
        for i, line in enumerate(lines, 1):
            # Nested loops
            if self._is_nested_loop(content, i):
                bottlenecks.append({
                    "type": "nested_loop",
                    "line": i,
                    "severity": "high",
                    "description": "Nested loop detected - potential O(n^2) complexity",
                    "code": line.strip(),
                })
            
            # Inefficient string concatenation
            if re.search(r'\w+\s*\+=\s*["\']', line):
                bottlenecks.append({
                    "type": "string_concatenation",
                    "line": i,
                    "severity": "medium",
                    "description": "Inefficient string concatenation in loop",
                    "code": line.strip(),
                })
            
            # Repeated function calls
            if re.search(r'len\s*\(\s*\)', line):
                bottlenecks.append({
                    "type": "repeated_len",
                    "line": i,
                    "severity": "low",
                    "description": "len() called in loop condition - consider caching",
                    "code": line.strip(),
                })
            
            # Regex in loops
            if re.search(r're\.(search|match|findall|sub)', line):
                bottlenecks.append({
                    "type": "regex_in_loop",
                    "line": i,
                    "severity": "medium",
                    "description": "Regex operation - compile outside loop for better performance",
                    "code": line.strip(),
                })
        
        return bottlenecks
    
    def _is_nested_loop(self, content: str, line_number: int) -> bool:
        """Check if a line is part of a nested loop."""
        lines = content.split('\n')
        if line_number < 1 or line_number > len(lines):
            return False
        
        current_line = lines[line_number - 1].strip()
        
        if not (current_line.startswith('for ') or current_line.startswith('while ')):
            return False
        
        # Check if there's another loop before this one
        indent = len(current_line) - len(current_line.lstrip())
        for i in range(line_number - 2, -1, -1):
            prev_line = lines[i].strip()
            if prev_line.startswith('for ') or prev_line.startswith('while '):
                prev_indent = len(lines[i]) - len(lines[i].lstrip())
                if prev_indent < indent:
                    return True
        
        return False
    
    def _generate_suggestions(self, content: str, language: str) -> List[OptimizationSuggestion]:
        """Generate optimization suggestions."""
        suggestions = []
        lines = content.split('\n')
        
        optimizer = self.language_optimizers.get(
            language, 
            self._optimize_generic
        )
        
        for i, line in enumerate(lines, 1):
            for suggestion in optimizer(line, i):
                suggestions.append(suggestion)
        
        # Global optimizations
        suggestions.extend(self._check_global_optimizations(content))
        
        return suggestions
    
    def _optimize_python(self, line: str, line_num: int) -> List[OptimizationSuggestion]:
        """Python-specific optimizations."""
        suggestions = []
        
        # Range(len()) pattern
        if re.search(r'for\s+\w+\s+in\s+range\s*\(\s*len\s*\(', line):
            suggestions.append(OptimizationSuggestion(
                category="iteration",
                title="Use enumerate() for index iteration",
                description="Replace range(len()) with enumerate() for better readability and performance",
                line=line_num,
                original_code=line.strip(),
                suggested_code=re.sub(
                    r'for\s+(\w+)\s+in\s+range\s*\(\s*len\s*\(\s*(\w+)\s*\)\s*\)',
                    r'for \1, \2 in enumerate(\2)',
                    line
                ),
                impact="medium",
                estimated_improvement="10-20% iteration speed improvement",
            ))
        
        # Multiple appends
        if 'for ' in line and '.append' in line:
            context = "multiple_append"
            suggestions.append(OptimizationSuggestion(
                category="data_structure",
                title="Use extend() instead of multiple append()",
                description="Collect items in a list and use extend() for better performance",
                line=line_num,
                original_code=line.strip(),
                suggested_code=line.strip().replace('.append', '.extend'),
                impact="medium",
                estimated_improvement="30-50% when adding multiple items",
            ))
        
        # Inefficient membership testing
        if re.search(r'if\s+\w+\s+in\s+\w+\.keys\s*\(\s*\)', line):
            suggestions.append(OptimizationSuggestion(
                category="membership_testing",
                title="Simplify membership test",
                description="Remove .keys() - membership testing works directly on dict",
                line=line_num,
                original_code=line.strip(),
                suggested_code=re.sub(r'\.keys\s*\(\s*\)', '', line).strip(),
                impact="low",
                estimated_improvement="Minor - dictionary lookup optimization",
            ))
        
        return suggestions
    
    def _optimize_javascript(self, line: str, line_num: int) -> List[OptimizationSuggestion]:
        """JavaScript/TypeScript optimizations."""
        suggestions = []
        
        # Array loops
        if re.search(r'for\s*\(\s*let\s+\w+\s*=\s*0.*<\s*\w+\.length', line):
            suggestions.append(OptimizationSuggestion(
                category="iteration",
                title="Use for-of or forEach for array iteration",
                description="Modern iteration methods are often more optimized and readable",
                line=line_num,
                original_code=line.strip(),
                suggested_code="// Consider: for (const item of array) or array.forEach()",
                impact="low",
                estimated_improvement="Varies by use case",
            ))
        
        # Object.keys iteration
        if re.search(r'Object\.keys\s*\(\s*\w+\s*\)\.forEach', line):
            suggestions.append(OptimizationSuggestion(
                category="iteration",
                title="Consider direct object iteration",
                description="Use for-in or Object.entries() for object iteration",
                line=line_num,
                original_code=line.strip(),
                suggested_code="// Consider: for (const [key, value] of Object.entries(obj))",
                impact="low",
                estimated_improvement="Reduced overhead",
            ))
        
        return suggestions
    
    def _optimize_java(self, line: str, line_num: int) -> List[OptimizationSuggestion]:
        """Java optimizations."""
        suggestions = []
        
        # String concatenation in loop
        if 'for' in line and '+' in line and '"' in line:
            suggestions.append(OptimizationSuggestion(
                category="string_concatenation",
                title="Use StringBuilder for string concatenation in loops",
                description="String concatenation in loops creates multiple String objects",
                line=line_num,
                original_code=line.strip(),
                suggested_code="// Use StringBuilder: StringBuilder sb = new StringBuilder();",
                impact="high",
                estimated_improvement="Significant for large iterations",
            ))
        
        return suggestions
    
    def _optimize_generic(self, line: str, line_num: int) -> List[OptimizationSuggestion]:
        """Generic optimizations for unknown languages."""
        return []
    
    def _check_global_optimizations(self, content: str) -> List[OptimizationSuggestion]:
        """Check for global optimization opportunities."""
        suggestions = []
        
        # Unused imports
        imports = re.findall(r'^import\s+(\w+)', content, re.MULTILINE)
        used_imports = set()
        
        for imp in imports:
            if re.search(rf'\b{imp}\b', content):
                used_imports.add(imp)
        
        unused = [i for i in imports if i not in used_imports]
        if unused:
            suggestions.append(OptimizationSuggestion(
                category="cleanup",
                title="Unused imports detected",
                description=f"Consider removing unused imports: {', '.join(unused)}",
                line=0,
                original_code="",
                suggested_code="Remove unused imports",
                impact="low",
                estimated_improvement="Reduced module load time",
            ))
        
        return suggestions
    
    def _analyze_memory_usage(self, content: str, language: str) -> Dict[str, Any]:
        """Analyze potential memory issues."""
        issues = []
        
        # Large list/dict creation
        if re.search(r'\[.*for.*in.*\]', content):
            issues.append("List comprehension creates full list in memory")
        
        if re.search(r'\bdict\s*\(\s*zip\s*\(', content):
            issues.append("dict() from zip() - may be inefficient for large datasets")
        
        # String operations
        if content.count('+') > 10 and '"' in content:
            issues.append("Multiple string concatenations - consider join()")
        
        return {
            "potential_issues": issues,
            "estimated_memory_footprint": self._estimate_memory(content),
        }
    
    def _estimate_memory(self, content: str) -> str:
        """Estimate memory footprint of code constructs."""
        lines = len(content.split('\n'))
        collections = len(re.findall(r'[\[\{\(]', content))
        
        if lines < 100 and collections < 50:
            return "Low - minimal memory concerns"
        elif lines < 500 and collections < 200:
            return "Moderate - monitor large data structures"
        else:
            return "High - consider streaming/chunking for large datasets"
    
    def _estimate_complexity(self, content: str, language: str) -> Dict[str, Any]:
        """Estimate algorithmic complexity of code."""
        loops = self._count_loops(content)
        nested_loops = sum(1 for b in self._identify_bottlenecks(content, language) 
                          if b["type"] == "nested_loop")
        
        complexity = "O(1)"
        if nested_loops > 0:
            complexity = f"O(n^{nested_loops + 1})"
        elif loops > 0:
            complexity = "O(n)"
        
        return {
            "estimated_complexity": complexity,
            "loop_count": loops,
            "nested_loop_count": nested_loops,
            "recommendation": "Consider algorithmic optimization" if nested_loops > 1 else "Complexity is reasonable",
        }
    
    def _calculate_performance_score(self, metrics: Dict, bottlenecks: List) -> float:
        """Calculate overall performance score (0-100)."""
        score = 100.0
        
        # Deduct for nesting depth
        if metrics.get("max_nesting_depth", 0) > 5:
            score -= (metrics["max_nesting_depth"] - 5) * 5
        
        # Deduct for bottlenecks
        for b in bottlenecks:
            if b["severity"] == "high":
                score -= 15
            elif b["severity"] == "medium":
                score -= 8
            elif b["severity"] == "low":
                score -= 3
        
        return max(0, min(100, round(score, 1)))
    
    def _generate_recommendations(
        self, 
        suggestions: List[OptimizationSuggestion],
        metrics: Dict
    ) -> List[str]:
        """Generate performance recommendations."""
        recommendations = []
        
        if metrics.get("max_nesting_depth", 0) > 4:
            recommendations.append(
                "High nesting depth detected - consider extracting nested logic into separate functions"
            )
        
        if metrics.get("loop_count", 0) > 10:
            recommendations.append(
                "Multiple loops detected - look for opportunities to combine or optimize iterations"
            )
        
        high_impact = [s for s in suggestions if s.impact == "high"]
        if high_impact:
            recommendations.append(
                f"Focus on {len(high_impact)} high-impact optimizations for best results"
            )
        
        if not recommendations:
            recommendations.append("Code appears well-optimized. Continue monitoring for regressions.")
        
        return recommendations
    
    def _suggestion_to_dict(self, suggestion: OptimizationSuggestion) -> Dict[str, Any]:
        """Convert suggestion to dictionary."""
        return {
            "category": suggestion.category,
            "title": suggestion.title,
            "description": suggestion.description,
            "line": suggestion.line,
            "original_code": suggestion.original_code,
            "suggested_code": suggestion.suggested_code,
            "impact": suggestion.impact,
            "estimated_improvement": suggestion.estimated_improvement,
        }
    
    def _detect_language(self, file_path: str) -> str:
        """Detect language from file path."""
        ext_map = {
            ".py": "python",
            ".js": "javascript",
            ".ts": "typescript",
            ".java": "java",
            ".go": "go",
            ".rs": "rust",
        }
        
        for ext, lang in ext_map.items():
            if file_path.endswith(ext):
                return lang
        
        return "unknown"
    
    async def process_task(self, task: Dict[str, Any]) -> AgentResponse:
        """Process a performance optimization task."""
        self.logger.info("Processing optimization task", task_id=task.get("id"))
        
        try:
            result = await self.analyze(task)
            
            perf_score = result.get("performance_score", 0)
            high_impact = sum(1 for s in result.get("suggestions", []) if s.get("impact") == "high")
            
            confidence = 0.85
            if perf_score < 50:
                confidence = 0.95
            
            return AgentResponse(
                success=True,
                agent_name=self.config.name,
                task_id=task.get("id", "unknown"),
                result=result,
                confidence=confidence,
                suggestions=result.get("recommendations", []),
            )
            
        except Exception as e:
            self.logger.error("Optimization failed", error=str(e))
            return AgentResponse(
                success=False,
                agent_name=self.config.name,
                task_id=task.get("id", "unknown"),
                error=str(e),
            )
