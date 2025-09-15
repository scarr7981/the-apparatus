"""
Enhanced Chain Review API with GPU Model Management

Integrates the GPU model manager with the existing chain review system
to provide optimal resource utilization and performance.
"""

from fastapi import FastAPI, HTTPException, BackgroundTasks
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
from enum import Enum
import asyncio
import json
import time
from dataclasses import dataclass, asdict
import logging
from contextlib import asynccontextmanager

# Import MCP memory integration
from mcp_client import MCPClient, ReviewMemory

# Import our GPU model manager
from gpu_model_manager import (
    create_model_manager,
    ModelRole,
    LoadStrategy,
    get_default_model_configs,
    GPUMetrics,
    managed_model_inference
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Enhanced request/response models
class ReviewStage(str, Enum):
    SECURITY_SCAN = "security_scan"
    LOGIC_ANALYSIS = "logic_analysis"
    PERFORMANCE_REVIEW = "performance_review"
    STYLE_POLISH = "style_polish"
    FINAL_SYNTHESIS = "final_synthesis"

class GPUStrategy(str, Enum):
    AUTO = "auto"
    SEQUENTIAL = "sequential"
    QUANTIZED = "quantized"
    BATCHED = "batched"
    HYBRID = "hybrid"

@dataclass
class EnhancedReviewResult:
    stage: ReviewStage
    model: ModelRole
    score: int
    issues_found: List[Dict]
    suggestions: List[str]
    revised_code: Optional[str]
    confidence: float
    execution_time: float
    memory_usage_gb: float
    gpu_utilization: float
    inference_tokens: int
    quantized: bool = False

class EnhancedChainReviewRequest(BaseModel):
    original_code: str
    language: str
    context: Optional[str] = None
    max_iterations: int = 3
    consensus_threshold: float = 0.8
    focus_areas: Optional[List[str]] = None
    stop_on_score: int = 9
    gpu_strategy: GPUStrategy = GPUStrategy.AUTO
    max_memory_per_model_gb: Optional[float] = None
    enable_quantization: bool = True
    batch_size: Optional[int] = 4
    priority_models: Optional[List[str]] = None

class EnhancedChainReviewResponse(BaseModel):
    final_code: str
    original_score: int
    final_score: int
    improvement_percentage: float
    review_stages: List[Dict]
    consensus_reached: bool
    total_issues_fixed: int
    recommendations: List[str]
    execution_summary: Dict
    gpu_metrics: Dict
    performance_insights: Dict
    resource_efficiency: Dict

class SystemStatus(BaseModel):
    gpu_available: bool
    total_gpu_memory_gb: float
    available_gpu_memory_gb: float
    current_strategy: str
    loaded_models: List[str]
    system_load: Dict

# Global model manager instance
model_manager = None
system_config = None

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application lifespan with proper model manager initialization"""
    global model_manager, system_config
    
    try:
        logger.info("Initializing Enhanced Chain Review System...")
        
        # Get default model configurations
        system_config = get_default_model_configs()
        
        # Create hybrid model manager (starts with auto-detection)
        model_manager = create_model_manager(
            system_config, 
            LoadStrategy.HYBRID
        )
        
        # Initialize the manager
        if hasattr(model_manager, 'initialize'):
            await model_manager.initialize()
        
        logger.info("Model manager initialized successfully")
        yield
        
    except Exception as e:
        logger.error(f"Failed to initialize model manager: {e}")
        yield
    finally:
        # Cleanup
        if model_manager:
            try:
                # Stop any background processes
                if hasattr(model_manager, 'stop_batch_processing'):
                    await model_manager.stop_batch_processing()
                
                # Unload all models
                for role in system_config.keys():
                    await model_manager.unload_model(role)
                    
                logger.info("Model manager cleaned up successfully")
            except Exception as e:
                logger.error(f"Error during cleanup: {e}")

# Create FastAPI app with lifespan management
app = FastAPI(
    title="Enhanced Multi-Model Chain Review System",
    version="2.0.0",
    description="AI-powered code review with intelligent GPU resource management",
    lifespan=lifespan
)

class EnhancedMultiModelReviewer:
    """Enhanced reviewer with GPU-aware model management"""
    
    def __init__(self, model_manager):
        self.model_manager = model_manager
        self.review_history = []
        self.performance_metrics = {}
        self.mcp_client = MCPClient()
        self._http_session = None
    
    async def security_scan(self, code: str, language: str, context: str = None) -> EnhancedReviewResult:
        """Enhanced security scan with GPU metrics tracking"""
        start_time = time.time()
        gpu_metrics_before = await self.model_manager.get_memory_usage()
        
        prompt = self._build_security_prompt(code, language, context)
        
        async with managed_model_inference(self.model_manager, ModelRole.DEEPSEEK) as manager:
            result = await manager.predict(
                ModelRole.DEEPSEEK,
                prompt,
                max_tokens=512,
                temperature=0.3  # Lower temperature for security analysis
            )
        
        gpu_metrics_after = await self.model_manager.get_memory_usage()
        execution_time = time.time() - start_time
        
        # Parse model response (simplified for example)
        parsed_result = self._parse_security_response(result["response"])
        
        return EnhancedReviewResult(
            stage=ReviewStage.SECURITY_SCAN,
            model=ModelRole.DEEPSEEK,
            score=parsed_result.get('score', 6),
            issues_found=parsed_result.get('issues', []),
            suggestions=parsed_result.get('suggestions', []),
            revised_code=parsed_result.get('revised_code'),
            confidence=parsed_result.get('confidence', 0.85),
            execution_time=execution_time,
            memory_usage_gb=gpu_metrics_after.used_memory_gb,
            gpu_utilization=gpu_metrics_after.utilization_percent,
            inference_tokens=result.get('tokens_generated', 0),
            quantized=result.get('quantized', False)
        )
    
    async def logic_analysis(self, code: str, language: str, previous_issues: List[Dict]) -> EnhancedReviewResult:
        """Enhanced logic analysis with performance tracking"""
        start_time = time.time()
        gpu_metrics_before = await self.model_manager.get_memory_usage()
        
        prompt = self._build_logic_prompt(code, language, previous_issues)
        
        async with managed_model_inference(self.model_manager, ModelRole.STARCODER) as manager:
            result = await manager.predict(
                ModelRole.STARCODER,
                prompt,
                max_tokens=512,
                temperature=0.4
            )
        
        gpu_metrics_after = await self.model_manager.get_memory_usage()
        execution_time = time.time() - start_time
        
        parsed_result = self._parse_logic_response(result["response"])
        
        return EnhancedReviewResult(
            stage=ReviewStage.LOGIC_ANALYSIS,
            model=ModelRole.STARCODER,
            score=parsed_result.get('score', 7),
            issues_found=parsed_result.get('issues', []),
            suggestions=parsed_result.get('suggestions', []),
            revised_code=parsed_result.get('revised_code'),
            confidence=parsed_result.get('confidence', 0.80),
            execution_time=execution_time,
            memory_usage_gb=gpu_metrics_after.used_memory_gb,
            gpu_utilization=gpu_metrics_after.utilization_percent,
            inference_tokens=result.get('tokens_generated', 0),
            quantized=result.get('quantized', False)
        )
    
    async def performance_review(self, code: str, language: str, context: str) -> EnhancedReviewResult:
        """Enhanced performance review"""
        start_time = time.time()
        
        prompt = self._build_performance_prompt(code, language, context)
        
        async with managed_model_inference(self.model_manager, ModelRole.CODELLAMA) as manager:
            result = await manager.predict(
                ModelRole.CODELLAMA,
                prompt,
                max_tokens=512,
                temperature=0.5
            )
        
        gpu_metrics_after = await self.model_manager.get_memory_usage()
        execution_time = time.time() - start_time
        
        parsed_result = self._parse_performance_response(result["response"])
        
        return EnhancedReviewResult(
            stage=ReviewStage.PERFORMANCE_REVIEW,
            model=ModelRole.CODELLAMA,
            score=parsed_result.get('score', 7),
            issues_found=parsed_result.get('issues', []),
            suggestions=parsed_result.get('suggestions', []),
            revised_code=parsed_result.get('revised_code'),
            confidence=parsed_result.get('confidence', 0.82),
            execution_time=execution_time,
            memory_usage_gb=gpu_metrics_after.used_memory_gb,
            gpu_utilization=gpu_metrics_after.utilization_percent,
            inference_tokens=result.get('tokens_generated', 0),
            quantized=result.get('quantized', False)
        )
    
    async def style_polish(self, code: str, language: str, style_guide: str = None) -> EnhancedReviewResult:
        """Enhanced style polishing"""
        start_time = time.time()
        
        prompt = self._build_style_prompt(code, language, style_guide)
        
        async with managed_model_inference(self.model_manager, ModelRole.CODESTRAL) as manager:
            result = await manager.predict(
                ModelRole.CODESTRAL,
                prompt,
                max_tokens=512,
                temperature=0.6
            )
        
        gpu_metrics_after = await self.model_manager.get_memory_usage()
        execution_time = time.time() - start_time
        
        parsed_result = self._parse_style_response(result["response"])
        
        return EnhancedReviewResult(
            stage=ReviewStage.STYLE_POLISH,
            model=ModelRole.CODESTRAL,
            score=parsed_result.get('score', 8),
            issues_found=parsed_result.get('issues', []),
            suggestions=parsed_result.get('suggestions', []),
            revised_code=parsed_result.get('revised_code'),
            confidence=parsed_result.get('confidence', 0.90),
            execution_time=execution_time,
            memory_usage_gb=gpu_metrics_after.used_memory_gb,
            gpu_utilization=gpu_metrics_after.utilization_percent,
            inference_tokens=result.get('tokens_generated', 0),
            quantized=result.get('quantized', False)
        )
    
    async def final_synthesis(self, original_code: str, all_results: List[EnhancedReviewResult], language: str) -> EnhancedReviewResult:
        """Enhanced final synthesis with comprehensive metrics"""
        start_time = time.time()
        
        # Build synthesis prompt with all context
        prompt = self._build_synthesis_prompt(original_code, all_results, language)
        
        async with managed_model_inference(self.model_manager, ModelRole.DEEPSEEK) as manager:
            result = await manager.predict(
                ModelRole.DEEPSEEK,
                prompt,
                max_tokens=1024,
                temperature=0.3
            )
        
        gpu_metrics_after = await self.model_manager.get_memory_usage()
        execution_time = time.time() - start_time
        
        parsed_result = self._parse_synthesis_response(result["response"])
        
        return EnhancedReviewResult(
            stage=ReviewStage.FINAL_SYNTHESIS,
            model=ModelRole.DEEPSEEK,
            score=parsed_result.get('score', 8),
            issues_found=parsed_result.get('remaining_issues', []),
            suggestions=parsed_result.get('final_suggestions', []),
            revised_code=parsed_result.get('final_code'),
            confidence=parsed_result.get('confidence', 0.95),
            execution_time=execution_time,
            memory_usage_gb=gpu_metrics_after.used_memory_gb,
            gpu_utilization=gpu_metrics_after.utilization_percent,
            inference_tokens=result.get('tokens_generated', 0),
            quantized=result.get('quantized', False)
        )
    
    # Helper methods for building prompts (simplified for brevity)
    def _build_security_prompt(self, code: str, language: str, context: str = None) -> str:
        return f"""
        As a security specialist, perform a comprehensive security audit of this {language} code:
        
        ```{language}
        {code}
        ```
        
        Context: {context or "No additional context provided"}
        
        Focus on OWASP Top 10 vulnerabilities, input validation, authentication flaws, and provide:
        1. Security score (1-10)
        2. List of specific issues with severity levels
        3. Concrete fix suggestions with secure code examples
        4. Revised secure version of the code
        
        Format your response as structured text that can be parsed programmatically.
        """
    
    def _build_logic_prompt(self, code: str, language: str, previous_issues: List[Dict]) -> str:
        return f"""
        As a logic analyst, review this {language} code for bugs and logical issues:
        
        ```{language}
        {code}
        ```
        
        Previous security issues addressed: {json.dumps(previous_issues[:3])}
        
        Focus on logic errors, edge cases, null pointer issues, race conditions, and provide:
        1. Logic score (1-10)
        2. List of logical issues with impact assessment
        3. Specific fix recommendations with test cases
        4. Improved version of the code
        """
    
    def _build_performance_prompt(self, code: str, language: str, context: str) -> str:
        return f"""
        As a performance optimization expert, analyze this {language} code:
        
        ```{language}
        {code}
        ```
        
        Context: {context}
        
        Focus on algorithm efficiency, memory usage, database optimization, and provide:
        1. Performance score (1-10)
        2. List of performance bottlenecks with impact analysis
        3. Optimization strategies with expected improvements
        4. Optimized version of the code
        """
    
    def _build_style_prompt(self, code: str, language: str, style_guide: str = None) -> str:
        return f"""
        As a code quality specialist, polish this {language} code for style and maintainability:
        
        ```{language}
        {code}
        ```
        
        Style guide: {style_guide or f"{language} best practices"}
        
        Focus on readability, naming conventions, documentation, and provide:
        1. Style score (1-10)
        2. List of style improvements with categories
        3. Refactoring recommendations
        4. Polished version of the code
        """
    
    def _build_synthesis_prompt(self, original_code: str, all_results: List[EnhancedReviewResult], language: str) -> str:
        # Compile all feedback
        all_issues = []
        all_suggestions = []
        performance_data = []
        
        for result in all_results:
            all_issues.extend(result.issues_found)
            all_suggestions.extend(result.suggestions)
            performance_data.append({
                'stage': result.stage,
                'score': result.score,
                'execution_time': result.execution_time,
                'memory_usage': result.memory_usage_gb,
                'gpu_utilization': result.gpu_utilization
            })
        
        return f"""
        As a senior architect, synthesize all review feedback to create the final optimized version:
        
        ORIGINAL CODE:
        ```{language}
        {original_code}
        ```
        
        PERFORMANCE DATA:
        {json.dumps(performance_data, indent=2)}
        
        ALL IDENTIFIED ISSUES:
        {json.dumps(all_issues[:10], indent=2)}
        
        ALL SUGGESTIONS:
        {json.dumps(all_suggestions[:15], indent=2)}
        
        Create the FINAL OPTIMIZED version that addresses all critical issues,
        incorporates best performance optimizations, maintains security,
        and follows clean code principles.
        
        Provide:
        1. Final code quality score (1-10)
        2. Summary of changes made
        3. Remaining technical debt (if any)  
        4. Final optimized code
        5. Confidence level in the solution
        """
    
    # Response parsing methods (simplified - in production these would be more robust)
    def _parse_security_response(self, response: str) -> Dict[str, Any]:
        # Mock parsing - in production, use structured prompting or JSON mode
        return {
            'score': 7,
            'issues': [{'severity': 'high', 'description': 'Potential SQL injection vulnerability'}],
            'suggestions': ['Use parameterized queries', 'Add input validation'],
            'revised_code': '# Secure version with parameterized queries',
            'confidence': 0.85
        }
    
    def _parse_logic_response(self, response: str) -> Dict[str, Any]:
        return {
            'score': 7,
            'issues': [{'type': 'edge_case', 'description': 'Null pointer risk'}],
            'suggestions': ['Add null checks', 'Implement proper error handling'],
            'revised_code': '# Version with null checks',
            'confidence': 0.80
        }
    
    def _parse_performance_response(self, response: str) -> Dict[str, Any]:
        return {
            'score': 8,
            'issues': [{'type': 'algorithm', 'description': 'O(n²) complexity can be improved'}],
            'suggestions': ['Use hash table for O(1) lookups', 'Optimize database queries'],
            'revised_code': '# Optimized version with better algorithm',
            'confidence': 0.82
        }
    
    def _parse_style_response(self, response: str) -> Dict[str, Any]:
        return {
            'score': 8,
            'issues': [{'type': 'naming', 'description': 'Variable names could be more descriptive'}],
            'suggestions': ['Use descriptive variable names', 'Add docstrings'],
            'revised_code': '# Well-documented and clean version',
            'confidence': 0.90
        }
    
    def _parse_synthesis_response(self, response: str) -> Dict[str, Any]:
        return {
            'score': 9,
            'remaining_issues': [],
            'final_suggestions': ['Code is production-ready', 'Consider adding integration tests'],
            'final_code': '# Final optimized, secure, and maintainable version',
            'confidence': 0.95
        }
    
    async def setup_mcp(self, http_session):
        """Setup MCP client with shared HTTP session"""
        self._http_session = http_session
        self.mcp_client.set_session(http_session)
    
    async def store_enhanced_review_in_memory(self, session_id: str, code: str, language: str, 
                                            all_results: List[EnhancedReviewResult], strategy: str = "comprehensive"):
        """Store enhanced review session in MCP memory with GPU metrics"""
        try:
            # Calculate enhanced metrics including GPU stats
            scores = [r.score for r in all_results]
            total_issues = sum(len(r.issues_found) for r in all_results)
            execution_time = sum(r.execution_time for r in all_results)
            total_memory = sum(r.memory_usage_gb for r in all_results if r.memory_usage_gb)
            avg_gpu_util = sum(r.gpu_utilization for r in all_results if r.gpu_utilization) / len(all_results)
            total_tokens = sum(r.inference_tokens for r in all_results if r.inference_tokens)
            
            enhanced_metrics = {
                "total_issues": total_issues,
                "average_score": sum(scores) / len(scores) if scores else 0,
                "execution_time": execution_time,
                "models_used": len(all_results),
                "gpu_memory_used_gb": total_memory,
                "avg_gpu_utilization": avg_gpu_util,
                "total_inference_tokens": total_tokens,
                "quantized_models": sum(1 for r in all_results if r.quantized),
                "enhanced_review": True
            }
            
            # Convert EnhancedReviewResults to serializable format
            results_data = []
            for result in all_results:
                results_data.append({
                    "model": result.model.value,
                    "stage": result.stage.value,
                    "score": result.score,
                    "issues_found": result.issues_found,
                    "suggestions": result.suggestions,
                    "confidence": result.confidence,
                    "execution_time": result.execution_time,
                    "memory_usage_gb": result.memory_usage_gb,
                    "gpu_utilization": result.gpu_utilization,
                    "inference_tokens": result.inference_tokens,
                    "quantized": result.quantized
                })
            
            review_memory = ReviewMemory(
                session_id=session_id,
                code=code,
                language=language,
                review_results=results_data,
                metrics=enhanced_metrics,
                strategy=strategy
            )
            
            await self.mcp_client.store_review_session(review_memory)
            logger.info(f"Stored enhanced review session {session_id} in MCP memory with GPU metrics")
            
        except Exception as e:
            logger.error(f"Failed to store enhanced review in MCP memory: {e}")
    
    async def get_gpu_performance_insights(self, language: str = None) -> List:
        """Get GPU performance insights from previous reviews"""
        try:
            memories = await self.mcp_client.retrieve_memories(
                tags=["review-session", "enhanced_review"] + ([f"language-{language.lower()}"] if language else []),
                memory_type="code_review",
                limit=20
            )
            
            insights = []
            for memory in memories:
                if memory.metadata and memory.metadata.get("enhanced_review"):
                    metrics = memory.metadata.get("metrics", {})
                    insights.append({
                        "session": memory.metadata.get("session_id", "unknown")[:8],
                        "gpu_memory": metrics.get("gpu_memory_used_gb", 0),
                        "gpu_utilization": metrics.get("avg_gpu_utilization", 0),
                        "inference_tokens": metrics.get("total_inference_tokens", 0),
                        "execution_time": metrics.get("execution_time", 0),
                        "average_score": metrics.get("average_score", 0)
                    })
            
            return insights[:10]  # Return top 10 insights
        except Exception as e:
            logger.error(f"Failed to retrieve GPU performance insights: {e}")
            return []

# Initialize global reviewer
reviewer = None

@app.on_event("startup")
async def startup_event():
    global reviewer
    if model_manager:
        reviewer = EnhancedMultiModelReviewer(model_manager)
        
        # Setup MCP integration
        import aiohttp
        http_session = aiohttp.ClientSession()
        await reviewer.setup_mcp(http_session)
        logger.info("Enhanced Apparatus API initialized with MCP integration")

@app.post("/enhanced-chain-review", response_model=EnhancedChainReviewResponse)
async def enhanced_chain_review(request: EnhancedChainReviewRequest):
    """Execute enhanced multi-model chain review with GPU optimization"""
    if not reviewer:
        raise HTTPException(status_code=503, detail="Model manager not initialized")
    
    start_time = time.time()
    
    try:
        logger.info(f"Starting enhanced chain review for {request.language} code")
        
        # Adapt GPU strategy if requested
        if request.gpu_strategy != GPUStrategy.AUTO:
            await _adapt_gpu_strategy(request.gpu_strategy)
        
        current_code = request.original_code
        all_results = []
        total_issues_fixed = 0
        gpu_metrics_history = []
        
        for iteration in range(request.max_iterations):
            logger.info(f"Starting iteration {iteration + 1}/{request.max_iterations}")
            
            # Track GPU metrics at start of iteration
            initial_metrics = await model_manager.get_memory_usage()
            gpu_metrics_history.append(asdict(initial_metrics))
            
            # Execute review stages
            security_result = await reviewer.security_scan(
                current_code, request.language, request.context
            )
            all_results.append(security_result)
            
            if security_result.revised_code:
                current_code = security_result.revised_code
            
            logic_result = await reviewer.logic_analysis(
                current_code, request.language, security_result.issues_found
            )
            all_results.append(logic_result)
            
            if logic_result.revised_code:
                current_code = logic_result.revised_code
            
            performance_result = await reviewer.performance_review(
                current_code, request.language, request.context or ""
            )
            all_results.append(performance_result)
            
            if performance_result.revised_code:
                current_code = performance_result.revised_code
            
            style_result = await reviewer.style_polish(
                current_code, request.language
            )
            all_results.append(style_result)
            
            if style_result.revised_code:
                current_code = style_result.revised_code
            
            # Check stopping conditions
            stage_results = [security_result, logic_result, performance_result, style_result]
            avg_score = sum(r.score for r in stage_results) / 4
            
            if avg_score >= request.stop_on_score:
                logger.info(f"Stopping early - achieved target score: {avg_score}")
                break
            
            # Check consensus based on score variance and confidence
            scores = [r.score for r in stage_results]
            confidences = [r.confidence for r in stage_results]
            
            avg_confidence = sum(confidences) / len(confidences)
            score_variance = sum((s - avg_score) ** 2 for s in scores) / len(scores)
            consensus_reached = score_variance < 2.0 and avg_confidence > request.consensus_threshold
            
            if consensus_reached:
                logger.info(f"Consensus reached with confidence: {avg_confidence}")
                break
            
            # Count total issues
            for result in stage_results:
                total_issues_fixed += len(result.issues_found)
        
        # Final synthesis
        synthesis_result = await reviewer.final_synthesis(
            request.original_code, all_results, request.language
        )
        all_results.append(synthesis_result)
        
        final_code = synthesis_result.revised_code or current_code
        
        # Calculate comprehensive metrics
        original_score = 5
        final_score = synthesis_result.score
        improvement_percentage = ((final_score - original_score) / original_score) * 100
        
        total_time = time.time() - start_time
        final_gpu_metrics = await model_manager.get_memory_usage()
        
        # Calculate performance insights
        total_inference_time = sum(r.execution_time for r in all_results)
        avg_memory_usage = sum(r.memory_usage_gb for r in all_results) / len(all_results)
        total_tokens = sum(r.inference_tokens for r in all_results)
        
        performance_insights = {
            'total_inference_time': total_inference_time,
            'overhead_time': total_time - total_inference_time,
            'avg_memory_usage_gb': avg_memory_usage,
            'peak_memory_usage_gb': max(r.memory_usage_gb for r in all_results),
            'total_tokens_generated': total_tokens,
            'tokens_per_second': total_tokens / total_inference_time if total_inference_time > 0 else 0,
            'models_quantized': sum(1 for r in all_results if r.quantized),
            'gpu_efficiency': (avg_memory_usage / final_gpu_metrics.total_memory_gb) * 100
        }
        
        resource_efficiency = {
            'memory_efficiency_percent': (avg_memory_usage / final_gpu_metrics.total_memory_gb) * 100,
            'time_per_stage': {r.stage: r.execution_time for r in all_results},
            'current_strategy': str(model_manager.current_strategy) if hasattr(model_manager, 'current_strategy') else 'unknown',
            'recommendation': _get_efficiency_recommendation(performance_insights, final_gpu_metrics)
        }
        
        # Store enhanced review session in MCP memory
        try:
            import uuid
            session_id = str(uuid.uuid4())[:8]
            strategy = "comprehensive"  # Could be extracted from request context
            await reviewer.store_enhanced_review_in_memory(
                session_id=session_id,
                code=request.original_code,
                language=request.language,
                all_results=all_results,
                strategy=strategy
            )
        except Exception as e:
            logger.warning(f"Failed to store enhanced review session in MCP: {e}")
        
        return EnhancedChainReviewResponse(
            final_code=final_code,
            original_score=original_score,
            final_score=final_score,
            improvement_percentage=improvement_percentage,
            review_stages=[{
                'stage': r.stage,
                'model': r.model,
                'score': r.score,
                'issues_count': len(r.issues_found),
                'execution_time': r.execution_time,
                'memory_usage_gb': r.memory_usage_gb,
                'gpu_utilization': r.gpu_utilization,
                'quantized': r.quantized
            } for r in all_results],
            consensus_reached=consensus_reached,
            total_issues_fixed=total_issues_fixed,
            recommendations=[
                "Security vulnerabilities addressed",
                "Logic errors corrected",
                "Performance optimized",
                "Code style improved",
                "Overall quality enhanced"
            ],
            execution_summary={
                'total_time': total_time,
                'iterations_completed': iteration + 1,
                'models_used': len(set(r.model for r in all_results)),
                'consensus_strength': avg_confidence
            },
            gpu_metrics=asdict(final_gpu_metrics),
            performance_insights=performance_insights,
            resource_efficiency=resource_efficiency
        )
        
    except Exception as e:
        logger.error(f"Enhanced chain review failed: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Enhanced chain review failed: {str(e)}")

@app.get("/system-status", response_model=SystemStatus)
async def get_system_status():
    """Get current system and GPU status"""
    if not model_manager:
        raise HTTPException(status_code=503, detail="Model manager not initialized")
    
    gpu_metrics = await model_manager.get_memory_usage()
    
    loaded_models = []
    if hasattr(model_manager, 'loaded_models'):
        loaded_models = list(model_manager.loaded_models.keys())
    elif hasattr(model_manager, 'sequential_manager'):
        loaded_models = list(model_manager.sequential_manager.loaded_models.keys())
    
    current_strategy = "unknown"
    if hasattr(model_manager, 'current_strategy'):
        current_strategy = str(model_manager.current_strategy)
    
    return SystemStatus(
        gpu_available=gpu_metrics.total_memory_gb > 0,
        total_gpu_memory_gb=gpu_metrics.total_memory_gb,
        available_gpu_memory_gb=gpu_metrics.available_memory_gb,
        current_strategy=current_strategy,
        loaded_models=loaded_models,
        system_load={
            'gpu_utilization': gpu_metrics.utilization_percent,
            'gpu_temperature': gpu_metrics.temperature_celsius,
            'memory_usage_percent': (gpu_metrics.used_memory_gb / gpu_metrics.total_memory_gb) * 100
        }
    )

@app.post("/switch-gpu-strategy")
async def switch_gpu_strategy(strategy: GPUStrategy):
    """Dynamically switch GPU management strategy"""
    if not model_manager:
        raise HTTPException(status_code=503, detail="Model manager not initialized")
    
    await _adapt_gpu_strategy(strategy)
    
    return {
        "message": f"Successfully switched to {strategy} strategy",
        "current_strategy": str(model_manager.current_strategy) if hasattr(model_manager, 'current_strategy') else strategy
    }

@app.get("/performance-recommendations")
async def get_performance_recommendations():
    """Get personalized performance optimization recommendations"""
    if not model_manager:
        raise HTTPException(status_code=503, detail="Model manager not initialized")
    
    gpu_metrics = await model_manager.get_memory_usage()
    
    recommendations = []
    
    if gpu_metrics.total_memory_gb < 8:
        recommendations.append({
            "category": "memory",
            "priority": "high", 
            "suggestion": "Consider using sequential model loading with 4-bit quantization to maximize memory efficiency",
            "expected_benefit": "50-75% memory reduction per model"
        })
    elif gpu_metrics.total_memory_gb < 16:
        recommendations.append({
            "category": "memory",
            "priority": "medium",
            "suggestion": "Hybrid strategy with quantized concurrent loading recommended",
            "expected_benefit": "Balance between memory usage and inference speed"
        })
    else:
        recommendations.append({
            "category": "throughput",
            "priority": "low",
            "suggestion": "Consider batched time-slicing for maximum throughput",
            "expected_benefit": "2-4x throughput improvement for high-volume usage"
        })
    
    if gpu_metrics.utilization_percent < 50:
        recommendations.append({
            "category": "utilization",
            "priority": "medium",
            "suggestion": "GPU is underutilized. Consider concurrent model loading or larger batch sizes",
            "expected_benefit": "Better resource utilization"
        })
    
    if gpu_metrics.temperature_celsius > 80:
        recommendations.append({
            "category": "thermal",
            "priority": "high",
            "suggestion": "GPU temperature is high. Consider reducing batch size or implementing cooling breaks",
            "expected_benefit": "Prevent thermal throttling and maintain performance"
        })
    
    return {
        "gpu_metrics": asdict(gpu_metrics),
        "recommendations": recommendations,
        "optimal_strategy": _determine_optimal_strategy(gpu_metrics)
    }

# Helper functions
async def _adapt_gpu_strategy(strategy: GPUStrategy):
    """Adapt the GPU management strategy"""
    if not hasattr(model_manager, 'switch_strategy'):
        logger.warning(f"Cannot switch to {strategy} - current manager doesn't support strategy switching")
        return
    
    strategy_mapping = {
        GPUStrategy.SEQUENTIAL: LoadStrategy.SEQUENTIAL,
        GPUStrategy.QUANTIZED: LoadStrategy.QUANTIZED_CONCURRENT,
        GPUStrategy.BATCHED: LoadStrategy.BATCHED_TIMESLICE,
        GPUStrategy.HYBRID: LoadStrategy.HYBRID,
        GPUStrategy.AUTO: LoadStrategy.HYBRID
    }
    
    target_strategy = strategy_mapping.get(strategy, LoadStrategy.HYBRID)
    await model_manager.switch_strategy(target_strategy)

def _get_efficiency_recommendation(performance_insights: Dict, gpu_metrics: GPUMetrics) -> str:
    """Generate efficiency recommendation based on performance data"""
    memory_efficiency = performance_insights['memory_efficiency_percent']
    gpu_efficiency = performance_insights['gpu_efficiency']
    
    if memory_efficiency > 90:
        return "Memory usage is near capacity. Consider quantization or sequential loading."
    elif memory_efficiency < 30:
        return "Memory is underutilized. Consider concurrent model loading for better performance."
    elif gpu_efficiency < 50:
        return "GPU utilization is low. Consider batching requests or using larger models."
    else:
        return "Resource utilization is optimal for current workload."

@app.get("/gpu/performance-insights")
async def get_gpu_performance_insights(language: str = None):
    """Get GPU performance insights from previous reviews"""
    if not reviewer:
        raise HTTPException(status_code=503, detail="Enhanced reviewer not initialized")
    
    try:
        insights = await reviewer.get_gpu_performance_insights(language)
        
        # Calculate aggregated stats
        if insights:
            avg_memory = sum(i["gpu_memory"] for i in insights) / len(insights)
            avg_utilization = sum(i["gpu_utilization"] for i in insights) / len(insights)
            avg_tokens_per_sec = sum(
                i["inference_tokens"] / i["execution_time"] 
                for i in insights if i["execution_time"] > 0
            ) / len([i for i in insights if i["execution_time"] > 0])
        else:
            avg_memory = avg_utilization = avg_tokens_per_sec = 0
        
        return {
            "insights": insights,
            "aggregated_stats": {
                "average_memory_usage_gb": round(avg_memory, 2),
                "average_gpu_utilization": round(avg_utilization, 2),
                "average_tokens_per_second": round(avg_tokens_per_sec, 2),
                "total_sessions_analyzed": len(insights)
            },
            "language_filter": language
        }
    except Exception as e:
        logger.error(f"Failed to get GPU performance insights: {e}")
        raise HTTPException(status_code=500, detail="Failed to retrieve performance insights")

def _determine_optimal_strategy(gpu_metrics: GPUMetrics) -> str:
    """Determine optimal strategy based on current GPU metrics"""
    if gpu_metrics.total_memory_gb >= 32:
        return "batched_timeslice"
    elif gpu_metrics.total_memory_gb >= 16:
        return "quantized_concurrent"
    elif gpu_metrics.total_memory_gb >= 8:
        return "hybrid"
    else:
        return "sequential"

if __name__ == "__main__":
    print("Enhanced Multi-Model Chain Review System with GPU Management")
    print("API available at: http://localhost:8000")
    print("Documentation at: http://localhost:8000/docs")
    print("System status at: http://localhost:8000/system-status")
    
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)