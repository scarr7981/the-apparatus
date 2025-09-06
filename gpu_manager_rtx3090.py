"""
GPU Model Manager optimized for NVIDIA RTX 3090 24GB
Concurrent quantized model loading for chain review system
"""

import asyncio
import gc
import logging
import time
from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Optional, Tuple
import psutil
import subprocess

# These imports would be available in production
try:
    import torch
    import torch.cuda
    from transformers import (
        AutoModelForCausalLM, 
        AutoTokenizer, 
        BitsAndBytesConfig,
        pipeline
    )
    TORCH_AVAILABLE = True
except ImportError:
    TORCH_AVAILABLE = False

logger = logging.getLogger(__name__)

class ModelType(str, Enum):
    DEEPSEEK = "deepseek-coder-v2"
    STARCODER = "bigcode/starcoder2-15b" 
    CODELLAMA = "codellama/CodeLlama-13b-Instruct-hf"
    CODESTRAL = "mistralai/Codestral-22B-v0.1"

@dataclass
class ModelConfig:
    name: str
    hf_model_id: str
    estimated_vram_gb: float  # With 4-bit quantization
    max_new_tokens: int
    temperature: float
    priority: int  # Loading priority (1=highest)

@dataclass 
class GPUStatus:
    total_vram_gb: float
    used_vram_gb: float
    free_vram_gb: float
    temperature_c: int
    utilization_percent: int
    power_draw_w: int

