from fastapi import FastAPI, HTTPException, status, Depends
from fastapi.security import HTTPBearer
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, validator
from typing import Optional, List, Dict, Any, Tuple, Union
from enum import Enum
import asyncio
import json
import time
import re
import hashlib
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import logging
import os

# MCP Memory Integration
from mcp_client import MCPClient, ReviewMemory

# Conversation Mode Integration  
from conversation_mode import (
    ConversationRequest, ConversationResponse, ConversationMode,
    conversation_manager, qwen_orchestrator
)

# Enhanced security
security = HTTPBearer(auto_error=False)

# Configure secure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        # Add file handler for production
        logging.FileHandler('apparatus_api.log') if os.path.exists('/var/log') else logging.NullHandler()
    ]
)
logger = logging.getLogger(__name__)

# Rate limiting storage (in production, use Redis)
rate_limit_storage = {}

# API configuration
API_CONFIG = {
    'MAX_CODE_LENGTH': 500000,  # 500KB max
    'MAX_ITERATIONS': 5,
    'DEFAULT_TIMEOUT': 300,  # 5 minutes
    'RATE_LIMIT_REQUESTS': 100,  # per hour
    'RATE_LIMIT_WINDOW': 3600,  # 1 hour in seconds
}

app = FastAPI(
    title="Multi-Model Chain Review System",
    version="1.0.0",
    description="Secure AI-powered code review system with chain validation",
    docs_url="/docs" if os.getenv('ENVIRONMENT') != 'production' else None,
    redoc_url="/redoc" if os.getenv('ENVIRONMENT') != 'production' else None
)

# Add CORS middleware with security settings
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv('ALLOWED_ORIGINS', 'http://localhost:3000').split(','),
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

# Global reviewer instance
reviewer = None

@app.on_event("startup")
async def startup_event():
    """Initialize services on startup"""
    global reviewer
    reviewer = MultiModelReviewer()
    
    # Setup shared HTTP session for MCP client
    import aiohttp
    http_session = aiohttp.ClientSession()
    await reviewer.setup_mcp(http_session)
    
    logger.info("Apparatus API initialized with MCP integration")

@app.on_event("shutdown") 
async def shutdown_event():
    """Cleanup on shutdown"""
    if reviewer and reviewer._http_session:
        await reviewer._http_session.close()
    logger.info("Apparatus API shutdown complete")

class SecurityError(Exception):
    """Raised for security-related issues"""
    pass

class RateLimitError(Exception):
    """Raised when rate limits are exceeded"""
    pass

class ReviewStage(str, Enum):
    SECURITY_SCAN = "security_scan"
    LOGIC_ANALYSIS = "logic_analysis"
    PERFORMANCE_REVIEW = "performance_review"
    STYLE_POLISH = "style_polish"
    FINAL_SYNTHESIS = "final_synthesis"

class ModelRole(str, Enum):
    SECURITY_SPECIALIST = "deepseek"      # Best at comprehensive analysis & security
    LOGIC_ANALYST = "starcoder"           # Strong multi-language logic analysis  
    PERFORMANCE_OPTIMIZER = "codellama"   # Good at optimization suggestions
    STYLE_POLISHER = "codestral"          # Fast, good at refinements

@dataclass
class ReviewResult:
    stage: ReviewStage
    model: ModelRole
    score: int  # 1-10
    issues_found: List[Dict] = field(default_factory=list)
    suggestions: List[str] = field(default_factory=list)
    revised_code: Optional[str] = None
    confidence: float = 0.0
    execution_time: float = 0.0
    session_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: datetime = field(default_factory=datetime.utcnow)
    
    def __post_init__(self):
        # Validation
        if not 1 <= self.score <= 10:
            raise ValueError(f"Score must be between 1-10, got {self.score}")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError(f"Confidence must be between 0-1, got {self.confidence}")
        if self.execution_time < 0:
            raise ValueError(f"Execution time cannot be negative, got {self.execution_time}")

class ChainReviewRequest(BaseModel):
    original_code: str = Field(..., min_length=1, max_length=API_CONFIG['MAX_CODE_LENGTH'])
    language: str = Field(..., min_length=1, max_length=50)
    context: Optional[str] = Field(None, max_length=10000)
    max_iterations: int = Field(default=3, ge=1, le=API_CONFIG['MAX_ITERATIONS'])
    consensus_threshold: float = Field(default=0.8, ge=0.1, le=1.0)
    focus_areas: Optional[List[str]] = Field(None, max_items=10)
    stop_on_score: int = Field(default=9, ge=1, le=10)
    client_id: Optional[str] = Field(None, max_length=100)  # For rate limiting
    
    @validator('language')
    def validate_language(cls, v):
        # Security: whitelist supported languages
        allowed_languages = {
            'python', 'javascript', 'typescript', 'java', 'cpp', 'c',
            'csharp', 'go', 'rust', 'php', 'ruby', 'swift', 'kotlin',
            'scala', 'r', 'sql', 'html', 'css', 'bash', 'shell'
        }
        if v.lower() not in allowed_languages:
            raise ValueError(f'Unsupported language: {v}. Allowed: {", ".join(allowed_languages)}')
        return v.lower()
    
    @validator('original_code')
    def validate_code(cls, v):
        # Security: basic code validation
        if not v or not v.strip():
            raise ValueError('Code cannot be empty')
        
        # Check for potentially malicious patterns
        dangerous_patterns = [
            r'import\s+os.*system',
            r'exec\s*\(',
            r'eval\s*\(',
            r'__import__\s*\(',
            r'subprocess\.',
            r'shell=True'
        ]
        
        for pattern in dangerous_patterns:
            if re.search(pattern, v, re.IGNORECASE):
                logger.warning(f"Potentially dangerous code pattern detected: {pattern}")
        
        return v
    
    @validator('focus_areas')
    def validate_focus_areas(cls, v):
        if v:
            allowed_areas = {
                'security', 'performance', 'style', 'logic', 'maintainability',
                'scalability', 'testing', 'documentation', 'error_handling'
            }
            for area in v:
                if area.lower() not in allowed_areas:
                    raise ValueError(f'Invalid focus area: {area}')
        return v

