"""
Ollama Manager - Helper script to manage Ollama models and status
Can be called from Electron app via IPC
"""
import sys
import json
import requests
import subprocess
import shutil
from typing import Dict, Any, Optional, List

OLLAMA_BASE_URL = "http://localhost:11434"

def check_ollama_installed() -> bool:
    """Check if Ollama is installed"""
    return shutil.which("ollama") is not None

def check_ollama_running() -> bool:
    """Check if Ollama server is running"""
    try:
        response = requests.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=2)
        return response.status_code == 200
    except:
        return False

def get_ollama_version() -> Optional[str]:
    """Get Ollama version"""
    try:
        result = subprocess.run(
            ["ollama", "--version"],
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except:
        pass
    return None

def list_models() -> List[Dict[str, Any]]:
    """List all available Ollama models"""
    try:
        response = requests.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=5)
        if response.status_code == 200:
            data = response.json()
            models = []
            for model in data.get("models", []):
                models.append({
                    "name": model.get("name", ""),
                    "size": model.get("size", 0),
                    "modified_at": model.get("modified_at", ""),
                    "digest": model.get("digest", "")
                })
            return models
    except Exception as e:
        print(f"Error listing models: {e}", file=sys.stderr)
    return []

def pull_model(model_name: str) -> Dict[str, Any]:
    """Pull/download a model"""
    try:
        response = requests.post(
            f"{OLLAMA_BASE_URL}/api/pull",
            json={"name": model_name},
            stream=True,
            timeout=300
        )
        if response.status_code == 200:
            return {"success": True, "message": f"Model {model_name} pulled successfully"}
        else:
            return {"success": False, "message": f"Failed to pull model: {response.status_code}"}
    except Exception as e:
        return {"success": False, "message": str(e)}

def delete_model(model_name: str) -> Dict[str, Any]:
    """Delete a model"""
    try:
        response = requests.delete(
            f"{OLLAMA_BASE_URL}/api/delete",
            json={"name": model_name},
            timeout=30
        )
        if response.status_code == 200:
            return {"success": True, "message": f"Model {model_name} deleted successfully"}
        else:
            return {"success": False, "message": f"Failed to delete model: {response.status_code}"}
    except Exception as e:
        return {"success": False, "message": str(e)}

def get_ollama_info() -> Dict[str, Any]:
    """Get comprehensive Ollama information"""
    installed = check_ollama_installed()
    running = check_ollama_running() if installed else False
    version = get_ollama_version() if installed else None
    models = list_models() if running else []
    
    return {
        "installed": installed,
        "running": running,
        "version": version,
        "models": models,
        "model_count": len(models)
    }

def main():
    """Main entry point for command-line usage"""
    if len(sys.argv) < 2:
        print(json.dumps({"error": "No command specified"}), file=sys.stderr)
        sys.exit(1)
    
    command = sys.argv[1]
    
    try:
        if command == "info":
            result = get_ollama_info()
            print(json.dumps(result))
        
        elif command == "list":
            models = list_models()
            print(json.dumps({"models": models}))
        
        elif command == "pull":
            if len(sys.argv) < 3:
                print(json.dumps({"error": "Model name required"}), file=sys.stderr)
                sys.exit(1)
            result = pull_model(sys.argv[2])
            print(json.dumps(result))
        
        elif command == "delete":
            if len(sys.argv) < 3:
                print(json.dumps({"error": "Model name required"}), file=sys.stderr)
                sys.exit(1)
            result = delete_model(sys.argv[2])
            print(json.dumps(result))
        
        else:
            print(json.dumps({"error": f"Unknown command: {command}"}), file=sys.stderr)
            sys.exit(1)
    
    except Exception as e:
        print(json.dumps({"error": str(e)}), file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()