class RTX3090ModelManager:
    """
    Optimized for RTX 3090 24GB VRAM
    Strategy: Load 2-3 quantized models concurrently based on usage patterns
    """
    
    # Model configurations optimized for RTX 3090
    MODEL_CONFIGS = {
        ModelType.DEEPSEEK: ModelConfig(
            name="DeepSeek Coder V2",
            hf_model_id="deepseek-ai/deepseek-coder-6.7b-base",  # Using smaller variant
            estimated_vram_gb=4.5,  # With 4-bit quantization
            max_new_tokens=2048,
            temperature=0.1,
            priority=1  # Highest priority - security specialist
        ),
        ModelType.STARCODER: ModelConfig(
            name="StarCoder2",
            hf_model_id="bigcode/starcoder2-7b",  # 7B variant for memory efficiency
            estimated_vram_gb=4.0,
            max_new_tokens=1024,
            temperature=0.2,
            priority=2
        ),
        ModelType.CODELLAMA: ModelConfig(
            name="CodeLlama",
            hf_model_id="codellama/CodeLlama-7b-Instruct-hf",  # 7B variant
            estimated_vram_gb=4.0,
            max_new_tokens=1024,
            temperature=0.3,
            priority=3
        ),
        ModelType.CODESTRAL: ModelConfig(
            name="Codestral",
            hf_model_id="mistralai/Codestral-22B-v0.1",  # Keep full size for style
            estimated_vram_gb=11.0,  # Larger model
            max_new_tokens=512,
            temperature=0.4,
            priority=4  # Lowest priority - style polisher
        )
    }
    
    def __init__(self, max_concurrent_models: int = 3):
        self.max_concurrent_models = max_concurrent_models
        self.loaded_models: Dict[ModelType, dict] = {}
        self.loading_locks: Dict[ModelType, asyncio.Lock] = {
            model_type: asyncio.Lock() for model_type in ModelType
        }
        self.usage_stats = {model_type: 0 for model_type in ModelType}
        self.last_used = {model_type: 0 for model_type in ModelType}
        
        # RTX 3090 specific configuration
        self.vram_limit_gb = 22.0  # Leave 2GB buffer for system
        self.temp_throttle_threshold = 83  # RTX 3090 safe operating temp
        self.power_limit_threshold = 320   # Near max power draw
        
        logger.info("RTX3090 GPU Manager initialized for 24GB VRAM")
    
    def get_gpu_status(self) -> GPUStatus:
        """Get current GPU status via nvidia-smi"""
        try:
            result = subprocess.run([
                'nvidia-smi', '--query-gpu=memory.total,memory.used,memory.free,temperature.gpu,utilization.gpu,power.draw',
                '--format=csv,noheader,nounits'
            ], capture_output=True, text=True, timeout=5)
            
            if result.returncode == 0:
                values = result.stdout.strip().split(', ')
                return GPUStatus(
                    total_vram_gb=float(values[0]) / 1024,
                    used_vram_gb=float(values[1]) / 1024,
                    free_vram_gb=float(values[2]) / 1024,
                    temperature_c=int(float(values[3])),
                    utilization_percent=int(float(values[4])),
                    power_draw_w=int(float(values[5]))
                )
        except Exception as e:
            logger.error(f"Failed to get GPU status: {e}")
        
        # Fallback values
        return GPUStatus(24.0, 2.0, 22.0, 40, 0, 50)
    
    def _create_quantization_config(self, model_type: ModelType) -> BitsAndBytesConfig:
        """Create optimized quantization config for each model type"""
        
        if model_type == ModelType.CODESTRAL:
            # Use 8-bit for largest model to preserve quality
            return BitsAndBytesConfig(
                load_in_8bit=True,
                bnb_8bit_compute_dtype=torch.float16,
                bnb_8bit_use_double_quant=True
            )
        else:
            # Use 4-bit for smaller models
            return BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_compute_dtype=torch.float16,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_use_double_quant=True
            )
    
    async def _load_model_to_gpu(self, model_type: ModelType) -> dict:
        """Load a specific model to GPU with quantization"""
        config = self.MODEL_CONFIGS[model_type]
        
        logger.info(f"Loading {config.name} to GPU with quantization...")
        start_time = time.time()
        
        try:
            # Create quantization config
            quantization_config = self._create_quantization_config(model_type)
            
            # Load tokenizer
            tokenizer = AutoTokenizer.from_pretrained(
                config.hf_model_id,
                trust_remote_code=True
            )
            
            # Load model with quantization
            model = AutoModelForCausalLM.from_pretrained(
                config.hf_model_id,
                quantization_config=quantization_config,
                device_map="auto",
                torch_dtype=torch.float16,
                trust_remote_code=True,
                low_cpu_mem_usage=True
            )
            
            # Create pipeline for easier inference
            pipe = pipeline(
                "text-generation",
                model=model,
                tokenizer=tokenizer,
                max_new_tokens=config.max_new_tokens,
                temperature=config.temperature,
                do_sample=True,
                device_map="auto"
            )
            
            load_time = time.time() - start_time
            logger.info(f"✅ {config.name} loaded in {load_time:.1f}s")
            
            return {
                "model": model,
                "tokenizer": tokenizer,
                "pipeline": pipe,
                "config": config,
                "load_time": load_time,
                "last_used": time.time()
            }
            
        except Exception as e:
            logger.error(f"❌ Failed to load {config.name}: {e}")
            raise
    
    def _calculate_memory_usage(self) -> float:
        """Calculate current VRAM usage of loaded models"""
        if not TORCH_AVAILABLE:
            return 0.0
            
        try:
            return torch.cuda.memory_allocated() / (1024**3)  # GB
        except:
            return 0.0
    
    def _should_unload_model(self, model_type: ModelType) -> bool:
        """Determine if a model should be unloaded based on priority and usage"""
        gpu_status = self.get_gpu_status()
        
        # Unload if temperature too high
        if gpu_status.temperature_c > self.temp_throttle_threshold:
            return True
            
        # Unload if VRAM usage too high
        if gpu_status.used_vram_gb > self.vram_limit_gb:
            return True
            
        # Unload least recently used low-priority model
        if len(self.loaded_models) >= self.max_concurrent_models:
            config = self.MODEL_CONFIGS[model_type]
            return config.priority > 2  # Unload lower priority models
            
        return False
    
    async def _unload_model(self, model_type: ModelType):
        """Unload a model from GPU memory"""
        if model_type not in self.loaded_models:
            return
            
        config = self.MODEL_CONFIGS[model_type]
        logger.info(f"Unloading {config.name} from GPU...")
        
        # Delete model references
        model_data = self.loaded_models.pop(model_type)
        del model_data["model"]
        del model_data["tokenizer"] 
        del model_data["pipeline"]
        del model_data
        
        # Force garbage collection and clear CUDA cache
        gc.collect()
        if TORCH_AVAILABLE:
            torch.cuda.empty_cache()
            
        logger.info(f"✅ {config.name} unloaded")
    
    async def get_model(self, model_type: ModelType) -> dict:
        """Get a model, loading it if necessary"""
        async with self.loading_locks[model_type]:
            # Check if model already loaded
            if model_type in self.loaded_models:
                self.loaded_models[model_type]["last_used"] = time.time()
                self.usage_stats[model_type] += 1
                return self.loaded_models[model_type]
            
            # Check GPU status before loading
            gpu_status = self.get_gpu_status()
            logger.info(f"GPU Status: {gpu_status.used_vram_gb:.1f}GB used, {gpu_status.temperature_c}°C")
            
            # Check if we need to unload models first
            config = self.MODEL_CONFIGS[model_type]
            estimated_total = gpu_status.used_vram_gb + config.estimated_vram_gb
            
            if estimated_total > self.vram_limit_gb:
                # Find lowest priority model to unload
                candidates = [
                    (mt, self.MODEL_CONFIGS[mt].priority, self.last_used[mt]) 
                    for mt in self.loaded_models.keys()
                ]
                
                if candidates:
                    # Sort by priority (higher number = lower priority) then by last used
                    candidates.sort(key=lambda x: (x[1], x[2]))
                    model_to_unload = candidates[-1][0]
                    await self._unload_model(model_to_unload)
            
            # Load the requested model
            model_data = await self._load_model_to_gpu(model_type)
            self.loaded_models[model_type] = model_data
            self.usage_stats[model_type] += 1
            
            return model_data
    
    async def thermal_check(self) -> bool:
        """Check if GPU temperature is safe for continued operation"""
        gpu_status = self.get_gpu_status()
        
        if gpu_status.temperature_c > self.temp_throttle_threshold:
            logger.warning(f"🌡️ GPU temperature high: {gpu_status.temperature_c}°C. Cooling...")
            
            # Unload least critical model
            if self.loaded_models:
                lowest_priority = max(
                    self.loaded_models.keys(),
                    key=lambda mt: self.MODEL_CONFIGS[mt].priority
                )
                await self._unload_model(lowest_priority)
                
            # Wait for cooling
            await asyncio.sleep(30)
            return False
            
        return True
    
    async def optimize_model_loading(self):
        """Optimize which models to keep loaded based on usage patterns"""
        # Sort models by usage frequency
        usage_sorted = sorted(
            self.usage_stats.items(),
            key=lambda x: x[1],
            reverse=True
        )
        
        # Keep top 2-3 most used models loaded
        keep_loaded = [mt for mt, _ in usage_sorted[:self.max_concurrent_models]]
        
        # Unload unused models
        for model_type in list(self.loaded_models.keys()):
            if model_type not in keep_loaded:
                await self._unload_model(model_type)
        
        logger.info(f"Optimized loading: keeping {keep_loaded}")
    
    async def preload_common_models(self):
        """Pre-load the most commonly used models"""
        # Load security scanner (highest priority)
        await self.get_model(ModelType.DEEPSEEK)
        
        # Load logic analyzer
        await self.get_model(ModelType.STARCODER)
        
        logger.info("Common models preloaded")
    
    def get_status_report(self) -> dict:
        """Get comprehensive status report"""
        gpu_status = self.get_gpu_status()
        
        return {
            "gpu": {
                "model": "RTX 3090",
                "vram_total_gb": gpu_status.total_vram_gb,
                "vram_used_gb": gpu_status.used_vram_gb,
                "vram_free_gb": gpu_status.free_vram_gb,
                "temperature_c": gpu_status.temperature_c,
                "utilization": gpu_status.utilization_percent,
                "power_draw_w": gpu_status.power_draw_w
            },
            "models": {
                "loaded": list(self.loaded_models.keys()),
                "count": len(self.loaded_models),
                "max_concurrent": self.max_concurrent_models
            },
            "usage_stats": self.usage_stats,
            "memory_limit_gb": self.vram_limit_gb,
            "thermal_safe": gpu_status.temperature_c < self.temp_throttle_threshold
        }
    
    async def cleanup(self):
        """Clean up all resources"""
        logger.info("Cleaning up GPU resources...")
        
        for model_type in list(self.loaded_models.keys()):
            await self._unload_model(model_type)
        
        gc.collect()
        if TORCH_AVAILABLE:
            torch.cuda.empty_cache()
        
        logger.info("GPU cleanup complete")