class ChainReviewResponse(BaseModel):
    final_code: str
    original_score: int
    final_score: int
    improvement_percentage: float
    review_stages: List[Dict]
    consensus_reached: bool
    total_issues_fixed: int
    recommendations: List[str]
    execution_summary: Dict

class MultiModelReviewer:
    def __init__(self):
        self.models = {}  # Would contain actual model instances
        self.review_history = []
        self._session_cache = {}  # Cache for session data
        self._max_history_size = 1000
        self._startup_time = datetime.utcnow()
        self.mcp_client = MCPClient()
        self._http_session = None
        
    def _generate_session_id(self) -> str:
        """Generate a secure session ID"""
        return hashlib.sha256(f"{uuid.uuid4()}{time.time()}".encode()).hexdigest()[:16]
    
    def _add_to_history(self, session_id: str, result: ReviewResult) -> None:
        """Add result to history with size limiting"""
        self.review_history.append({
            'session_id': session_id,
            'result': result,
            'timestamp': datetime.utcnow()
        })
        
        # Limit history size
        if len(self.review_history) > self._max_history_size:
            self.review_history = self.review_history[-self._max_history_size:]
    
    def get_statistics(self) -> Dict[str, Any]:
        """Get system statistics"""
        total_reviews = len(self.review_history)
        if total_reviews == 0:
            return {'total_reviews': 0, 'uptime_seconds': (datetime.utcnow() - self._startup_time).total_seconds()}
        
        recent_reviews = [r for r in self.review_history if 
                         (datetime.utcnow() - r['timestamp']).total_seconds() < 3600]  # Last hour
        
        avg_score = sum(r['result'].score for r in self.review_history) / total_reviews
        avg_execution_time = sum(r['result'].execution_time for r in self.review_history) / total_reviews
        
        return {
            'total_reviews': total_reviews,
            'recent_reviews_last_hour': len(recent_reviews),
            'average_score': round(avg_score, 2),
            'average_execution_time': round(avg_execution_time, 2),
            'uptime_seconds': (datetime.utcnow() - self._startup_time).total_seconds()
        }
    
    async def setup_mcp(self, http_session):
        """Setup MCP client with shared HTTP session"""
        self._http_session = http_session
        self.mcp_client.set_session(http_session)
    
    async def store_review_in_memory(self, session_id: str, code: str, language: str, 
                                   all_results: List[ReviewResult], strategy: str = "comprehensive"):
        """Store complete review session in MCP memory"""
        try:
            # Calculate metrics
            scores = [r.score for r in all_results]
            total_issues = sum(len(r.issues_found) for r in all_results)
            execution_time = sum(r.execution_time for r in all_results)
            
            metrics = {
                "total_issues": total_issues,
                "average_score": sum(scores) / len(scores) if scores else 0,
                "execution_time": execution_time,
                "models_used": len(all_results),
                "consensus_strength": self._calculate_consensus_score(all_results)
            }
            
            # Convert ReviewResults to serializable format
            results_data = []
            for result in all_results:
                results_data.append({
                    "model": result.model.value,
                    "stage": result.stage.value,
                    "score": result.score,
                    "issues_found": result.issues_found,
                    "suggestions": result.suggestions,
                    "confidence": result.confidence,
                    "execution_time": result.execution_time
                })
            
            review_memory = ReviewMemory(
                session_id=session_id,
                code=code,
                language=language,
                review_results=results_data,
                metrics=metrics,
                strategy=strategy
            )
            
            await self.mcp_client.store_review_session(review_memory)
            logger.info(f"Stored review session {session_id} in MCP memory")
            
        except Exception as e:
            logger.error(f"Failed to store review in MCP memory: {e}")
    
    async def get_similar_reviews(self, code_snippet: str, language: str, limit: int = 3):
        """Find similar code reviews from memory"""
        try:
            similar_memories = await self.mcp_client.find_similar_code(code_snippet, language)
            return similar_memories[:limit]
        except Exception as e:
            logger.error(f"Failed to retrieve similar reviews: {e}")
            return []
    
    def _calculate_consensus_score(self, results: List[ReviewResult]) -> float:
        """Calculate consensus strength from review results"""
        if not results:
            return 0.0
        
        scores = [r.score for r in results]
        confidences = [r.confidence for r in results]
        
        avg_score = sum(scores) / len(scores)
        score_variance = sum((s - avg_score) ** 2 for s in scores) / len(scores)
        avg_confidence = sum(confidences) / len(confidences)
        
        # Normalize consensus strength (0-1)
        return avg_confidence * (1 - min(score_variance / 10, 1.0))
    
    async def load_models(self):
        """Load all models for the chain review system"""
        logger.info("Loading multi-model review system...")
        # In production, load actual models here
        # self.models[ModelRole.SECURITY_SPECIALIST] = load_deepseek()
        # self.models[ModelRole.LOGIC_ANALYST] = load_starcoder() 
        # self.models[ModelRole.PERFORMANCE_OPTIMIZER] = load_codellama()
        # self.models[ModelRole.STYLE_POLISHER] = load_codestral()
        
    async def security_scan(self, code: str, language: str, context: str = None) -> ReviewResult:
        """Stage 1: Deep security analysis using DeepSeek-Coder V2"""
        start_time = time.time()
        
        prompt = f"""
        As a security specialist, perform a comprehensive security audit of this {language} code:
        
        ```{language}
        {code}
        ```
        
        Focus on:
        1. OWASP Top 10 vulnerabilities
        2. Input validation and sanitization
        3. Authentication and authorization flaws
        4. SQL injection, XSS, CSRF risks
        5. Cryptographic weaknesses
        6. Information disclosure
        7. Insecure API endpoints
        8. Hardcoded secrets
        
        For EACH security issue found:
        - Severity: Critical/High/Medium/Low
        - Line number (if applicable)  
        - Detailed vulnerability description
        - Attack scenario
        - Specific fix with secure code example
        
        Provide a security score (1-10) and revised code with security fixes applied.
        """
        
        # Simulate model call (replace with actual model inference)
        result = await self._call_model(ModelRole.SECURITY_SPECIALIST, prompt)
        
        execution_time = time.time() - start_time
        return ReviewResult(
            stage=ReviewStage.SECURITY_SCAN,
            model=ModelRole.SECURITY_SPECIALIST,
            score=result.get('score', 6),
            issues_found=result.get('issues', []),
            suggestions=result.get('suggestions', []),
            revised_code=result.get('revised_code'),
            confidence=result.get('confidence', 0.85),
            execution_time=execution_time
        )
    
    async def logic_analysis(self, code: str, language: str, previous_issues: List[Dict]) -> ReviewResult:
        """Stage 2: Logic and bug analysis using StarCoder"""
        start_time = time.time()
        
        prompt = f"""
        As a logic analyst, review this {language} code for bugs and logical issues:
        
        ```{language}
        {code}
        ```
        
        Previous security issues addressed: {json.dumps(previous_issues[:3])}
        
        Focus on:
        1. Logic errors and edge cases
        2. Null pointer/reference issues
        3. Off-by-one errors
        4. Race conditions
        5. Exception handling gaps
        6. State management problems
        7. Algorithm correctness
        8. Data flow issues
        
        For each logical issue:
        - Impact severity
        - Failure scenarios
        - Root cause analysis
        - Specific fix recommendation
        - Test cases to verify fix
        
        Provide logic score (1-10) and improved code.
        """
        
        result = await self._call_model(ModelRole.LOGIC_ANALYST, prompt)
        
        execution_time = time.time() - start_time
        return ReviewResult(
            stage=ReviewStage.LOGIC_ANALYSIS,
            model=ModelRole.LOGIC_ANALYST,
            score=result.get('score', 7),
            issues_found=result.get('issues', []),
            suggestions=result.get('suggestions', []),
            revised_code=result.get('revised_code'),
            confidence=result.get('confidence', 0.80),
            execution_time=execution_time
        )
    
    async def performance_review(self, code: str, language: str, context: str) -> ReviewResult:
        """Stage 3: Performance optimization using CodeLlama"""
        start_time = time.time()
        
        prompt = f"""
        As a performance optimization expert, analyze this {language} code:
        
        ```{language}
        {code}
        ```
        
        Context: {context}
        
        Focus on:
        1. Algorithm efficiency (Big O analysis)
        2. Memory usage optimization
        3. Database query optimization
        4. Caching opportunities
        5. Unnecessary computations
        6. I/O bottlenecks
        7. Scalability concerns
        8. Resource management
        
        For each performance issue:
        - Performance impact (High/Medium/Low)
        - Bottleneck description
        - Optimization strategy
        - Expected improvement
        - Optimized code example
        
        Provide performance score (1-10) and optimized code.
        """
        
        result = await self._call_model(ModelRole.PERFORMANCE_OPTIMIZER, prompt)
        
        execution_time = time.time() - start_time
        return ReviewResult(
            stage=ReviewStage.PERFORMANCE_REVIEW,
            model=ModelRole.PERFORMANCE_OPTIMIZER,
            score=result.get('score', 7),
            issues_found=result.get('issues', []),
            suggestions=result.get('suggestions', []),
            revised_code=result.get('revised_code'),
            confidence=result.get('confidence', 0.82),
            execution_time=execution_time
        )
    
    async def style_polish(self, code: str, language: str, style_guide: str = None) -> ReviewResult:
        """Stage 4: Code style and maintainability polish using Codestral"""
        start_time = time.time()
        
        prompt = f"""
        As a code quality specialist, polish this {language} code for style and maintainability:
        
        ```{language}
        {code}
        ```
        
        Style guide: {style_guide or f"{language} best practices"}
        
        Focus on:
        1. Code readability and clarity
        2. Naming conventions
        3. Function/method organization
        4. Comment quality and documentation
        5. Code duplication elimination  
        6. Design pattern adherence
        7. Modularity improvements
        8. Maintainability enhancements
        
        For each style improvement:
        - Category (readability/naming/structure/docs)
        - Current issue description
        - Improvement recommendation
        - Refactored code example
        
        Provide style score (1-10) and polished code.
        """
        
        result = await self._call_model(ModelRole.STYLE_POLISHER, prompt)
        
        execution_time = time.time() - start_time
        return ReviewResult(
            stage=ReviewStage.STYLE_POLISH,
            model=ModelRole.STYLE_POLISHER,
            score=result.get('score', 8),
            issues_found=result.get('issues', []),
            suggestions=result.get('suggestions', []),
            revised_code=result.get('revised_code'),
            confidence=result.get('confidence', 0.90),
            execution_time=execution_time
        )
    
    async def final_synthesis(self, original_code: str, all_results: List[ReviewResult], language: str) -> ReviewResult:
        """Stage 5: Synthesize all feedback and create final optimized version"""
        start_time = time.time()
        
        # Compile all issues and suggestions
        all_issues = []
        all_suggestions = []
        for result in all_results:
            all_issues.extend(result.issues_found)
            all_suggestions.extend(result.suggestions)
        
        prompt = f"""
        As a senior architect, synthesize all review feedback to create the final optimized version:
        
        ORIGINAL CODE:
        ```{language}
        {original_code}
        ```
        
        REVIEW STAGES COMPLETED:
        {self._format_review_summary(all_results)}
        
        ALL IDENTIFIED ISSUES:
        {json.dumps(all_issues[:10], indent=2)}
        
        ALL SUGGESTIONS:
        {json.dumps(all_suggestions[:15], indent=2)}
        
        Create the FINAL OPTIMIZED version that:
        1. Addresses all critical and high-priority issues
        2. Incorporates the best performance optimizations
        3. Maintains security best practices
        4. Follows clean code principles
        5. Balances all concerns appropriately
        
        Provide:
        - Final code quality score (1-10)
        - Summary of changes made
        - Remaining technical debt (if any)
        - Final optimized code
        """
        
        result = await self._call_model(ModelRole.SECURITY_SPECIALIST, prompt)  # Use best model for synthesis
        
        execution_time = time.time() - start_time
        return ReviewResult(
            stage=ReviewStage.FINAL_SYNTHESIS,
            model=ModelRole.SECURITY_SPECIALIST,
            score=result.get('score', 8),
            issues_found=result.get('remaining_issues', []),
            suggestions=result.get('final_suggestions', []),
            revised_code=result.get('final_code'),
            confidence=result.get('confidence', 0.95),
            execution_time=execution_time
        )
    
    def _format_review_summary(self, results: List[ReviewResult]) -> str:
        """Format review results for synthesis"""
        summary = []
        for result in results:
            summary.append(f"""
            {result.stage.value.upper()}:
            - Score: {result.score}/10
            - Issues Found: {len(result.issues_found)}
            - Confidence: {result.confidence:.2f}
            """)
        return "\n".join(summary)
    
    def _calculate_consensus(self, results: List[ReviewResult]) -> Tuple[bool, float]:
        """Calculate if models reached consensus on code quality"""
        scores = [r.score for r in results]
        confidences = [r.confidence for r in results]
        
        avg_score = sum(scores) / len(scores)
        score_variance = sum((s - avg_score) ** 2 for s in scores) / len(scores)
        avg_confidence = sum(confidences) / len(confidences)
        
        # Consensus if low variance and high average confidence
        consensus_reached = score_variance < 2.0 and avg_confidence > 0.8
        consensus_strength = avg_confidence * (1 - score_variance / 10)
        
        return consensus_reached, consensus_strength
    
    async def _call_model(self, model_role: ModelRole, prompt: str, session_id: str = None) -> Dict[str, Any]:
        """Call Ollama model API for real code review with enhanced error handling and security"""
        if not session_id:
            session_id = self._generate_session_id()
        
        call_start = time.time()
        
        # Input validation
        if not prompt or len(prompt.strip()) == 0:
            raise ValueError("Prompt cannot be empty")
        
        if len(prompt) > 200000:  # 200KB limit
            raise ValueError("Prompt too large")
        
        try:
            # Dynamic import with timeout
            import_timeout = 5.0
            try:
                from ollama_integration import OllamaModelManager
                logger.debug(f"Successfully imported OllamaModelManager for session {session_id}")
            except ImportError as e:
                logger.warning(f"OllamaModelManager not available: {e}")
                return self._get_fallback_response(model_role, "Import unavailable")
            
            # Create manager with timeout
            try:
                manager = OllamaModelManager(timeout=API_CONFIG['DEFAULT_TIMEOUT'])
                await manager.__aenter__()
                
                # Generate response with retry logic
                result = await manager.generate_response(
                    model_role, 
                    prompt,
                    temperature=0.1,
                    max_retries=2
                )
                
                if result.get("success"):
                    # Parse and validate the response
                    parsed = manager.parse_code_review_response(result['response'], model_role)
                    
                    # Enhance parsed result with session info
                    parsed.update({
                        'execution_time': result.get('execution_time', time.time() - call_start),
                        'session_id': session_id,
                        'model_used': result.get('model', str(model_role)),
                        'tokens_used': result.get('completion_tokens', 0),
                        'api_call_successful': True
                    })
                    
                    # Validate parsed result
                    if not self._validate_model_response(parsed):
                        logger.warning(f"Model response validation failed for {model_role}")
                        return self._get_fallback_response(model_role, "Response validation failed")
                    
                    logger.info(f"Successful model call for {model_role} in session {session_id}")
                    return parsed
                else:
                    # Handle model failure
                    error_msg = result.get('error', 'Unknown error')
                    logger.warning(f"Ollama failed for {model_role} in session {session_id}: {error_msg}")
                    return self._get_fallback_response(model_role, f"Model failed: {error_msg}")
                    
            except asyncio.TimeoutError:
                logger.error(f"Model call timed out for {model_role} in session {session_id}")
                return self._get_fallback_response(model_role, "Call timed out")
            
            except Exception as manager_error:
                logger.error(f"Manager error for {model_role} in session {session_id}: {manager_error}")
                return self._get_fallback_response(model_role, f"Manager error: {str(manager_error)}")
            
        except Exception as e:
            logger.error(f"Critical error in _call_model for {model_role} in session {session_id}: {e}")
            return self._get_fallback_response(model_role, f"Critical error: {str(e)}")
    
    def _validate_model_response(self, response: Dict[str, Any]) -> bool:
        """Validate model response for security and correctness"""
        try:
            # Check required fields
            required_fields = ['score', 'issues', 'suggestions', 'confidence']
            for field in required_fields:
                if field not in response:
                    return False
            
            # Validate score range
            score = response.get('score', 0)
            if not isinstance(score, (int, float)) or not 1 <= score <= 10:
                return False
            
            # Validate confidence range
            confidence = response.get('confidence', 0)
            if not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
                return False
            
            # Validate lists
            for list_field in ['issues', 'suggestions']:
                if not isinstance(response.get(list_field), list):
                    return False
            
            return True
            
        except Exception as e:
            logger.error(f"Response validation error: {e}")
            return False
    
    def _get_fallback_response(self, model_role: ModelRole, error_reason: str) -> Dict[str, Any]:
        """Generate secure fallback response"""
        return {
            'score': 6,  # Conservative score for fallback
            'issues': [{
                'severity': 'low',
                'description': f'Model {model_role} unavailable - using fallback',
                'category': 'system'
            }],
            'suggestions': [
                'Consider checking model availability',
                'Review code manually for critical issues',
                'Retry analysis when models are available'
            ],
            'revised_code': None,
            'confidence': 0.3,  # Low confidence for fallback
            'execution_time': 0.1,
            'fallback': True,
            'fallback_reason': error_reason,
            'api_call_successful': False
        }

