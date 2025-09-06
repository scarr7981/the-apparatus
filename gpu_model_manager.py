"""
GPU Model Manager for Multi-Model Chain Review System

This module provides intelligent GPU resource management for running multiple
AI coding models (DeepSeek, StarCoder, CodeLlama, Codestral) on a single GPU
with optimal memory utilization and minimal latency.
"""

import asyncio
import gc
import logging
import time
import psutil
import os
import warnings
from abc import ABC, abstractmethod
from contextlib import asynccontextmanager
from dataclasses import dataclass
from enum import Enum
from typing import Dict, Optional, Any, List, Tuple, AsyncGenerator, Union
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer
import GPUtil

# Configure logging with security-conscious settings
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Suppress HuggingFace warnings that might leak information
warnings.filterwarnings("ignore", category=FutureWarning)
os.environ['TOKENIZERS_PARALLELISM'] = 'false'  # Avoid parallelism warnings

class ModelRole(str, Enum):
    DEEPSEEK = "deepseek"
    STARCODER = "starcoder"
    CODELLAMA = "codellama"
    CODESTRAL = "codestral"

class LoadStrategy(str, Enum):
    SEQUENTIAL = "sequential"          # Load one model at a time
    QUANTIZED_CONCURRENT = "quantized" # Multiple quantized models
    BATCHED_TIMESLICE = "batched"     # Batch requests by model
    HYBRID = "hybrid"                  # Mix of strategies

@dataclass
class ModelConfig:
    """Configuration for each model in the chain review system"""
    name: str
    model_path: str
    max_memory_gb: float
    quantization: Optional[str] = None  # "4bit", "8bit", None
    torch_dtype: str = "float16"
    device_map: str = "auto"
    specialized_for: List[str] = None
    priority: int = 1  # 1=highest, 5=lowest

@dataclass
class GPUMetrics:
    """Current GPU utilization metrics"""
    total_memory_gb: float
    used_memory_gb: float
    available_memory_gb: float
    utilization_percent: float
    temperature_celsius: float

class ModelLoadError(Exception):
    """Raised when model loading fails"""
    def __init__(self, message: str, model_role: Optional[str] = None, cause: Optional[Exception] = None):
        super().__init__(message)
        self.model_role = model_role
        self.cause = cause

class GPUMemoryExhausted(Exception):
    """Raised when GPU memory is insufficient"""
    def __init__(self, message: str, required_memory: Optional[float] = None, available_memory: Optional[float] = None):
        super().__init__(message)
        self.required_memory = required_memory
        self.available_memory = available_memory

class ModelSecurityError(Exception):
    """Raised when model security validation fails"""
    pass

class BaseModelManager(ABC):
    """Abstract base class for model management strategies"""
    
    @abstractmethod
    async def load_model(self, role: ModelRole) -> Any:
        pass
    
    @abstractmethod
    async def unload_model(self, role: ModelRole) -> None:
        pass
    
    @abstractmethod
    async def predict(self, role: ModelRole, prompt: str, **kwargs) -> Dict[str, Any]:
        pass
    
    @abstractmethod
    async def get_memory_usage(self) -> GPUMetrics:
        pass

