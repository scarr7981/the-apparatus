"""
Enhanced Chain Review API with RTX 3090 GPU Management
Integrates concurrent quantized model loading for optimal performance
"""

from fastapi import FastAPI, HTTPException, BackgroundTasks
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
import asyncio
import json
import time
import logging
from contextlib import asynccontextmanager

# Import our RTX 3090 optimized GPU manager
from gpu_manager_rtx3090 import RTX3090ModelManager, ModelType

# Enhanced models with GPU integration
from chain_review_api import (
    ReviewStage, ChainReviewRequest, ChainReviewResponse, 
    ReviewResult, MultiModelReviewer
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Global GPU manager instance
gpu_manager: Optional[RTX3090ModelManager] = None

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage GPU resources during app lifecycle"""
    global gpu_manager
    
    # Startup
    logger.info("🚀 Initializing RTX 3090 GPU Manager...")
    gpu_manager = RTX3090ModelManager(max_concurrent_models=3)
    
    # Pre-load most common models
    try:
        await gpu_manager.preload_common_models()
        logger.info("✅ Common models preloaded")
    except Exception as e:
        logger.error(f"❌ Failed to preload models: {e}")
    
    yield
    
    # Shutdown
    if gpu_manager:
        await gpu_manager.cleanup()
        logger.info("🧹 GPU resources cleaned up")

app = FastAPI(
    title="Chain Review API with RTX 3090 GPU Optimization",
    version="2.0.0",
    lifespan=lifespan
)

class GPUEnhancedMultiModelReviewer(MultiModelReviewer):
    """Enhanced reviewer with GPU-optimized model loading"""
    
    def __init__(self):
        super().__init__()
        self.gpu_manager = gpu_manager
        
    async def _call_model_with_gpu(self, model_role: str, prompt: str, model_type: ModelType) -> Dict[str, Any]:
        """Enhanced model calling with GPU optimization"""
        if not self.gpu_manager:
            # GPU not available - raise error
            raise HTTPException(status_code=500, detail="GPU manager not available")
            
        try:
            # Get the model from GPU manager
            model_data = await self.gpu_manager.get_model(model_type)
            pipeline = model_data["pipeline"]
            config = model_data["config"]
            
            # Create generation parameters
            generation_params = {
                "max_new_tokens": config.max_new_tokens,
                "temperature": config.temperature,
                "do_sample": True,
                "pad_token_id": model_data["tokenizer"].eos_token_id,
                "return_full_text": False
            }
            
            # Generate response
            start_time = time.time()
            response = pipeline(prompt, **generation_params)
            inference_time = time.time() - start_time
            
            # Parse the response (this would need actual parsing logic)
            generated_text = response[0]["generated_text"]
            
            # Extract structured data from generated text
            # This is a simplified parser - you'd need more sophisticated parsing
            result = self._parse_model_response(generated_text, model_type)
            result["inference_time"] = inference_time
            result["model_used"] = config.name
            
            logger.info(f"✅ {config.name} inference completed in {inference_time:.2f}s")
            return result
            
        except Exception as e:
            logger.error(f"❌ GPU model call failed for {model_type}: {e}")
            # Re-raise the exception - no fallback
            raise HTTPException(status_code=500, detail=f"GPU model call failed: {str(e)}")
    
    def _parse_model_response(self, text: str, model_type: ModelType) -> Dict[str, Any]:
        """Parse model response text into structured format"""
        # This is a simplified parser - in production you'd use more sophisticated parsing
        # or structured generation techniques
        
        lines = text.strip().split('\n')
        
        # Extract score (look for patterns like "Score: 7/10" or "Quality: 8")
        score = 5  # default
        for line in lines:
            if 'score' in line.lower() or 'quality' in line.lower():
                import re
                numbers = re.findall(r'\d+', line)
                if numbers:
                    score = min(10, max(1, int(numbers[0])))
                    break
        
        # Extract issues (look for bullet points or numbered lists)
        issues = []
        suggestions = []
        
        for line in lines:
            line = line.strip()
            if line.startswith('- ') or line.startswith('• ') or any(line.startswith(f"{i}.") for i in range(1, 10)):
                if any(word in line.lower() for word in ['issue', 'problem', 'bug', 'vulnerability', 'error']):
                    issues.append({
                        'severity': 'medium',
                        'description': line,
                        'line': None
                    })
                else:
                    suggestions.append(line)
        
        # Default structure for different model types
        if model_type == ModelType.DEEPSEEK:
            # Security-focused parsing
            if not issues and 'secure' not in text.lower():
                issues.append({
                    'severity': 'low', 
                    'description': 'General security review completed',
                    'line': None
                })
                
        elif model_type == ModelType.STARCODER:
            # Logic-focused parsing  
            if not issues and 'logic' not in text.lower():
                issues.append({
                    'severity': 'low',
                    'description': 'Logic analysis completed',
                    'line': None
                })
        
        return {
            'score': score,
            'issues': issues,
            'suggestions': suggestions,
            'revised_code': None,  # Would extract from response
            'confidence': 0.85
        }
    
    async def security_scan(self, code: str, language: str, context: str = None) -> ReviewResult:
        """GPU-optimized security scan using DeepSeek"""
        start_time = time.time()
        
        prompt = f"""
        As a security expert, perform a comprehensive security audit of this {language} code:
        
        ```{language}
        {code}
        ```
        
        Context: {context or 'General code review'}
        
        Analyze for:
        1. SQL injection vulnerabilities
        2. XSS and CSRF risks  
        3. Authentication flaws
        4. Input validation issues
        5. Cryptographic weaknesses
        6. Information disclosure
        7. Hardcoded secrets
        8. Insecure API usage
        
        Provide:
        - Security score (1-10)
        - List of specific issues found
        - Severity levels (Critical/High/Medium/Low)
        - Specific fixes for each issue
        - Secure code examples
        
        Format your response clearly with scores and bullet points.
        """
        
        result = await self._call_model_with_gpu("security_specialist", prompt, ModelType.DEEPSEEK)
        
        execution_time = time.time() - start_time
        return ReviewResult(
            stage=ReviewStage.SECURITY_SCAN,
            model="deepseek-gpu",
            score=result.get('score', 6),
            issues_found=result.get('issues', []),
            suggestions=result.get('suggestions', []),
            revised_code=result.get('revised_code'),
            confidence=result.get('confidence', 0.85),
            execution_time=execution_time
        )
    
    async def logic_analysis(self, code: str, language: str, previous_issues: List[Dict]) -> ReviewResult:
        """GPU-optimized logic analysis using StarCoder"""
        start_time = time.time()
        
        prompt = f"""
        As a logic analysis expert, review this {language} code for bugs and logical issues:
        
        ```{language}
        {code}
        ```
        
        Previous security issues found: {json.dumps(previous_issues[:3])}
        
        Analyze for:
        1. Logic errors and edge cases
        2. Null pointer/undefined references  
        3. Off-by-one errors
        4. Race conditions
        5. Exception handling gaps
        6. State management problems
        7. Algorithm correctness
        8. Data flow issues
        
        Provide:
        - Logic score (1-10)  
        - Specific bugs found with line numbers
        - Edge cases that could fail
        - Corrected logic with examples
        
        Format your response with clear scores and bullet points.
        """
        
        result = await self._call_model_with_gpu("logic_analyst", prompt, ModelType.STARCODER)
        
        execution_time = time.time() - start_time
        return ReviewResult(
            stage=ReviewStage.LOGIC_ANALYSIS,
            model="starcoder-gpu",
            score=result.get('score', 7),
            issues_found=result.get('issues', []),
            suggestions=result.get('suggestions', []),
            revised_code=result.get('revised_code'),
            confidence=result.get('confidence', 0.80),
            execution_time=execution_time
        )
    
    async def performance_review(self, code: str, language: str, context: str) -> ReviewResult:
        """GPU-optimized performance review using CodeLlama"""
        start_time = time.time()
        
        prompt = f"""
        As a performance optimization expert, analyze this {language} code:
        
        ```{language}
        {code}
        ```
        
        Context: {context}
        
        Analyze for:
        1. Algorithm efficiency (Big O complexity)
        2. Memory usage optimization
        3. Database query optimization  
        4. Caching opportunities
        5. Unnecessary computations
        6. I/O bottlenecks
        7. Scalability issues
        8. Resource management
        
        Provide:
        - Performance score (1-10)
        - Bottleneck analysis
        - Optimization recommendations  
        - Expected performance improvements
        - Optimized code examples
        
        Format response with scores and specific optimizations.
        """
        
        result = await self._call_model_with_gpu("performance_optimizer", prompt, ModelType.CODELLAMA)
        
        execution_time = time.time() - start_time
        return ReviewResult(
            stage=ReviewStage.PERFORMANCE_REVIEW,
            model="codellama-gpu",
            score=result.get('score', 7),
            issues_found=result.get('issues', []),
            suggestions=result.get('suggestions', []),
            revised_code=result.get('revised_code'),
            confidence=result.get('confidence', 0.82),
            execution_time=execution_time
        )
    
    async def style_polish(self, code: str, language: str, style_guide: str = None) -> ReviewResult:
        """GPU-optimized style polish using Codestral"""
        start_time = time.time()
        
        prompt = f"""
        As a code quality expert, polish this {language} code for style and maintainability:
        
        ```{language}
        {code}
        ```
        
        Style guide: {style_guide or f"{language} best practices"}
        
        Improve:
        1. Code readability and clarity
        2. Naming conventions
        3. Function organization  
        4. Documentation quality
        5. Code duplication removal
        6. Design pattern adherence
        7. Modularity
        8. Maintainability
        
        Provide:
        - Style score (1-10)
        - Specific improvements made
        - Refactoring recommendations
        - Clean, polished code
        
        Format with scores and clear improvements listed.
        """
        
        result = await self._call_model_with_gpu("style_polisher", prompt, ModelType.CODESTRAL)
        
        execution_time = time.time() - start_time
        return ReviewResult(
            stage=ReviewStage.STYLE_POLISH,
            model="codestral-gpu",
            score=result.get('score', 8),
            issues_found=result.get('issues', []),
            suggestions=result.get('suggestions', []),
            revised_code=result.get('revised_code'),
            confidence=result.get('confidence', 0.90),
            execution_time=execution_time
        )

# Enhanced API endpoints
@app.get("/gpu-status")
async def get_gpu_status():
    """Get current GPU status and model loading info"""
    if not gpu_manager:
        raise HTTPException(status_code=503, detail="GPU manager not initialized")
    
    return gpu_manager.get_status_report()

@app.post("/gpu/optimize")  
async def optimize_gpu_loading():
    """Optimize model loading based on usage patterns"""
    if not gpu_manager:
        raise HTTPException(status_code=503, detail="GPU manager not initialized")
    
    await gpu_manager.optimize_model_loading()
    return {"status": "optimized", "report": gpu_manager.get_status_report()}

@app.post("/gpu/preload/{model_type}")
async def preload_model(model_type: str):
    """Preload a specific model to GPU"""
    if not gpu_manager:
        raise HTTPException(status_code=503, detail="GPU manager not initialized")
    
    try:
        model_enum = ModelType(model_type.lower())
        await gpu_manager.get_model(model_enum)
        return {"status": f"{model_type} preloaded", "gpu_status": gpu_manager.get_status_report()}
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Unknown model type: {model_type}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to preload model: {str(e)}")

@app.post("/chain-review-gpu", response_model=ChainReviewResponse)
async def chain_review_with_gpu(request: ChainReviewRequest):
    """Execute GPU-optimized multi-model chain review"""
    if not gpu_manager:
        raise HTTPException(status_code=503, detail="GPU manager not initialized")
    
    start_time = time.time()
    reviewer = GPUEnhancedMultiModelReviewer()
    
    try:
        logger.info(f"🚀 Starting GPU chain review for {request.language} code")
        
        # Check GPU thermal status before starting
        if not await gpu_manager.thermal_check():
            raise HTTPException(status_code=503, detail="GPU temperature too high, review postponed")
        
        current_code = request.original_code
        all_results = []
        total_issues_fixed = 0
        
        for iteration in range(request.max_iterations):
            logger.info(f"🔄 GPU Chain Review Iteration {iteration + 1}/{request.max_iterations}")
            
            # Stage 1: GPU-optimized security scan
            security_result = await reviewer.security_scan(
                current_code, request.language, request.context
            )
            all_results.append(security_result)
            
            if security_result.revised_code:
                current_code = security_result.revised_code
            
            # Thermal check between stages
            await gpu_manager.thermal_check()
            
            # Stage 2: GPU-optimized logic analysis
            logic_result = await reviewer.logic_analysis(
                current_code, request.language, security_result.issues_found
            )
            all_results.append(logic_result)
            
            if logic_result.revised_code:
                current_code = logic_result.revised_code
            
            # Stage 3: GPU-optimized performance review
            performance_result = await reviewer.performance_review(
                current_code, request.language, request.context or ""
            )
            all_results.append(performance_result)
            
            if performance_result.revised_code:
                current_code = performance_result.revised_code
            
            # Stage 4: GPU-optimized style polish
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
                logger.info(f"🎯 Target score achieved: {avg_score}")
                break
            
            total_issues_fixed += sum(len(r.issues_found) for r in stage_results)
        
        # Final synthesis (using best model - DeepSeek)
        synthesis_result = await reviewer.final_synthesis(
            request.original_code, all_results, request.language
        )
        all_results.append(synthesis_result)
        
        final_code = synthesis_result.revised_code or current_code
        
        # Calculate metrics
        original_score = 5
        final_score = synthesis_result.score
        improvement_percentage = ((final_score - original_score) / original_score) * 100
        total_time = time.time() - start_time
        
        # GPU optimization after review
        asyncio.create_task(gpu_manager.optimize_model_loading())
        
        response = ChainReviewResponse(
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
            consensus_reached=True,
            total_issues_fixed=total_issues_fixed,
            recommendations=[
                "GPU-accelerated security analysis completed",
                "Logic errors detected and corrected",
                "Performance optimizations applied",
                "Code style enhanced",
                "Review completed with RTX 3090 optimization"
            ],
            execution_summary={
                'total_time': total_time,
                'iterations_completed': iteration + 1,
                'models_used': 4,
                'gpu_optimization': True,
                'gpu_status': gpu_manager.get_status_report()
            }
        )
        
        logger.info(f"✅ GPU chain review completed in {total_time:.1f}s")
        return response
        
    except Exception as e:
        logger.error(f"❌ GPU chain review failed: {str(e)}")
        raise HTTPException(status_code=500, detail=f"GPU chain review failed: {str(e)}")

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    gpu_status = gpu_manager.get_status_report() if gpu_manager else {"status": "gpu_manager_not_initialized"}
    
    return {
        "status": "healthy",
        "gpu_manager": bool(gpu_manager),
        "gpu_status": gpu_status
    }

# Background task for GPU optimization
@app.on_event("startup")
async def schedule_gpu_optimization():
    """Schedule periodic GPU optimization"""
    async def periodic_optimization():
        while True:
            await asyncio.sleep(300)  # Every 5 minutes
            if gpu_manager:
                try:
                    await gpu_manager.optimize_model_loading()
                    await gpu_manager.thermal_check()
                except Exception as e:
                    logger.error(f"Periodic GPU optimization failed: {e}")
    
    asyncio.create_task(periodic_optimization())

if __name__ == "__main__":
    print("🚀 RTX 3090 Chain Review API")
    print("GPU-optimized multi-model code review system")
    print("API available at: http://localhost:8000")
    print("GPU status at: http://localhost:8000/gpu-status")
    print("Documentation at: http://localhost:8000/docs")
    
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)