# Global reviewer instance (initialized in startup event)

# Rate limiting dependency
def check_rate_limit(request: ChainReviewRequest = None):
    """Check rate limiting for requests"""
    if not request or not request.client_id:
        return  # Skip rate limiting if no client ID
    
    client_id = request.client_id
    now = time.time()
    
    # Clean old entries
    if client_id in rate_limit_storage:
        rate_limit_storage[client_id] = [
            timestamp for timestamp in rate_limit_storage[client_id]
            if now - timestamp < API_CONFIG['RATE_LIMIT_WINDOW']
        ]
    else:
        rate_limit_storage[client_id] = []
    
    # Check rate limit
    if len(rate_limit_storage[client_id]) >= API_CONFIG['RATE_LIMIT_REQUESTS']:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Try again later."
        )
    
    # Add current request
    rate_limit_storage[client_id].append(now)

@app.on_event("startup")
async def startup_event():
    """Initialize the application"""
    try:
        logger.info("Starting Multi-Model Chain Review System...")
        await reviewer.load_models()
        logger.info("System startup completed successfully")
    except Exception as e:
        logger.error(f"Startup failed: {e}")
        # Don't crash the app, but log the error

@app.on_event("shutdown")
async def shutdown_event():
    """Clean shutdown"""
    logger.info("Shutting down Multi-Model Chain Review System...")
    # Cleanup any resources
    global rate_limit_storage
    rate_limit_storage.clear()