class SequentialModelManager(BaseModelManager):
    """
    Sequential Model Loading Strategy
    
    Loads one model at a time, unloading others to maximize memory per model.
    Best for: Single GPU with limited VRAM (8-16GB)
    """
    
    def __init__(self, model_configs: Dict[ModelRole, ModelConfig]):
        if not model_configs:
            raise ValueError("model_configs cannot be empty")
        
        # Validate model configurations
        for role, config in model_configs.items():
            self._validate_model_config(role, config)
        
        self.model_configs = model_configs
        self.loaded_models: Dict[ModelRole, Tuple[Any, Any]] = {}  # model, tokenizer
        self.current_model: Optional[ModelRole] = None
        self.load_times: Dict[ModelRole, float] = {}
        self._lock = asyncio.Lock()
        self._shutdown_requested = False
    
    def _validate_model_config(self, role: ModelRole, config: ModelConfig) -> None:
        """Validate model configuration for security and correctness"""
        if not config.model_path:
            raise ValueError(f"Model path cannot be empty for {role}")
        
        if config.max_memory_gb <= 0:
            raise ValueError(f"max_memory_gb must be positive for {role}")
        
        if config.priority < 1 or config.priority > 5:
            raise ValueError(f"priority must be between 1-5 for {role}")
        
        # Security: validate model path doesn't contain suspicious characters
        suspicious_chars = ['..', '~', '$', '`', ';', '|', '&']
        if any(char in config.model_path for char in suspicious_chars):
            raise ModelSecurityError(f"Suspicious characters in model path for {role}: {config.model_path}")
    
    async def load_model(self, role: ModelRole) -> Any:
        """Load specified model, unloading others if necessary"""
        async with self._lock:
            # If model already loaded, return it
            if role in self.loaded_models:
                logger.info(f"Model {role} already loaded")
                return self.loaded_models[role][0]
            
            # Unload current model if different
            if self.current_model and self.current_model != role:
                await self._unload_current_model()
            
            # Load new model
            config = self.model_configs[role]
            start_time = time.time()
            
            try:
                logger.info(f"Loading {role} model: {config.model_path}")
                
                # Check available memory with safety margin
                gpu_metrics = await self.get_memory_usage()
                safety_margin = 1.0  # 1GB safety margin
                required_memory = config.max_memory_gb + safety_margin
                
                if gpu_metrics.available_memory_gb < required_memory:
                    raise GPUMemoryExhausted(
                        f"Insufficient GPU memory for {role}. "
                        f"Required: {required_memory}GB (including safety margin), "
                        f"Available: {gpu_metrics.available_memory_gb}GB",
                        required_memory=required_memory,
                        available_memory=gpu_metrics.available_memory_gb
                    )
                
                # Load tokenizer with security settings
                try:
                    tokenizer = AutoTokenizer.from_pretrained(
                        config.model_path,
                        trust_remote_code=False,  # Security: don't trust remote code by default
                        use_fast=True,  # Performance: use fast tokenizers when available
                        local_files_only=False,  # Allow downloads but validate
                        revision="main"  # Specify revision for consistency
                    )
                    
                    # Ensure tokenizer has required tokens
                    if tokenizer.pad_token is None:
                        tokenizer.pad_token = tokenizer.eos_token
                        
                except Exception as e:
                    logger.error(f"Failed to load tokenizer for {role}: {str(e)}")
                    raise ModelLoadError(f"Tokenizer loading failed for {role}", model_role=str(role), cause=e)
                
                # Load model with memory optimization and security settings
                load_kwargs = {
                    "torch_dtype": getattr(torch, config.torch_dtype, torch.float16),
                    "device_map": config.device_map,
                    "trust_remote_code": False,  # Security: disable remote code execution
                    "low_cpu_mem_usage": True,  # Performance: reduce CPU memory usage
                    "use_safetensors": True,  # Security: use safer tensor format
                    "local_files_only": False,
                    "revision": "main"
                }
                
                # Add quantization if specified
                if config.quantization == "4bit":
                    from transformers import BitsAndBytesConfig
                    load_kwargs["quantization_config"] = BitsAndBytesConfig(
                        load_in_4bit=True,
                        bnb_4bit_compute_dtype=getattr(torch, config.torch_dtype),
                        bnb_4bit_use_double_quant=True,
                        bnb_4bit_quant_type="nf4"
                    )
                elif config.quantization == "8bit":
                    load_kwargs["load_in_8bit"] = True
                
                try:
                    model = AutoModelForCausalLM.from_pretrained(
                        config.model_path,
                        **load_kwargs
                    )
                    
                    # Performance: set model to eval mode
                    model.eval()
                    
                    # Performance: enable memory-efficient attention if available
                    if hasattr(model.config, 'use_memory_efficient_attention'):
                        model.config.use_memory_efficient_attention = True
                        
                except Exception as e:
                    logger.error(f"Failed to load model for {role}: {str(e)}")
                    # Cleanup tokenizer if model loading fails
                    del tokenizer
                    raise ModelLoadError(f"Model loading failed for {role}", model_role=str(role), cause=e)
                
                self.loaded_models[role] = (model, tokenizer)
                self.current_model = role
                self.load_times[role] = time.time() - start_time
                
                logger.info(f"Successfully loaded {role} in {self.load_times[role]:.2f}s")
                return model
                
            except Exception as e:
                logger.error(f"Failed to load {role}: {str(e)}")
                raise ModelLoadError(f"Failed to load {role}: {str(e)}")
    
    async def _unload_current_model(self):
        """Unload currently loaded model to free memory with enhanced cleanup"""
        if not self.current_model:
            return
        
        unload_start = time.time()
        logger.info(f"Unloading {self.current_model}")
        
        try:
            if self.current_model in self.loaded_models:
                model, tokenizer = self.loaded_models[self.current_model]
                
                # Enhanced model cleanup
                if hasattr(model, 'cpu'):
                    try:
                        model.cpu()
                    except Exception as e:
                        logger.warning(f"Failed to move model to CPU: {e}")
                
                # Clear model references
                try:
                    del self.loaded_models[self.current_model]
                    del model, tokenizer
                except Exception as e:
                    logger.warning(f"Error during model deletion: {e}")
                    
            self.current_model = None
            
            # Enhanced memory cleanup
            gc.collect()
            if torch.cuda.is_available():
                try:
                    torch.cuda.empty_cache()
                    torch.cuda.ipc_collect()  # Additional cleanup for IPC
                    torch.cuda.synchronize()
                except Exception as e:
                    logger.warning(f"Error during CUDA cleanup: {e}")
            
            unload_time = time.time() - unload_start
            logger.info(f"Model unloaded and GPU cache cleared in {unload_time:.2f}s")
            
        except Exception as e:
            logger.error(f"Error during model unloading: {e}")
            # Continue cleanup even if there are errors
            self.current_model = None
    
    async def unload_model(self, role: ModelRole) -> None:
        """Unload specific model"""
        async with self._lock:
            if role == self.current_model:
                await self._unload_current_model()
            elif role in self.loaded_models:
                del self.loaded_models[role]
    
    async def predict(self, role: ModelRole, prompt: str, **kwargs) -> Dict[str, Any]:
        """Generate prediction using specified model with enhanced error handling and performance"""
        if self._shutdown_requested:
            raise RuntimeError("Manager is shutting down, cannot process predictions")
            
        # Input validation
        if not prompt or not isinstance(prompt, str):
            raise ValueError("Prompt must be a non-empty string")
        
        if len(prompt) > 100000:  # Security: limit prompt length
            raise ValueError("Prompt too long (max 100,000 characters)")
        
        # Ensure model is loaded
        model = await self.load_model(role)
        tokenizer = self.loaded_models[role][1]
        
        start_time = time.time()
        
        try:
            # Performance: check GPU memory before inference
            gpu_metrics = await self.get_memory_usage()
            if gpu_metrics.available_memory_gb < 1.0:  # Less than 1GB available
                logger.warning(f"Low GPU memory ({gpu_metrics.available_memory_gb:.1f}GB) before inference")
            
            # Enhanced tokenization with error handling
            max_length = min(kwargs.get('max_input_tokens', 4000), 4096)
            try:
                inputs = tokenizer(
                    prompt,
                    return_tensors="pt",
                    truncation=True,
                    max_length=max_length,
                    padding=False
                )
            except Exception as e:
                logger.error(f"Tokenization failed for {role}: {str(e)}")
                raise ValueError(f"Failed to tokenize input: {str(e)}")
            
            # Move to GPU with error handling
            if torch.cuda.is_available():
                try:
                    inputs = {k: v.cuda() for k, v in inputs.items()}
                except RuntimeError as e:
                    if "out of memory" in str(e).lower():
                        logger.error(f"GPU out of memory during input transfer for {role}")
                        raise GPUMemoryExhausted("GPU out of memory during input transfer")
                    raise
            
            # Enhanced generation with performance optimizations
            generation_kwargs = {
                'max_new_tokens': min(kwargs.get('max_tokens', 512), 2048),
                'temperature': max(0.1, min(2.0, kwargs.get('temperature', 0.7))),  # Clamp temperature
                'do_sample': kwargs.get('do_sample', True),
                'pad_token_id': tokenizer.eos_token_id,
                'eos_token_id': tokenizer.eos_token_id,
                'use_cache': True,
                'repetition_penalty': kwargs.get('repetition_penalty', 1.1),
                'length_penalty': kwargs.get('length_penalty', 1.0),
                'early_stopping': True
            }
            
            with torch.no_grad(), torch.cuda.amp.autocast() if torch.cuda.is_available() else torch.no_grad():
                try:
                    outputs = model.generate(
                        inputs['input_ids'],
                        attention_mask=inputs.get('attention_mask'),
                        **generation_kwargs
                    )
                except RuntimeError as e:
                    if "out of memory" in str(e).lower():
                        logger.error(f"GPU out of memory during generation for {role}")
                        # Try to recover by clearing cache
                        torch.cuda.empty_cache()
                        raise GPUMemoryExhausted("GPU out of memory during generation")
                    raise
            
            # Enhanced decoding with error handling
            try:
                response = tokenizer.decode(
                    outputs[0],
                    skip_special_tokens=True,
                    clean_up_tokenization_spaces=True
                )
            except Exception as e:
                logger.error(f"Decoding failed for {role}: {str(e)}")
                raise ValueError(f"Failed to decode output: {str(e)}")
            
            # Clean up response
            if response.startswith(prompt):
                response = response[len(prompt):].strip()
            
            # Remove empty lines and excessive whitespace
            response = '\n'.join(line.strip() for line in response.split('\n') if line.strip())
            
            inference_time = time.time() - start_time
            tokens_generated = len(outputs[0]) - len(inputs['input_ids'][0])
            
            # Performance metrics
            tokens_per_second = tokens_generated / inference_time if inference_time > 0 else 0
            
            result = {
                "response": response,
                "inference_time": inference_time,
                "model_role": str(role),
                "tokens_generated": tokens_generated,
                "tokens_per_second": tokens_per_second,
                "input_tokens": len(inputs['input_ids'][0]),
                "gpu_memory_used": (await self.get_memory_usage()).used_memory_gb
            }
            
            logger.info(f"Generated {tokens_generated} tokens in {inference_time:.2f}s ({tokens_per_second:.1f} tokens/s) for {role}")
            return result
            
        except (GPUMemoryExhausted, ValueError) as e:
            # Re-raise expected exceptions
            raise
        except Exception as e:
            logger.error(f"Prediction failed for {role}: {str(e)}")
            raise ModelLoadError(f"Prediction failed for {role}: {str(e)}", model_role=str(role), cause=e)
        finally:
            # Performance: clear GPU cache after inference
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
    
    async def get_memory_usage(self) -> GPUMetrics:
        """Get current GPU memory and utilization metrics with error handling"""
        try:
            if not torch.cuda.is_available():
                logger.warning("CUDA not available, returning empty GPU metrics")
                return GPUMetrics(0, 0, 0, 0, 0)
            
            gpus = GPUtil.getGPUs()
            if not gpus:
                logger.warning("No GPUs detected, returning empty GPU metrics")
                return GPUMetrics(0, 0, 0, 0, 0)
            
            # Use first GPU, but add safety checks
            gpu = gpus[0]
            
            total_memory_gb = max(0, gpu.memoryTotal / 1024) if gpu.memoryTotal else 0
            used_memory_gb = max(0, gpu.memoryUsed / 1024) if gpu.memoryUsed else 0
            available_memory_gb = max(0, total_memory_gb - used_memory_gb)
            utilization_percent = max(0, min(100, gpu.load * 100)) if gpu.load is not None else 0
            temperature_celsius = max(0, gpu.temperature) if gpu.temperature is not None else 0
            
            return GPUMetrics(
                total_memory_gb=total_memory_gb,
                used_memory_gb=used_memory_gb,
                available_memory_gb=available_memory_gb,
                utilization_percent=utilization_percent,
                temperature_celsius=temperature_celsius
            )
            
        except Exception as e:
            logger.error(f"Failed to get GPU metrics: {str(e)}")
            # Return safe defaults on error
            return GPUMetrics(0, 0, 0, 0, 0)