# Example usage for chain review integration
async def demo_concurrent_loading():
    """Demonstrate concurrent model loading on RTX 3090"""
    manager = RTX3090ModelManager(max_concurrent_models=3)
    
    try:
        print("🚀 Starting concurrent model loading demo...")
        print(f"Initial status: {manager.get_status_report()}")
        
        # Load models for different review stages
        print("\n📥 Loading security scanner...")
        deepseek = await manager.get_model(ModelType.DEEPSEEK)
        
        print("\n📥 Loading logic analyzer...")  
        starcoder = await manager.get_model(ModelType.STARCODER)
        
        print("\n📥 Loading performance optimizer...")
        codellama = await manager.get_model(ModelType.CODELLAMA)
        
        print(f"\n📊 Status after loading 3 models:")
        status = manager.get_status_report()
        print(f"VRAM used: {status['gpu']['vram_used_gb']:.1f}GB / {status['gpu']['vram_total_gb']:.1f}GB")
        print(f"Temperature: {status['gpu']['temperature_c']}°C")
        print(f"Models loaded: {status['models']['loaded']}")
        
        # Try loading 4th model (should trigger unloading)
        print("\n📥 Loading style polisher (should trigger model management)...")
        codestral = await manager.get_model(ModelType.CODESTRAL)
        
        print(f"\n📊 Final status:")
        final_status = manager.get_status_report()
        print(f"VRAM used: {final_status['gpu']['vram_used_gb']:.1f}GB")
        print(f"Models loaded: {final_status['models']['loaded']}")
        
    finally:
        await manager.cleanup()

if __name__ == "__main__":
    asyncio.run(demo_concurrent_loading())