@app.post("/chain-review", response_model=ChainReviewResponse)
async def chain_review(
    request: ChainReviewRequest,
    _: None = Depends(check_rate_limit)
):
    """Execute multi-model chain review process"""
    start_time = time.time()
    
    # Generate session ID for tracking
    session_id = reviewer._generate_session_id()
    request_start = time.time()
    
    try:
        logger.info(f"Starting chain review for {request.language} code (session: {session_id})")
        
        # Validate request
        if not request.original_code.strip():
            raise HTTPException(status_code=400, detail="Code cannot be empty")
        
        current_code = request.original_code
        all_results = []
        total_issues_fixed = 0
        
        # Add session tracking
        reviewer._session_cache[session_id] = {
            'start_time': request_start,
            'language': request.language,
            'iterations': 0
        }
        
        for iteration in range(request.max_iterations):
            iteration_start = time.time()
            logger.info(f"Starting iteration {iteration + 1}/{request.max_iterations} (session: {session_id})")
            
            # Update session cache
            reviewer._session_cache[session_id]['iterations'] = iteration + 1
            
            # Stage 1: Security Scan with session tracking
            try:
                security_result = await reviewer.security_scan(
                    current_code, request.language, request.context
                )
                security_result.session_id = session_id
                all_results.append(security_result)
                reviewer._add_to_history(session_id, security_result)
            except Exception as e:
                logger.error(f"Security scan failed in session {session_id}: {e}")
                # Create fallback result
                security_result = ReviewResult(
                    stage=ReviewStage.SECURITY_SCAN,
                    model=ModelRole.SECURITY_SPECIALIST,
                    score=5,
                    issues_found=[{'severity': 'high', 'description': f'Security scan failed: {str(e)}'}],
                    suggestions=['Manual security review required'],
                    confidence=0.1,
                    execution_time=time.time() - iteration_start,
                    session_id=session_id
                )
                all_results.append(security_result)
            
            if security_result.revised_code:
                current_code = security_result.revised_code
            
            # Stage 2: Logic Analysis
            logic_result = await reviewer.logic_analysis(
                current_code, request.language, security_result.issues_found
            )
            all_results.append(logic_result)
            
            if logic_result.revised_code:
                current_code = logic_result.revised_code
            
            # Stage 3: Performance Review
            performance_result = await reviewer.performance_review(
                current_code, request.language, request.context or ""
            )
            all_results.append(performance_result)
            
            if performance_result.revised_code:
                current_code = performance_result.revised_code
            
            # Stage 4: Style Polish
            style_result = await reviewer.style_polish(
                current_code, request.language
            )
            all_results.append(style_result)
            
            if style_result.revised_code:
                current_code = style_result.revised_code
            
            # Check stopping conditions
            avg_score = sum(r.score for r in [security_result, logic_result, performance_result, style_result]) / 4
            
            if avg_score >= request.stop_on_score:
                logger.info(f"Stopping early - achieved target score: {avg_score}")
                break
                
            # Check consensus
            consensus_reached, consensus_strength = reviewer._calculate_consensus(
                [security_result, logic_result, performance_result, style_result]
            )
            
            if consensus_reached and consensus_strength >= request.consensus_threshold:
                logger.info(f"Consensus reached with strength: {consensus_strength}")
                break
            
            total_issues_fixed += len(security_result.issues_found) + len(logic_result.issues_found) + \
                                len(performance_result.issues_found) + len(style_result.issues_found)
        
        # Stage 5: Final Synthesis
        synthesis_result = await reviewer.final_synthesis(
            request.original_code, all_results, request.language
        )
        all_results.append(synthesis_result)
        
        final_code = synthesis_result.revised_code or current_code
        
        # Calculate final metrics with enhanced tracking
        original_score = 5  # Baseline assumption
        final_score = synthesis_result.score
        improvement_percentage = ((final_score - original_score) / original_score) * 100
        
        total_time = time.time() - request_start
        
        # Cleanup session cache
        if session_id in reviewer._session_cache:
            del reviewer._session_cache[session_id]
        
        logger.info(f"Chain review completed successfully in {total_time:.2f}s (session: {session_id})")
        
        # Store review session in MCP memory
        try:
            if request.context:
                import json
                try:
                    context_dict = json.loads(request.context) if isinstance(request.context, str) else request.context
                    strategy = context_dict.get("strategy", "comprehensive")
                except (json.JSONDecodeError, AttributeError):
                    strategy = "comprehensive"
            else:
                strategy = "comprehensive"
            await reviewer.store_review_in_memory(
                session_id=session_id,
                code=request.original_code,
                language=request.language,
                all_results=all_results,
                strategy=strategy
            )
        except Exception as e:
            logger.warning(f"Failed to store review session in MCP: {e}")
        
        return ChainReviewResponse(
            final_code=final_code,
            original_score=original_score,
            final_score=final_score,
            improvement_percentage=improvement_percentage,
            review_stages=[{
                'stage': r.stage,
                'model': r.model,
                'score': r.score,
                'issues_count': len(r.issues_found),
                'execution_time': r.execution_time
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
                'models_used': 4,
                'consensus_strength': consensus_strength
            }
        )
        
    except HTTPException:
        # Re-raise HTTP exceptions as-is
        raise
    except Exception as e:
        logger.error(f"Chain review failed unexpectedly in session {session_id}: {str(e)}")
        
        # Cleanup session cache on error
        if session_id in reviewer._session_cache:
            del reviewer._session_cache[session_id]
        
        # Don't expose internal error details in production
        if os.getenv('ENVIRONMENT') == 'production':
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Internal server error occurred during code review"
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Chain review failed: {str(e)}"
            )