class QuantizedConcurrentManager(BaseModelManager):
    """
    Quantized Concurrent Model Manager
    
    Loads multiple quantized models simultaneously using 4-bit quantization.
    Best for: GPUs with 16-32GB VRAM
    """
    
    def __init__(self, model_configs: Dict[ModelRole, ModelConfig]):
        self.model_configs = model_configs
        self.loaded_models: Dict[ModelRole, Tuple[Any, Any]] = {}
        self.load_order: List[ModelRole] = []
        self._locks: Dict[ModelRole, asyncio.Lock] = {
            role: asyncio.Lock() for role in model_configs.keys()
        }
        self._shutdown_requested = False
    
    async def load_all_models(self):
        """Load all models with quantization"""
        logger.info("Loading all models with quantization...")
        
        # Sort by priority (higher priority loads first)
        roles_by_priority = sorted(
            self.model_configs.keys(),
            key=lambda r: self.model_configs[r].priority
        )
        
        for role in roles_by_priority:
            try:
                await self.load_model(role)
                self.load_order.append(role)
            except Exception as e:
                logger.error(f"Failed to load {role}: {e}")
                # Continue loading other models
                continue
    
    async def load_model(self, role: ModelRole) -> Any:
        """Load quantized model"""
        async with self._locks[role]:
            if role in self.loaded_models:
                return self.loaded_models[role][0]
            
            config = self.model_configs[role]
            
            # Enforce quantization for concurrent loading
            if not config.quantization:
                config.quantization = "4bit"
                logger.warning(f"Forcing 4-bit quantization for {role}")
            
            from transformers import BitsAndBytesConfig
            
            quantization_config = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_compute_dtype=torch.float16,
                bnb_4bit_use_double_quant=True,
                bnb_4bit_quant_type="nf4"
            )
            
            try:
                tokenizer = AutoTokenizer.from_pretrained(config.model_path)
                
                model = AutoModelForCausalLM.from_pretrained(
                    config.model_path,
                    quantization_config=quantization_config,
                    torch_dtype=torch.float16,
                    device_map="auto",
                    trust_remote_code=True
                )
                
                self.loaded_models[role] = (model, tokenizer)
                logger.info(f"Loaded quantized {role}")
                return model
                
            except Exception as e:
                raise ModelLoadError(f"Failed to load quantized {role}: {e}")
    
    async def unload_model(self, role: ModelRole) -> None:
        """Unload specific quantized model"""
        async with self._locks[role]:
            if role in self.loaded_models:
                model, tokenizer = self.loaded_models[role]
                del model, tokenizer
                del self.loaded_models[role]
                
                if role in self.load_order:
                    self.load_order.remove(role)
                
                gc.collect()
                torch.cuda.empty_cache()
    
    async def predict(self, role: ModelRole, prompt: str, **kwargs) -> Dict[str, Any]:
        """Generate prediction using quantized model"""
        if role not in self.loaded_models:
            await self.load_model(role)
        
        model, tokenizer = self.loaded_models[role]
        
        # Similar prediction logic as sequential manager
        # but optimized for quantized models
        start_time = time.time()
        
        inputs = tokenizer.encode(prompt, return_tensors="pt").cuda()
        
        with torch.no_grad():
            outputs = model.generate(
                inputs,
                max_new_tokens=kwargs.get('max_tokens', 512),
                temperature=kwargs.get('temperature', 0.7),
                do_sample=True,
                pad_token_id=tokenizer.eos_token_id
            )
        
        response = tokenizer.decode(outputs[0], skip_special_tokens=True)
        if response.startswith(prompt):
            response = response[len(prompt):].strip()
        
        return {
            "response": response,
            "inference_time": time.time() - start_time,
            "model_role": role,
            "quantized": True
        }
    
    async def get_memory_usage(self) -> GPUMetrics:
        """Get GPU metrics for concurrent quantized models"""
        # Same implementation as sequential manager
        if not torch.cuda.is_available():
            return GPUMetrics(0, 0, 0, 0, 0)
        
        gpu = GPUtil.getGPUs()[0]
        total_memory_gb = gpu.memoryTotal / 1024
        used_memory_gb = gpu.memoryUsed / 1024
        
        return GPUMetrics(
            total_memory_gb=total_memory_gb,
            used_memory_gb=used_memory_gb,
            available_memory_gb=total_memory_gb - used_memory_gb,
            utilization_percent=gpu.load * 100,
            temperature_celsius=gpu.temperature
        )

