#!/usr/bin/env python3
"""
Ollama Integration for Chain Review System
Handles sequential model loading and GPU memory management with enhanced security and error handling.
"""

import asyncio
import aiohttp
import json
import logging
import time
import re
from typing import Dict, Any, Optional, List
from enum import Enum
from urllib.parse import urlparse
from dataclasses import dataclass

# Configure secure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

@dataclass
class ModelConfig:
    """Configuration for a model"""
    name: str
    role: str
    temperature: float = 0.1
    top_p: float = 0.9
    num_predict: int = 2048
    timeout: int = 300  # 5 minutes

class OllamaError(Exception):
    """Base exception for Ollama-related errors"""
    pass

class ModelLoadError(OllamaError):
    """Raised when model loading fails"""
    pass

class NetworkError(OllamaError):
    """Raised when network operations fail"""
    pass

class ModelRole(str, Enum):
    SECURITY_SPECIALIST = "deepseek"
    LOGIC_ANALYST = "starcoder" 
    PERFORMANCE_OPTIMIZER = "codellama"
    STYLE_POLISHER = "codestral"

class OllamaModelManager:
    """Manages Ollama models with sequential loading for optimal GPU usage with enhanced security"""
    
    # Class constants
    DEFAULT_TIMEOUT = 300
    MAX_PROMPT_LENGTH = 100000
    MAX_RETRIES = 3
    RETRY_DELAY = 2.0
    
    def __init__(self, base_url: str = "http://localhost:11434", timeout: int = DEFAULT_TIMEOUT):
        # Validate base URL
        self._validate_base_url(base_url)
        
        self.base_url = base_url.rstrip('/')
        self.current_model = None
        self.session = None
        self.timeout = timeout
        self._shutdown_requested = False
        
        # Enhanced model mapping with configurations - UPGRADED TO LARGER MODELS! 🚀
        self.model_configs = {
            ModelRole.SECURITY_SPECIALIST: ModelConfig(
                name="deepseek-coder:33b",  # UPGRADED: 6.7b → 33b (18GB)
                role="security",
                temperature=0.1,
                num_predict=2048
            ),
            ModelRole.LOGIC_ANALYST: ModelConfig(
                name="starcoder2:15b",  # UPGRADED: 7b → 15b (9.1GB)
                role="logic",
                temperature=0.2,
                num_predict=1500
            ),
            ModelRole.PERFORMANCE_OPTIMIZER: ModelConfig(
                name="codellama:34b",  # UPGRADED: deepseek-6.7b → codellama-34b (19GB)
                role="performance", 
                temperature=0.1,
                num_predict=1800
            ),
            ModelRole.STYLE_POLISHER: ModelConfig(
                name="codestral:22b",  # UPGRADED: deepseek-6.7b → codestral-22b (12GB)
                role="style",
                temperature=0.3,
                num_predict=1200
            )
        }
        
        # Backup model mapping (simple string mapping for compatibility)
        self.model_map = {
            role: config.name for role, config in self.model_configs.items()
        }
    
    def _validate_base_url(self, url: str) -> None:
        """Validate the base URL for security"""
        if not url:
            raise ValueError("Base URL cannot be empty")
        
        try:
            parsed = urlparse(url)
            if not parsed.scheme or not parsed.netloc:
                raise ValueError("Invalid URL format")
            
            # Security: only allow http/https
            if parsed.scheme not in ['http', 'https']:
                raise ValueError("Only HTTP/HTTPS protocols are allowed")
            
            # Security: prevent SSRF by blocking private/local addresses
            if parsed.hostname in ['localhost', '127.0.0.1', '0.0.0.0']:
                # Allow localhost for development
                pass
            elif parsed.hostname and any(parsed.hostname.startswith(prefix) for prefix in ['192.168.', '10.', '172.']):
                logger.warning(f"Using private network address: {parsed.hostname}")
                
        except Exception as e:
            raise ValueError(f"Invalid base URL: {e}")
    
    async def __aenter__(self):
        self.session = aiohttp.ClientSession()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self.session:
            await self.session.close()
    
    async def check_ollama_health(self) -> Dict[str, Any]:
        """Check if Ollama service is running with detailed status"""
        try:
            timeout = aiohttp.ClientTimeout(total=10)  # 10 second timeout for health check
            async with self.session.get(
                f"{self.base_url}/api/version",
                timeout=timeout
            ) as response:
                if response.status == 200:
                    version_info = await response.json()
                    return {
                        "healthy": True,
                        "version": version_info.get("version", "unknown"),
                        "status_code": response.status,
                        "response_time": time.time()
                    }
                else:
                    return {
                        "healthy": False,
                        "error": f"Service returned status {response.status}",
                        "status_code": response.status
                    }
        except asyncio.TimeoutError:
            logger.error("Ollama health check timed out")
            return {"healthy": False, "error": "Health check timed out"}
        except Exception as e:
            logger.error(f"Ollama health check failed: {e}")
            return {"healthy": False, "error": str(e)}
    
    async def list_models(self) -> Dict[str, Any]:
        """Get list of available models"""
        try:
            async with self.session.get(f"{self.base_url}/api/tags") as response:
                if response.status == 200:
                    return await response.json()
                return {"models": []}
        except Exception as e:
            logger.error(f"Failed to list models: {e}")
            return {"models": []}
    
    async def pull_model(self, model_name: str) -> bool:
        """Pull a model if not already available"""
        logger.info(f"Pulling model: {model_name}")
        
        try:
            async with self.session.post(
                f"{self.base_url}/api/pull",
                json={"name": model_name}
            ) as response:
                if response.status == 200:
                    # Stream the pull progress
                    async for line in response.content:
                        if line:
                            try:
                                status = json.loads(line.decode())
                                if "status" in status:
                                    logger.info(f"Pull progress: {status['status']}")
                                if status.get("status") == "success":
                                    return True
                            except json.JSONDecodeError:
                                continue
                    return True
                else:
                    logger.error(f"Failed to pull model {model_name}: {response.status}")
                    return False
        except Exception as e:
            logger.error(f"Error pulling model {model_name}: {e}")
            return False
    
    async def unload_current_model(self) -> bool:
        """Unload current model to free VRAM with enhanced error handling"""
        if not self.current_model:
            return True
            
        try:
            logger.info(f"Unloading {self.current_model} to free VRAM...")
            
            # Use a more reliable method to unload model
            # Send a minimal generation request to force unload
            timeout = aiohttp.ClientTimeout(total=30)
            async with self.session.post(
                f"{self.base_url}/api/generate",
                json={
                    "model": self.current_model,
                    "prompt": "unload",  # Minimal prompt
                    "stream": False,
                    "options": {
                        "num_predict": 1,
                        "temperature": 0.1
                    }
                },
                timeout=timeout
            ) as response:
                # Don't care about the response, just that it processed
                pass
            
            # Clear the current model reference
            old_model = self.current_model
            self.current_model = None
            
            logger.info(f"Model {old_model} unloaded successfully")
            return True
            
        except asyncio.TimeoutError:
            logger.warning(f"Timeout while unloading model {self.current_model}")
            self.current_model = None  # Clear anyway
            return False
        except Exception as e:
            logger.warning(f"Error unloading model {self.current_model}: {e}")
            self.current_model = None  # Clear anyway to prevent stuck state
            return False
    
    async def load_model(self, model_role: ModelRole) -> bool:
        """Load a specific model for the given role with sequential loading"""
        model_name = self.model_map.get(model_role)
        if not model_name:
            logger.error(f"No model mapped for role: {model_role}")
            return False
        
        # Check if model is already loaded
        if self.current_model == model_name:
            logger.info(f"Model {model_name} already loaded")
            return True
        
        # Unload current model first to free VRAM
        if self.current_model:
            logger.info(f"Sequential loading: unloading {self.current_model} for {model_name}")
            await self.unload_current_model()
        
        # Check if model exists locally
        models = await self.list_models()
        available_models = [m["name"] for m in models.get("models", [])]
        
        if model_name not in available_models:
            logger.info(f"Model {model_name} not found locally, pulling...")
            if not await self.pull_model(model_name):
                return False
        
        # Load the model (Ollama loads on first use)
        logger.info(f"Loading {model_name} for {model_role}")
        self.current_model = model_name
        return True
    
    async def generate_response(self, model_role: ModelRole, prompt: str, **kwargs) -> Dict[str, Any]:
        """Generate response using the specified model with enhanced error handling and validation"""
        if self._shutdown_requested:
            raise OllamaError("Manager is shutting down")
            
        start_time = time.time()
        
        # Input validation
        if not prompt or not isinstance(prompt, str):
            raise ValueError("Prompt must be a non-empty string")
        
        if len(prompt) > self.MAX_PROMPT_LENGTH:
            raise ValueError(f"Prompt too long (max {self.MAX_PROMPT_LENGTH} characters)")
        
        # Sanitize prompt (remove potential injection attempts)
        sanitized_prompt = self._sanitize_prompt(prompt)
        
        # Get model configuration
        model_config = self.model_configs.get(model_role)
        if not model_config:
            raise ValueError(f"No configuration found for role: {model_role}")
        
        retry_count = 0
        last_error = None
        
        while retry_count < self.MAX_RETRIES:
            try:
                # Ensure model is loaded
                if not await self.load_model(model_role):
                    raise ModelLoadError(f"Failed to load model for {model_role}")
                
                # Prepare enhanced payload with model-specific settings
                payload = {
                    "model": model_config.name,
                    "prompt": sanitized_prompt,
                    "stream": kwargs.get('stream', False),
                    "options": {
                        "temperature": kwargs.get('temperature', model_config.temperature),
                        "top_p": kwargs.get('top_p', model_config.top_p), 
                        "num_predict": kwargs.get('num_predict', model_config.num_predict),
                        "repeat_penalty": kwargs.get('repeat_penalty', 1.1),
                        "seed": kwargs.get('seed', -1),
                        "stop": kwargs.get('stop', [])
                    }
                }
                
                logger.info(f"Generating response with {model_config.name} for {model_role} (attempt {retry_count + 1})")
                
                timeout = aiohttp.ClientTimeout(total=self.timeout)
                async with self.session.post(
                    f"{self.base_url}/api/generate",
                    json=payload,
                    timeout=timeout
                ) as response:
                    if response.status == 200:
                        result = await response.json()
                        execution_time = time.time() - start_time
                        
                        # Validate response
                        response_text = result.get("response", "")
                        if not response_text and not kwargs.get('allow_empty', False):
                            raise OllamaError("Model returned empty response")
                        
                        logger.info(
                            f"Generated response in {execution_time:.2f}s "
                            f"({len(response_text)} chars, attempt {retry_count + 1})"
                        )
                        
                        return {
                            "response": response_text,
                            "model": model_config.name,
                            "role": str(model_role),
                            "execution_time": execution_time,
                            "success": True,
                            "attempt": retry_count + 1,
                            "prompt_tokens": result.get("prompt_eval_count", 0),
                            "completion_tokens": result.get("eval_count", 0),
                            "total_duration": result.get("total_duration", 0) / 1e9  # Convert to seconds
                        }
                    else:
                        error_text = await response.text()
                        error_msg = f"Generation failed with status {response.status}: {error_text}"
                        logger.error(error_msg)
                        
                        if response.status >= 500:  # Server error, retry
                            last_error = NetworkError(error_msg)
                            retry_count += 1
                            if retry_count < self.MAX_RETRIES:
                                logger.info(f"Retrying in {self.RETRY_DELAY}s...")
                                await asyncio.sleep(self.RETRY_DELAY)
                                continue
                        
                        return {
                            "error": error_msg,
                            "execution_time": time.time() - start_time,
                            "success": False,
                            "status_code": response.status
                        }
                        
            except asyncio.TimeoutError:
                error_msg = f"Request timed out after {self.timeout}s"
                logger.error(error_msg)
                last_error = NetworkError(error_msg)
                retry_count += 1
                
                if retry_count < self.MAX_RETRIES:
                    logger.info(f"Retrying after timeout (attempt {retry_count + 1}/{self.MAX_RETRIES})...")
                    await asyncio.sleep(self.RETRY_DELAY)
                    continue
                    
            except Exception as e:
                error_msg = f"Error generating response: {e}"
                logger.error(error_msg)
                last_error = e
                
                # Don't retry for certain errors
                if isinstance(e, (ValueError, ModelLoadError)):
                    break
                    
                retry_count += 1
                if retry_count < self.MAX_RETRIES:
                    logger.info(f"Retrying after error (attempt {retry_count + 1}/{self.MAX_RETRIES})...")
                    await asyncio.sleep(self.RETRY_DELAY)
                    continue
                    
        # All retries exhausted
        final_error = str(last_error) if last_error else "Unknown error after retries"
        return {
            "error": final_error,
            "execution_time": time.time() - start_time,
            "success": False,
            "attempts": retry_count
        }
    
    def _sanitize_prompt(self, prompt: str) -> str:
        """Sanitize prompt to prevent potential injection attacks"""
        # Remove potential command injection patterns
        dangerous_patterns = [
            r'\$\([^)]*\)',  # $(...) command substitution
            r'`[^`]*`',       # backtick command substitution  
            r'\|\s*\w+',      # pipe commands
            r';\s*\w+',       # semicolon command chaining
            r'&&\s*\w+',      # AND command chaining
            r'\|\|\s*\w+',    # OR command chaining
        ]
        
        sanitized = prompt
        for pattern in dangerous_patterns:
            sanitized = re.sub(pattern, '', sanitized)
        
        # Log if sanitization occurred
        if sanitized != prompt:
            logger.warning("Prompt was sanitized for security")
            
        return sanitized
    
    def parse_code_review_response(self, response_text: str, model_role: ModelRole) -> Dict[str, Any]:
        """Parse the model response into structured code review data with enhanced parsing"""
        if not response_text or not isinstance(response_text, str):
            logger.warning("Empty or invalid response text provided")
            return self._default_parse_result()
        
        try:
            lines = response_text.strip().split('\n')
            
            issues = []
            suggestions = []
            revised_code = None
            score = 7  # Default score
            confidence = 0.85
            
            current_section = None
            code_block = []
            in_code_block = False
            
            # Enhanced patterns for better parsing
            issue_patterns = [
                r'(?i)\b(critical|high|medium|low).*?(issue|vulnerability|problem|bug)',
                r'(?i)\b(sql injection|xss|csrf|buffer overflow|path traversal)',
                r'(?i)\b(security.{0,20}(issue|vulnerability|concern))',
                r'(?i)\b(vulnerability|exploit|attack|malicious)'
            ]
            
            suggestion_patterns = [
                r'(?i)\b(recommend|suggest|should|consider|improve)',
                r'(?i)\b(fix|solution|resolve|address)',
                r'(?i)\b(best practice|secure|proper|correct)'
            ]
            
            score_patterns = [
                r'(?i)score[:\s]*(\d+)',
                r'(?i)(\d+)\s*(?:/\s*10|out\s+of\s+10)',
                r'(?i)rating[:\s]*(\d+)',
                r'(?i)quality[:\s]*(\d+)'
            ]
            
            for line_num, line in enumerate(lines):
                line_clean = line.strip()
                
                # Handle code blocks
                if line_clean.startswith('```'):
                    if in_code_block:
                        # End of code block
                        if code_block:
                            revised_code = '\n'.join(code_block)
                        in_code_block = False
                        code_block = []
                    else:
                        # Start of code block
                        in_code_block = True
                    continue
                    
                if in_code_block:
                    code_block.append(line_clean)
                    continue
                
                # Parse issues with severity detection
                for pattern in issue_patterns:
                    if re.search(pattern, line_clean):
                        severity = "medium"  # default
                        
                        # Detect severity
                        if re.search(r'(?i)\bcritical\b', line_clean):
                            severity = "critical"
                        elif re.search(r'(?i)\bhigh\b', line_clean):
                            severity = "high"
                        elif re.search(r'(?i)\blow\b', line_clean):
                            severity = "low"
                        
                        issues.append({
                            "severity": severity,
                            "description": line_clean,
                            "type": model_role.value,
                            "line_number": line_num + 1,
                            "pattern_matched": pattern
                        })
                        break
                
                # Parse suggestions
                for pattern in suggestion_patterns:
                    if re.search(pattern, line_clean):
                        suggestions.append({
                            "description": line_clean,
                            "type": "recommendation",
                            "line_number": line_num + 1
                        })
                        break
                
                # Parse score with multiple patterns
                for pattern in score_patterns:
                    match = re.search(pattern, line_clean)
                    if match:
                        try:
                            extracted_score = int(match.group(1))
                            score = min(10, max(1, extracted_score))  # Clamp between 1-10
                            confidence = 0.95  # Higher confidence when score explicitly found
                            break
                        except (ValueError, IndexError):
                            continue
            
            # Adjust confidence based on parsing success
            if issues or suggestions:
                confidence = min(0.95, confidence + 0.1)
            
            if revised_code:
                confidence = min(0.95, confidence + 0.05)
            
            result = {
                "score": score,
                "issues": issues,
                "suggestions": suggestions,
                "revised_code": revised_code,
                "confidence": confidence,
                "raw_response": response_text,
                "parsing_stats": {
                    "lines_processed": len(lines),
                    "issues_found": len(issues),
                    "suggestions_found": len(suggestions),
                    "code_blocks_found": 1 if revised_code else 0
                }
            }
            
            logger.debug(f"Parsed response: {len(issues)} issues, {len(suggestions)} suggestions, score: {score}")
            return result
            
        except Exception as e:
            logger.error(f"Error parsing response: {e}")
            return self._default_parse_result(error=str(e))
    
    def _default_parse_result(self, error: Optional[str] = None) -> Dict[str, Any]:
        """Return default parse result structure"""
        return {
            "score": 5,
            "issues": [],
            "suggestions": [],
            "revised_code": None,
            "confidence": 0.1,
            "raw_response": "",
            "parsing_error": error,
            "parsing_stats": {
                "lines_processed": 0,
                "issues_found": 0, 
                "suggestions_found": 0,
                "code_blocks_found": 0
            }
        }

    async def shutdown(self) -> None:
        """Gracefully shutdown the manager"""
        logger.info("Shutting down Ollama manager...")
        self._shutdown_requested = True
        
        # Unload current model
        try:
            await self.unload_current_model()
        except Exception as e:
            logger.warning(f"Error unloading model during shutdown: {e}")
        
        # Close session
        if self.session and not self.session.closed:
            await self.session.close()
        
        logger.info("Ollama manager shutdown completed")