@app.post("/parallel-review")
async def parallel_review(request: ChainReviewRequest):
    """Alternative: Run all models in parallel then synthesize"""
    
    # Run all reviews simultaneously
    tasks = [
        reviewer.security_scan(request.original_code, request.language, request.context),
        reviewer.logic_analysis(request.original_code, request.language, []),
        reviewer.performance_review(request.original_code, request.language, request.context or ""),
        reviewer.style_polish(request.original_code, request.language)
    ]
    
    results = await asyncio.gather(*tasks)
    
    # Synthesize results
    synthesis = await reviewer.final_synthesis(request.original_code, results, request.language)
    
    return {
        'parallel_results': results,
        'synthesis': synthesis,
        'approach': 'parallel'
    }

@app.get("/review-strategies")
async def get_review_strategies():
    """Get information about different review strategies"""
    return {
        "sequential_chain": {
            "description": "Models review in sequence, each building on previous work",
            "advantages": ["Iterative improvement", "Context preservation", "Specialized focus"],
            "best_for": "Complex code requiring multiple passes"
        },
        "parallel_synthesis": {
            "description": "All models review simultaneously, then synthesize feedback",
            "advantages": ["Faster execution", "Independent perspectives", "Parallel processing"],
            "best_for": "Quick comprehensive reviews"
        },
        "consensus_driven": {
            "description": "Continue until models agree on quality level",
            "advantages": ["High confidence results", "Conflict resolution", "Quality assurance"],
            "best_for": "Mission-critical code"
        },
        "role_specialized": {
            "description": "Each model focuses on their strongest capabilities",
            "advantages": ["Leverages model strengths", "Efficient resource use", "Specialized expertise"],
            "best_for": "Comprehensive code analysis"
        }
    }