class BatchedTimesliceManager(BaseModelManager):
    """
    Batched Time-slicing Manager
    
    Keeps models loaded and batches requests by model type to maximize throughput.
    Best for: High-end GPUs with 32GB+ VRAM and high request volume
    """
    
    def __init__(self, model_configs: Dict[ModelRole, ModelConfig], batch_size: int = 4):
        self.model_configs = model_configs
        self.batch_size = batch_size
        self.loaded_models: Dict[ModelRole, Tuple[Any, Any]] = {}
        self.request_queues: Dict[ModelRole, asyncio.Queue] = {
            role: asyncio.Queue() for role in model_configs.keys()
        }
        self.batch_processors: Dict[ModelRole, asyncio.Task] = {}
        self.running = False
    
    async def start_batch_processing(self):
        """Start batch processing tasks for each model"""
        self.running = True
        
        for role in self.model_configs.keys():
            self.batch_processors[role] = asyncio.create_task(
                self._batch_processor(role)
            )
    
    async def stop_batch_processing(self):
        """Stop all batch processing tasks"""
        self.running = False
        
        for task in self.batch_processors.values():
            task.cancel()
        
        await asyncio.gather(*self.batch_processors.values(), return_exceptions=True)
    
    async def _batch_processor(self, role: ModelRole):
        """Process batched requests for a specific model"""
        while self.running:
            try:
                # Collect batch of requests
                batch = []
                
                # Get first request (blocking)
                first_request = await self.request_queues[role].get()
                batch.append(first_request)
                
                # Try to collect more requests (non-blocking)
                for _ in range(self.batch_size - 1):
                    try:
                        request = self.request_queues[role].get_nowait()
                        batch.append(request)
                    except asyncio.QueueEmpty:
                        break
                
                # Process batch
                if batch:
                    await self._process_batch(role, batch)
                    
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Batch processing error for {role}: {e}")
    
    async def _process_batch(self, role: ModelRole, batch: List[Tuple[str, Dict, asyncio.Future]]):
        """Process a batch of requests for the model"""
        if role not in self.loaded_models:
            await self.load_model(role)
        
        model, tokenizer = self.loaded_models[role]
        
        # Batch tokenization
        prompts = [item[0] for item in batch]
        futures = [item[2] for item in batch]
        
        try:
            # Tokenize all prompts
            inputs = tokenizer(prompts, return_tensors="pt", padding=True, truncation=True)
            if torch.cuda.is_available():
                inputs = {k: v.cuda() for k, v in inputs.items()}
            
            # Batch generation
            with torch.no_grad():
                outputs = model.generate(
                    inputs["input_ids"],
                    attention_mask=inputs["attention_mask"],
                    max_new_tokens=512,
                    temperature=0.7,
                    do_sample=True,
                    pad_token_id=tokenizer.eos_token_id
                )
            
            # Decode and return results
            for i, (prompt, kwargs, future) in enumerate(batch):
                if not future.cancelled():
                    response = tokenizer.decode(outputs[i], skip_special_tokens=True)
                    if response.startswith(prompt):
                        response = response[len(prompt):].strip()
                    
                    future.set_result({
                        "response": response,
                        "model_role": role,
                        "batched": True,
                        "batch_size": len(batch)
                    })
                    
        except Exception as e:
            # Set exception for all futures
            for _, _, future in batch:
                if not future.cancelled():
                    future.set_exception(e)
    
    async def load_model(self, role: ModelRole) -> Any:
        """Load model for batched processing"""
        if role in self.loaded_models:
            return self.loaded_models[role][0]
        
        config = self.model_configs[role]
        
        tokenizer = AutoTokenizer.from_pretrained(config.model_path)
        model = AutoModelForCausalLM.from_pretrained(
            config.model_path,
            torch_dtype=torch.float16,
            device_map="auto",
            trust_remote_code=True
        )
        
        self.loaded_models[role] = (model, tokenizer)
        return model
    
    async def unload_model(self, role: ModelRole) -> None:
        """Unload model and stop its batch processor"""
        if role in self.batch_processors:
            self.batch_processors[role].cancel()
        
        if role in self.loaded_models:
            del self.loaded_models[role]
            gc.collect()
            torch.cuda.empty_cache()
    
    async def predict(self, role: ModelRole, prompt: str, **kwargs) -> Dict[str, Any]:
        """Queue prediction request for batch processing"""
        future = asyncio.Future()
        await self.request_queues[role].put((prompt, kwargs, future))
        return await future
    
    async def get_memory_usage(self) -> GPUMetrics:
        """Get GPU metrics for batched models"""
        if not torch.cuda.is_available():
            return GPUMetrics(0, 0, 0, 0, 0)
        
        gpu = GPUtil.getGPUs()[0]
        total_memory_gb = gpu.memoryTotal / 1024
        used_memory_gb = gpu.memoryUsed / 1024
        
        return GPUMetrics(
            total_memory_gb=total_memory_gb,
            used_memory_gb=used_memory_gb,
            available_memory_gb=total_memory_gb - used_memory_gb,
            utilization_percent=gpu.load * 100,
            temperature_celsius=gpu.temperature
        )