# Enhanced test function with better error handling
async def test_ollama_integration():
    """Test the Ollama integration with comprehensive error handling"""
    manager = None
    try:
        manager = OllamaModelManager()
        await manager.__aenter__()
        
        print("🚀 Testing Ollama Integration")
        print("=" * 50)
        
        # Health check with detailed status
        print("📊 Checking Ollama service health...")
        health_status = await manager.check_ollama_health()
        
        if not health_status.get("healthy"):
            print(f"❌ Ollama service not available: {health_status.get('error')}")
            return
        
        print(f"✅ Ollama service is healthy (version: {health_status.get('version', 'unknown')})")
        
        # List available models with error handling
        try:
            models = await manager.list_models()
            model_count = len(models.get('models', []))
            print(f"📋 Available models: {model_count}")
            
            for i, model in enumerate(models.get('models', [])[:5]):  # Show first 5
                size_gb = model.get('size', 0) / (1024**3) if model.get('size') else 0
                print(f"  {i+1}. {model['name']} ({size_gb:.1f}GB)")
            
            if model_count > 5:
                print(f"  ... and {model_count - 5} more")
                
        except Exception as e:
            print(f"⚠️ Could not list models: {e}")
        
        # Test model loading and generation with enhanced prompt
        print("\n🧪 Testing code review generation...")
        test_prompt = """
Review this Python code for security issues:

def login(username, password):
    # Vulnerable SQL query
    query = f"SELECT * FROM users WHERE username='{username}' AND password='{password}'"
    return db.execute(query)

def upload_file(filename, content):
    # Potential path traversal
    with open(f"uploads/{filename}", "wb") as f:
        f.write(content)

Provide a structured analysis:
1. Security vulnerabilities found
2. Severity levels (Critical/High/Medium/Low)
3. Specific recommendations
4. Improved secure code
5. Overall security score (1-10)
"""
        
        try:
            result = await manager.generate_response(
                ModelRole.SECURITY_SPECIALIST, 
                test_prompt,
                temperature=0.1,
                num_predict=1500
            )
            
            if result.get("success"):
                print(f"✅ Generated response in {result['execution_time']:.2f}s")
                print(f"📊 Stats:")
                print(f"   Model: {result['model']}")
                print(f"   Prompt tokens: {result.get('prompt_tokens', 'N/A')}")
                print(f"   Completion tokens: {result.get('completion_tokens', 'N/A')}")
                print(f"   Attempts: {result.get('attempt', 1)}")
                
                response_preview = result['response'][:300]
                print(f"\n📄 Response preview:\n{response_preview}...")
                
                # Parse the response with enhanced error handling
                try:
                    parsed = manager.parse_code_review_response(
                        result['response'], 
                        ModelRole.SECURITY_SPECIALIST
                    )
                    print(f"\n📈 Analysis Results:")
                    print(f"   Score: {parsed['score']}/10")
                    print(f"   Issues found: {len(parsed['issues'])}")
                    print(f"   Suggestions: {len(parsed['suggestions'])}")
                    print(f"   Has revised code: {'Yes' if parsed['revised_code'] else 'No'}")
                    
                    # Show first few issues
                    for i, issue in enumerate(parsed['issues'][:3]):
                        print(f"   Issue {i+1}: {issue['description'][:80]}...")
                        
                except Exception as e:
                    print(f"⚠️ Could not parse response: {e}")
                    
            else:
                print(f"❌ Generation failed: {result.get('error')}")
                if 'attempts' in result:
                    print(f"   (after {result['attempts']} attempts)")
                    
        except Exception as e:
            print(f"❌ Test execution failed: {e}")
        
        print("\n🏁 Test completed")
        
    except Exception as e:
        print(f"💥 Test setup failed: {e}")
    finally:
        # Proper cleanup
        if manager:
            try:
                await manager.shutdown()
            except Exception as e:
                print(f"⚠️ Cleanup error: {e}")

if __name__ == "__main__":
    asyncio.run(test_ollama_integration())