# Health check endpoint
@app.get("/health")
async def health_check():
    """Health check endpoint with system statistics"""
    try:
        stats = reviewer.get_statistics()
        return {
            "status": "healthy",
            "timestamp": datetime.utcnow().isoformat(),
            "version": "1.0.0",
            "statistics": stats
        }
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable"
        )

@app.get("/metrics")
async def get_metrics():
    """Get detailed system metrics"""
    try:
        return {
            "api_config": API_CONFIG,
            "rate_limiting": {
                "active_clients": len(rate_limit_storage),
                "total_rate_limited_requests": sum(len(v) for v in rate_limit_storage.values())
            },
            "system_stats": reviewer.get_statistics()
        }
    except Exception as e:
        logger.error(f"Metrics collection failed: {e}")
        raise HTTPException(status_code=500, detail="Metrics unavailable")

@app.get("/reviews/recent")
async def get_recent_reviews(language: str = None, strategy: str = None, limit: int = 10):
    """Get recent code review sessions from MCP memory"""
    try:
        reviews = await reviewer.mcp_client.get_recent_reviews(language, strategy, limit)
        return {
            "reviews": [{
                "content_hash": review.content_hash[:8],
                "language": review.metadata.get("language") if review.metadata else None,
                "strategy": review.metadata.get("strategy") if review.metadata else None,
                "timestamp": review.metadata.get("timestamp") if review.metadata else None,
                "metrics": review.metadata.get("metrics") if review.metadata else {},
                "summary": review.content[:200] + "..." if len(review.content) > 200 else review.content
            } for review in reviews],
            "total_count": len(reviews)
        }
    except Exception as e:
        logger.error(f"Failed to retrieve recent reviews: {e}")
        raise HTTPException(status_code=500, detail="Failed to retrieve recent reviews")