class HybridModelManager(BaseModelManager):
    """
    Hybrid Strategy Manager
    
    Combines sequential and concurrent approaches based on GPU capacity and request patterns.
    Dynamically adjusts strategy based on available resources.
    """
    
    def __init__(self, model_configs: Dict[ModelRole, ModelConfig]):
        self.model_configs = model_configs
        self.sequential_manager = SequentialModelManager(model_configs)
        self.quantized_manager = QuantizedConcurrentManager(model_configs)
        self.current_strategy = LoadStrategy.SEQUENTIAL
        self.strategy_switch_threshold = 12.0  # GB of VRAM
    
    async def initialize(self):
        """Initialize with optimal strategy based on available GPU memory"""
        gpu_metrics = await self.get_memory_usage()
        
        if gpu_metrics.total_memory_gb >= self.strategy_switch_threshold:
            logger.info(f"GPU has {gpu_metrics.total_memory_gb}GB VRAM - using concurrent strategy")
            self.current_strategy = LoadStrategy.QUANTIZED_CONCURRENT
            await self.quantized_manager.load_all_models()
        else:
            logger.info(f"GPU has {gpu_metrics.total_memory_gb}GB VRAM - using sequential strategy")
            self.current_strategy = LoadStrategy.SEQUENTIAL
    
    async def load_model(self, role: ModelRole) -> Any:
        """Load model using current strategy"""
        if self.current_strategy == LoadStrategy.SEQUENTIAL:
            return await self.sequential_manager.load_model(role)
        else:
            return await self.quantized_manager.load_model(role)
    
    async def unload_model(self, role: ModelRole) -> None:
        """Unload model using current strategy"""
        if self.current_strategy == LoadStrategy.SEQUENTIAL:
            await self.sequential_manager.unload_model(role)
        else:
            await self.quantized_manager.unload_model(role)
    
    async def predict(self, role: ModelRole, prompt: str, **kwargs) -> Dict[str, Any]:
        """Predict using current strategy"""
        if self.current_strategy == LoadStrategy.SEQUENTIAL:
            return await self.sequential_manager.predict(role, prompt, **kwargs)
        else:
            return await self.quantized_manager.predict(role, prompt, **kwargs)
    
    async def get_memory_usage(self) -> GPUMetrics:
        """Get GPU metrics"""
        return await self.sequential_manager.get_memory_usage()
    
    async def switch_strategy(self, new_strategy: LoadStrategy):
        """Dynamically switch between strategies"""
        if new_strategy == self.current_strategy:
            return
        
        logger.info(f"Switching strategy from {self.current_strategy} to {new_strategy}")
        
        # Clean up current strategy
        if self.current_strategy == LoadStrategy.SEQUENTIAL:
            # Sequential manager automatically cleans up
            pass
        else:
            # Unload all quantized models
            for role in self.model_configs.keys():
                await self.quantized_manager.unload_model(role)
        
        self.current_strategy = new_strategy
        
        # Initialize new strategy if needed
        if new_strategy == LoadStrategy.QUANTIZED_CONCURRENT:
            await self.quantized_manager.load_all_models()

