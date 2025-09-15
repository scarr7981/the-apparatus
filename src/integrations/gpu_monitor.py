#!/usr/bin/env python3
"""
GPU Monitor for Ollama Chain Review System
Tracks RTX 3090 VRAM usage and temperature
"""

import subprocess
import json
import logging
from typing import Dict, Any

logger = logging.getLogger(__name__)

class GPUMonitor:
    """Monitor GPU usage for the chain review system"""
    
    def __init__(self):
        self.gpu_available = self._check_nvidia_smi()
    
    def _check_nvidia_smi(self) -> bool:
        """Check if nvidia-smi is available"""
        try:
            subprocess.run(['nvidia-smi', '--version'], 
                         capture_output=True, check=True)
            return True
        except (subprocess.CalledProcessError, FileNotFoundError):
            logger.warning("nvidia-smi not available - GPU monitoring disabled")
            return False
    
    def get_gpu_status(self) -> Dict[str, Any]:
        """Get current GPU status"""
        if not self.gpu_available:
            return {
                "available": False,
                "message": "GPU monitoring not available"
            }
        
        try:
            # Run nvidia-smi to get GPU info
            result = subprocess.run([
                'nvidia-smi', 
                '--query-gpu=name,memory.used,memory.total,temperature.gpu,utilization.gpu',
                '--format=csv,noheader,nounits'
            ], capture_output=True, text=True, check=True)
            
            lines = result.stdout.strip().split('\n')
            if not lines or not lines[0]:
                return {"available": False, "message": "No GPU data"}
            
            # Parse first GPU (RTX 3090)
            gpu_data = lines[0].split(', ')
            if len(gpu_data) >= 5:
                name = gpu_data[0].strip()
                memory_used = int(gpu_data[1])
                memory_total = int(gpu_data[2])
                temperature = int(gpu_data[3])
                utilization = int(gpu_data[4])
                
                return {
                    "available": True,
                    "name": name,
                    "memory_used_mb": memory_used,
                    "memory_total_mb": memory_total,
                    "memory_used_gb": round(memory_used / 1024, 1),
                    "memory_total_gb": round(memory_total / 1024, 1),
                    "memory_usage_percent": round((memory_used / memory_total) * 100, 1),
                    "temperature_c": temperature,
                    "utilization_percent": utilization,
                    "memory_available_gb": round((memory_total - memory_used) / 1024, 1)
                }
            
        except Exception as e:
            logger.error(f"Error getting GPU status: {e}")
            return {
                "available": False,
                "error": str(e)
            }
        
        return {"available": False, "message": "Could not parse GPU data"}
    
    def get_model_memory_estimate(self, model_name: str) -> float:
        """Estimate memory usage for different models (in GB)"""
        memory_estimates = {
            "deepseek-coder:33b": 20.0,
            "deepseek-coder:6.7b": 4.2,
            "starcoder2:7b": 4.5,
            "codellama:13b": 8.0,
            "codellama:34b": 22.0,
            "codestral:7b": 4.5,
            "codestral:22b": 14.0
        }
        
        return memory_estimates.get(model_name, 8.0)  # Default 8GB
    
    def can_load_model(self, model_name: str) -> Dict[str, Any]:
        """Check if there's enough VRAM to load a model"""
        gpu_status = self.get_gpu_status()
        
        if not gpu_status.get("available"):
            return {
                "can_load": False,
                "reason": "GPU monitoring not available"
            }
        
        required_memory = self.get_model_memory_estimate(model_name)
        available_memory = gpu_status.get("memory_available_gb", 0)
        
        can_load = available_memory >= required_memory
        
        return {
            "can_load": can_load,
            "required_gb": required_memory,
            "available_gb": available_memory,
            "current_usage_gb": gpu_status.get("memory_used_gb", 0),
            "total_gb": gpu_status.get("memory_total_gb", 24),
            "reason": "Sufficient VRAM" if can_load else f"Need {required_memory}GB, only {available_memory}GB available"
        }
    
    def print_status(self):
        """Print formatted GPU status"""
        status = self.get_gpu_status()
        
        if not status.get("available"):
            print("🚫 GPU Status: Not Available")
            print(f"   Reason: {status.get('message', 'Unknown')}")
            return
        
        print("🎮 GPU Status:")
        print(f"   Name: {status['name']}")
        print(f"   VRAM: {status['memory_used_gb']:.1f}GB / {status['memory_total_gb']:.1f}GB ({status['memory_usage_percent']:.1f}%)")
        print(f"   Available: {status['memory_available_gb']:.1f}GB")
        print(f"   Temperature: {status['temperature_c']}°C")
        print(f"   Utilization: {status['utilization_percent']}%")

def main():
    """CLI for GPU monitoring"""
    monitor = GPUMonitor()
    monitor.print_status()
    
    # Test model loading capacity
    models_to_test = [
        "deepseek-coder:33b",
        "deepseek-coder:6.7b", 
        "starcoder2:7b",
        "codellama:13b"
    ]
    
    print("\n🔍 Model Loading Capacity:")
    for model in models_to_test:
        check = monitor.can_load_model(model)
        status = "✅" if check["can_load"] else "❌"
        print(f"   {status} {model}: {check['reason']}")

if __name__ == "__main__":
    main()