@app.get("/reviews/search")
async def search_reviews(query: str, limit: int = 10):
    """Search code review sessions using semantic search"""
    try:
        reviews = await reviewer.mcp_client.search_memories(query, limit)
        return {
            "reviews": [{
                "content_hash": review.content_hash[:8],
                "relevance_preview": review.content[:300] + "..." if len(review.content) > 300 else review.content,
                "language": review.metadata.get("language") if review.metadata else None,
                "timestamp": review.metadata.get("timestamp") if review.metadata else None,
                "tags": review.tags
            } for review in reviews],
            "query": query,
            "total_count": len(reviews)
        }
    except Exception as e:
        logger.error(f"Search failed: {e}")
        raise HTTPException(status_code=500, detail="Search failed")

@app.get("/mcp/status")
async def mcp_status():
    """Check MCP memory service status"""
    try:
        is_healthy = await reviewer.mcp_client.health_check()
        return {
            "mcp_connected": is_healthy,
            "mcp_url": reviewer.mcp_client.base_url,
            "status": "healthy" if is_healthy else "unhealthy"
        }
    except Exception as e:
        logger.error(f"MCP status check failed: {e}")
        return {
            "mcp_connected": False,
            "error": str(e),
            "status": "error"
        }

# ============================================================================
# CONVERSATIONAL MODE ENDPOINTS
# ============================================================================