# Factory function to create appropriate model manager
def create_model_manager(
    model_configs: Dict[ModelRole, ModelConfig],
    strategy: LoadStrategy = LoadStrategy.HYBRID,
    **kwargs
) -> BaseModelManager:
    """Factory function to create the appropriate model manager"""
    
    if strategy == LoadStrategy.SEQUENTIAL:
        return SequentialModelManager(model_configs)
    elif strategy == LoadStrategy.QUANTIZED_CONCURRENT:
        return QuantizedConcurrentManager(model_configs)
    elif strategy == LoadStrategy.BATCHED_TIMESLICE:
        batch_size = kwargs.get('batch_size', 4)
        return BatchedTimesliceManager(model_configs, batch_size)
    elif strategy == LoadStrategy.HYBRID:
        return HybridModelManager(model_configs)
    else:
        raise ValueError(f"Unknown strategy: {strategy}")

# Context manager for automatic resource cleanup
@asynccontextmanager
async def managed_model_inference(
    model_manager: BaseModelManager,
    role: ModelRole
) -> AsyncGenerator[BaseModelManager, None]:
    """Context manager that ensures proper model cleanup"""
    try:
        await model_manager.load_model(role)
        yield model_manager
    finally:
        # Cleanup is handled by the manager strategy
        pass

