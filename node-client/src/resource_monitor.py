import psutil
import platform
import os
from typing import Dict, Any, Optional
import subprocess
import shutil

class ResourceMonitor:
    @staticmethod
    def get_operating_system() -> str:
        """Get operating system name normalized"""
        system = platform.system().lower()
        if system == "windows":
            return "windows"
        elif system == "linux":
            return "linux"
        elif system == "darwin":
            return "macos"
        else:
            return "unknown"
    
    @staticmethod
    def detect_model_runner() -> tuple[Optional[str], Optional[str]]:
        """Detect available model runner and version"""
        # Check for Ollama (cross-platform) - check if it's installed AND running
        ollama_path = shutil.which("ollama")
        if ollama_path:
            try:
                # First check if Ollama server is running
                import requests
                ollama_url = os.getenv("OLLAMA_HOST", "http://localhost:11434")
                try:
                    response = requests.get(f"{ollama_url}/api/tags", timeout=2)
                    if response.status_code == 200:
                        # Ollama is running, get version
                        result = subprocess.run(
                            ["ollama", "--version"],
                            capture_output=True,
                            text=True,
                            timeout=5
                        )
                        if result.returncode == 0:
                            version = result.stdout.strip() or "unknown"
                            # Try to get more detailed version from API
                            try:
                                version_resp = requests.get(f"{ollama_url}/api/version", timeout=2)
                                if version_resp.status_code == 200:
                                    version_data = version_resp.json()
                                    version = version_data.get("version", version)
                            except:
                                pass
                            return "ollama", version
                except:
                    # Ollama installed but not running
                    pass
                
                # Check if ollama command works (installed but maybe not running)
                result = subprocess.run(
                    ["ollama", "--version"],
                    capture_output=True,
                    text=True,
                    timeout=5
                )
                if result.returncode == 0:
                    version = result.stdout.strip() or "unknown"
                    return "ollama", version
            except (FileNotFoundError, subprocess.TimeoutExpired, Exception) as e:
                pass
        
        # Check for LLM (Linux, by Simon Willison)
        llm_path = shutil.which("llm")
        if llm_path:
            try:
                result = subprocess.run(
                    ["llm", "--version"],
                    capture_output=True,
                    text=True,
                    timeout=5
                )
                if result.returncode == 0:
                    version = result.stdout.strip() or "unknown"
                    return "llm", version
            except (FileNotFoundError, subprocess.TimeoutExpired, Exception):
                pass
        
        # Check for Python transformers (if available)
        try:
            import transformers
            return "transformers", transformers.__version__
        except ImportError:
            pass
        
        # Default: use transformers if Python is available
        # (will be installed as dependency)
        return "transformers", None
    
    @staticmethod
    def get_cpu_info() -> Dict[str, Any]:
        """Get CPU information"""
        return {
            "cores": psutil.cpu_count(logical=False),
            "logical_cores": psutil.cpu_count(logical=True),
            "usage_percent": psutil.cpu_percent(interval=1),
            "frequency": psutil.cpu_freq()._asdict() if psutil.cpu_freq() else None
        }
    
    @staticmethod
    def get_memory_info() -> Dict[str, Any]:
        """Get memory information"""
        mem = psutil.virtual_memory()
        return {
            "total": mem.total,
            "available": mem.available,
            "used": mem.used,
            "percent": mem.percent
        }
    
    @staticmethod
    def get_gpu_info() -> Optional[Dict[str, Any]]:
        """Get GPU information (NVIDIA only for now)"""
        try:
            # Try nvidia-smi
            result = subprocess.run(
                ["nvidia-smi", "--query-gpu=name,memory.total,memory.free,memory.used", 
                 "--format=csv,noheader,nounits"],
                capture_output=True,
                text=True,
                timeout=5
            )
            if result.returncode == 0:
                gpus = []
                for line in result.stdout.strip().split('\n'):
                    if line:
                        parts = [p.strip() for p in line.split(',')]
                        if len(parts) >= 4:
                            gpus.append({
                                "name": parts[0],
                                "memory_total_mb": int(parts[1]),
                                "memory_free_mb": int(parts[2]),
                                "memory_used_mb": int(parts[3])
                            })
                return {"gpus": gpus, "count": len(gpus)} if gpus else None
        except (FileNotFoundError, subprocess.TimeoutExpired, Exception):
            pass
        return None
    
    @staticmethod
    def get_disk_info() -> Dict[str, Any]:
        """Get disk information"""
        disk = psutil.disk_usage('/')
        return {
            "total": disk.total,
            "used": disk.used,
            "free": disk.free,
            "percent": disk.percent
        }
    
    @staticmethod
    def get_available_models() -> Optional[Dict[str, Any]]:
        """Get list of available models from detected runner"""
        model_runner, _ = ResourceMonitor.detect_model_runner()
        
        if model_runner == "ollama":
            try:
                import requests
                ollama_url = os.getenv("OLLAMA_HOST", "http://localhost:11434")
                response = requests.get(f"{ollama_url}/api/tags", timeout=5)
                if response.status_code == 200:
                    data = response.json()
                    models = [model.get("name", "") for model in data.get("models", [])]
                    return {
                        "runner": "ollama",
                        "models": models,
                        "count": len(models)
                    }
            except:
                pass
        
        elif model_runner == "llm":
            try:
                result = subprocess.run(
                    ["llm", "models", "list"],
                    capture_output=True,
                    text=True,
                    timeout=10
                )
                if result.returncode == 0:
                    models = [line.strip() for line in result.stdout.split('\n') if line.strip()]
                    return {
                        "runner": "llm",
                        "models": models,
                        "count": len(models)
                    }
            except:
                pass
        
        return None
    
    @staticmethod
    def get_resource_info() -> Dict[str, Any]:
        """Get comprehensive resource information"""
        os_name = ResourceMonitor.get_operating_system()
        model_runner, runner_version = ResourceMonitor.detect_model_runner()
        
        info = {
            "cpu": ResourceMonitor.get_cpu_info(),
            "memory": ResourceMonitor.get_memory_info(),
            "disk": ResourceMonitor.get_disk_info(),
            "platform": platform.system(),
            "platform_version": platform.version(),
            "operating_system": os_name,
            "model_runner_type": model_runner,
            "model_runner_version": runner_version,
        }
        
        gpu_info = ResourceMonitor.get_gpu_info()
        if gpu_info:
            info["gpu"] = gpu_info
        
        # Get available models
        available_models = ResourceMonitor.get_available_models()
        if available_models:
            info["available_models"] = available_models
        
        return info