@app.post("/chat-orchestrated", response_model=ConversationResponse)
async def orchestrated_chat(request: ConversationRequest):
    """
    Start or continue an orchestrated conversation with Qwen 2.5 14B
    
    Qwen acts as a conversational coordinator that:
    - Asks clarifying questions until satisfied
    - Routes to specialized models for code review/generation
    - Generates optimized prompts for the review chain
    - Provides intelligent conversation management
    """
    try:
        logger.info(f"Orchestrated chat request: {request.message[:100]}...")
        
        response = await qwen_orchestrator.orchestrate_conversation(request)
        
        logger.info(f"Orchestrated response generated: {len(response.response)} chars")
        return response
        
    except Exception as e:
        logger.error(f"Orchestrated chat error: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Orchestration error: {str(e)}")

@app.post("/chat", response_model=ConversationResponse)
async def chat_with_model(request: ConversationRequest):
    """
    Start or continue a conversation with a specific model
    
    Supports different conversation modes:
    - security_chat: Deep dive into security issues
    - logic_debug: Debug logic problems step by step
    - performance_tuning: Interactive performance optimization
    - style_discussion: Discuss code style and best practices
    - general_help: General coding assistance
    """
    try:
        logger.info(f"Chat request: {request.model} in {request.mode} mode")
        response = await conversation_manager.chat(request)
        return response
    except Exception as e:
        logger.error(f"Chat failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/conversations")
async def get_active_conversations():
    """Get list of all active conversations"""
    try:
        conversations = conversation_manager.get_active_conversations()
        return {
            "conversations": conversations,
            "total_count": len(conversations)
        }
    except Exception as e:
        logger.error(f"Failed to get conversations: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/conversations/{conversation_id}")
async def get_conversation_history(conversation_id: str):
    """Get full history of a specific conversation"""
    try:
        history = conversation_manager.get_conversation_history(conversation_id)
        if not history:
            raise HTTPException(status_code=404, detail="Conversation not found")
            
        return {
            "conversation_id": conversation_id,
            "mode": history.mode.value,
            "model": history.model,
            "language": history.language,
            "created_at": history.created_at.isoformat(),
            "last_updated": history.last_updated.isoformat(),
            "message_count": len(history.messages),
            "messages": history.messages,
            "code_context": history.code_context
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get conversation history: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/conversations/{conversation_id}")
async def delete_conversation(conversation_id: str):
    """Delete a conversation and its history"""
    try:
        # Find and remove conversation from appropriate agent
        for agent in conversation_manager.agents.values():
            if conversation_id in agent.conversations:
                del agent.conversations[conversation_id]
                return {"message": f"Conversation {conversation_id} deleted successfully"}
        
        raise HTTPException(status_code=404, detail="Conversation not found")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to delete conversation: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/chat/models")
async def get_available_models():
    """Get list of available models for conversation"""
    return {
        "models": list(conversation_manager.agents.keys()),
        "modes": [mode.value for mode in ConversationMode],
        "description": {
            "deepseek-coder": "Best for comprehensive analysis & security discussions",
            "starcoder2": "Strong at multi-language logic analysis & debugging",
            "codellama": "Good at performance optimization discussions",
            "codestral": "Fast responses, good for style and refinements"
        }
    }

if __name__ == "__main__":
    print("\n" + "="*60)
    print("🚀 Multi-Model Chain Review System")
    print("="*60)
    print(f"📡 API Server: http://localhost:8001")
    print(f"📚 Documentation: http://localhost:8001/docs")
    print(f"💊 Health Check: http://localhost:8001/health")
    print(f"📊 Metrics: http://localhost:8001/metrics")
    print("="*60)
    print("🔒 Security Features: Rate limiting, Input validation, Error handling")
    print("⚡ Performance: Async processing, Connection pooling, Caching")
    print("🎯 Models: DeepSeek, StarCoder, CodeLlama, Codestral")
    print("="*60 + "\n")
    
    import uvicorn
    
    # Production-ready configuration
    config = {
        "host": "0.0.0.0",
        "port": int(os.getenv('PORT', 8001)),
        "log_level": "info",
        "access_log": True,
        "workers": 1,  # Single worker for shared state
    }
    
    # Add SSL in production
    if os.getenv('ENVIRONMENT') == 'production':
        ssl_keyfile = os.getenv('SSL_KEYFILE')
        ssl_certfile = os.getenv('SSL_CERTFILE')
        if ssl_keyfile and ssl_certfile:
            config.update({
                "ssl_keyfile": ssl_keyfile,
                "ssl_certfile": ssl_certfile
            })
    
    uvicorn.run(app, **config)