# Example usage and configuration
def get_default_model_configs() -> Dict[ModelRole, ModelConfig]:
    """Default model configurations for chain review system"""
    return {
        ModelRole.DEEPSEEK: ModelConfig(
            name="DeepSeek-Coder V2",
            model_path="deepseek-ai/deepseek-coder-6.7b-instruct",
            max_memory_gb=8.0,
            quantization="4bit",
            specialized_for=["security", "comprehensive_analysis"],
            priority=1  # Highest priority
        ),
        ModelRole.STARCODER: ModelConfig(
            name="StarCoder",
            model_path="bigcode/starcoder-15.5b",
            max_memory_gb=10.0,
            quantization="4bit",
            specialized_for=["logic_analysis", "multi_language"],
            priority=2
        ),
        ModelRole.CODELLAMA: ModelConfig(
            name="CodeLlama",
            model_path="codellama/CodeLlama-13b-Instruct-hf",
            max_memory_gb=9.0,
            quantization="4bit", 
            specialized_for=["performance", "optimization"],
            priority=3
        ),
        ModelRole.CODESTRAL: ModelConfig(
            name="Codestral",
            model_path="mistralai/Codestral-22B-v0.1",
            max_memory_gb=12.0,
            quantization="4bit",
            specialized_for=["style", "refinement"],
            priority=4  # Lowest priority (fastest model)
        )
    }

async def shutdown_manager(manager: BaseModelManager) -> None:
    """Gracefully shutdown model manager with proper cleanup"""
    try:
        if hasattr(manager, '_shutdown_requested'):
            manager._shutdown_requested = True
            
        # Unload all models
        if hasattr(manager, 'model_configs'):
            for role in manager.model_configs.keys():
                try:
                    await manager.unload_model(role)
                except Exception as e:
                    logger.warning(f"Error unloading {role}: {e}")
        
        # Final cleanup
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            
        logger.info("Model manager shutdown completed")
        
    except Exception as e:
        logger.error(f"Error during manager shutdown: {e}")

if __name__ == "__main__":
    # Enhanced example usage with proper error handling
    async def main():
        manager = None
        try:
            configs = get_default_model_configs()
            
            # Create hybrid manager with error handling
            manager = create_model_manager(configs, LoadStrategy.HYBRID)
            
            if hasattr(manager, 'initialize'):
                await manager.initialize()
            
            # Test prediction with error handling
            test_prompt = "def fibonacci(n):\n    # TODO: implement fibonacci sequence"
            
            logger.info("Starting test prediction...")
            result = await manager.predict(
                ModelRole.DEEPSEEK,
                test_prompt,
                max_tokens=256,
                temperature=0.7
            )
            
            print("\n=== Test Results ===")
            print(f"Generated response: {result['response'][:200]}...")  # Truncate for display
            print(f"Inference time: {result['inference_time']:.2f}s")
            print(f"Tokens generated: {result['tokens_generated']}")
            print(f"Tokens per second: {result['tokens_per_second']:.1f}")
            
            # Check GPU usage
            metrics = await manager.get_memory_usage()
            print(f"GPU Memory: {metrics.used_memory_gb:.1f}/{metrics.total_memory_gb:.1f} GB")
            print(f"GPU Utilization: {metrics.utilization_percent:.1f}%")
            print(f"GPU Temperature: {metrics.temperature_celsius:.1f}°C")
            
        except Exception as e:
            logger.error(f"Test execution failed: {e}")
            print(f"Error: {e}")
        finally:
            # Proper cleanup
            if manager:
                await shutdown_manager(manager)
    
    # Run with proper exception handling
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Test interrupted by user")
    except Exception as e:
        logger.error(f"Unexpected error: {e}")