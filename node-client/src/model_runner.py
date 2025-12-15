"""
Model Runner Abstraction
Supports multiple model runners: Ollama, LLM, Transformers, etc.
"""
import subprocess
import json
import requests
from typing import Dict, Any, Optional, List
import os

class ModelRunner:
    """Base class for model runners"""
    
    def __init__(self, runner_type: str, version: Optional[str] = None):
        self.runner_type = runner_type
        self.version = version
    
    def is_available(self) -> bool:
        """Check if this runner is available"""
        raise NotImplementedError
    
    def load_model(self, model_path: str, model_name: str) -> bool:
        """Load a model"""
        raise NotImplementedError
    
    def generate(self, messages: List[Dict[str, str]], temperature: float = 0.7, 
                 max_tokens: Optional[int] = None, model: Optional[str] = None) -> Dict[str, Any]:
        """Generate a response"""
        raise NotImplementedError


class OllamaRunner(ModelRunner):
    """Ollama model runner (cross-platform)"""
    
    def __init__(self, version: Optional[str] = None):
        super().__init__("ollama", version)
        self.base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    
    def is_available(self) -> bool:
        """Check if Ollama is available"""
        try:
            response = requests.get(f"{self.base_url}/api/tags", timeout=5)
            return response.status_code == 200
        except:
            return False
    
    def load_model(self, model_path: str, model_name: str) -> bool:
        """Pull model in Ollama"""
        try:
            # Ollama uses model names, not paths
            # If model_path is a name, use it; otherwise extract name
            model = model_name if model_name else os.path.basename(model_path)
            
            response = requests.post(
                f"{self.base_url}/api/pull",
                json={"name": model},
                timeout=300
            )
            return response.status_code == 200
        except Exception as e:
            print(f"Error loading model in Ollama: {e}")
            return False
    
    def generate(self, messages: List[Dict[str, str]], temperature: float = 0.7,
                 max_tokens: Optional[int] = None, model: Optional[str] = None) -> Dict[str, Any]:
        """Generate using Ollama"""
        # Extract model name from parameter, first message, or use default
        if model:
            model_name = model
        elif messages and isinstance(messages[0], dict) and "model" in messages[0]:
            model_name = messages[0]["model"]
        else:
            # Try to get first available model, fallback to mistral:instruct
            try:
                response = requests.get(f"{self.base_url}/api/tags", timeout=5)
                if response.status_code == 200:
                    models_data = response.json()
                    available_models = models_data.get("models", [])
                    if available_models:
                        # Use first available model
                        model_name = available_models[0].get("name", "mistral:instruct")
                    else:
                        model_name = "mistral:instruct"
                else:
                    model_name = "mistral:instruct"
            except:
                model_name = "mistral:instruct"  # Default model
        
        # Filter out model specification from messages, keep only role/content
        ollama_messages = []
        for msg in messages:
            if isinstance(msg, dict) and msg.get("role") != "model":
                # Extract role and content only (exclude model field)
                ollama_msg = {
                    "role": msg.get("role", "user"),
                    "content": msg.get("content", "")
                }
                ollama_messages.append(ollama_msg)
        
        payload = {
            "model": model_name,
            "messages": ollama_messages,
            "stream": False,
            "options": {
                "temperature": temperature
            }
        }
        
        if max_tokens:
            payload["options"]["num_predict"] = max_tokens
        
        try:
            response = requests.post(
                f"{self.base_url}/api/chat",
                json=payload,
                timeout=120
            )
            response.raise_for_status()
            result = response.json()
            
            return {
                "content": result.get("message", {}).get("content", ""),
                "model": model_name,
                "usage": result.get("eval_count", 0) + result.get("prompt_eval_count", 0)
            }
        except requests.exceptions.HTTPError as e:
            if e.response and e.response.status_code == 404:
                # Model not found, try to use first available model
                print(f"Model {model_name} not found (404), trying to find available model...", flush=True)
                try:
                    response = requests.get(f"{self.base_url}/api/tags", timeout=5)
                    if response.status_code == 200:
                        models_data = response.json()
                        available_models = models_data.get("models", [])
                        if available_models:
                            # Prefer mistral:instruct if available, otherwise use first
                            fallback_model = None
                            for m in available_models:
                                if m.get("name") == "mistral:instruct":
                                    fallback_model = "mistral:instruct"
                                    break
                            if not fallback_model:
                                fallback_model = available_models[0].get("name")
                            
                            print(f"Using fallback model: {fallback_model}", flush=True)
                            payload["model"] = fallback_model
                            # Retry with fallback model
                            response = requests.post(
                                f"{self.base_url}/api/chat",
                                json=payload,
                                timeout=120
                            )
                            response.raise_for_status()
                            result = response.json()
                            return {
                                "content": result.get("message", {}).get("content", ""),
                                "model": fallback_model,
                                "usage": result.get("eval_count", 0) + result.get("prompt_eval_count", 0)
                            }
                        else:
                            raise Exception(f"Model {model_name} not found and no available models in Ollama")
                    else:
                        raise Exception(f"Model {model_name} not found and could not fetch available models")
                except Exception as fallback_error:
                    # If fallback fails, raise the original error
                    raise Exception(f"Ollama generation error: {e}. Fallback attempt failed: {fallback_error}")
            raise Exception(f"Ollama generation error: {e}")
        except Exception as e:
            # Check if it's a 404 error in the exception message
            error_str = str(e)
            if "404" in error_str or "Not Found" in error_str:
                print(f"Model {model_name} not found (detected in error), trying to find available model...", flush=True)
                try:
                    response = requests.get(f"{self.base_url}/api/tags", timeout=5)
                    if response.status_code == 200:
                        models_data = response.json()
                        available_models = models_data.get("models", [])
                        if available_models:
                            # Prefer mistral:instruct if available, otherwise use first
                            fallback_model = None
                            for m in available_models:
                                if m.get("name") == "mistral:instruct":
                                    fallback_model = "mistral:instruct"
                                    break
                            if not fallback_model:
                                fallback_model = available_models[0].get("name")
                            
                            print(f"Using fallback model: {fallback_model}", flush=True)
                            payload["model"] = fallback_model
                            # Retry with fallback model
                            response = requests.post(
                                f"{self.base_url}/api/chat",
                                json=payload,
                                timeout=120
                            )
                            response.raise_for_status()
                            result = response.json()
                            return {
                                "content": result.get("message", {}).get("content", ""),
                                "model": fallback_model,
                                "usage": result.get("eval_count", 0) + result.get("prompt_eval_count", 0)
                            }
                        else:
                            raise Exception(f"Model {model_name} not found and no available models in Ollama")
                    else:
                        raise Exception(f"Model {model_name} not found and could not fetch available models")
                except Exception as fallback_error:
                    # If fallback fails, raise the original error
                    raise Exception(f"Ollama generation error: {e}. Fallback attempt failed: {fallback_error}")
            raise Exception(f"Ollama generation error: {e}")


class LLMRunner(ModelRunner):
    """LLM runner (Linux, by Simon Willison)"""
    
    def __init__(self, version: Optional[str] = None):
        super().__init__("llm", version)
    
    def is_available(self) -> bool:
        """Check if LLM is available"""
        try:
            result = subprocess.run(
                ["llm", "--version"],
                capture_output=True,
                timeout=5
            )
            return result.returncode == 0
        except:
            return False
    
    def load_model(self, model_path: str, model_name: str) -> bool:
        """LLM doesn't need explicit loading"""
        return True
    
    def generate(self, messages: List[Dict[str, str]], temperature: float = 0.7,
                 max_tokens: Optional[int] = None, model: Optional[str] = None) -> Dict[str, Any]:
        """Generate using LLM"""
        # Extract user messages
        user_messages = [msg["content"] for msg in messages if msg.get("role") == "user"]
        prompt = "\n".join(user_messages)
        
        # Use provided model or default
        model_name = model or "gpt-4"
        
        # Build LLM command
        cmd = ["llm", "-m", model_name, prompt]
        
        if temperature != 0.7:
            cmd.extend(["-t", str(temperature)])
        
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=120
            )
            
            if result.returncode != 0:
                raise Exception(f"LLM error: {result.stderr}")
            
            return {
                "content": result.stdout.strip(),
                "model": model_name,
                "usage": len(prompt) + len(result.stdout)
            }
        except Exception as e:
            raise Exception(f"LLM generation error: {e}")


class TransformersRunner(ModelRunner):
    """HuggingFace Transformers runner (cross-platform)"""
    
    def __init__(self, version: Optional[str] = None):
        super().__init__("transformers", version)
        self.model = None
        self.tokenizer = None
    
    def is_available(self) -> bool:
        """Check if transformers is available"""
        try:
            import transformers
            import torch
            return True
        except ImportError:
            return False
    
    def load_model(self, model_path: str, model_name: str) -> bool:
        """Load model using transformers"""
        try:
            from transformers import AutoModelForCausalLM, AutoTokenizer
            import torch
            
            model_id = model_name if model_name else model_path
            
            self.tokenizer = AutoTokenizer.from_pretrained(model_id)
            self.model = AutoModelForCausalLM.from_pretrained(
                model_id,
                torch_dtype=torch.float16 if torch.cuda.is_available() else torch.float32,
                device_map="auto" if torch.cuda.is_available() else None
            )
            
            return True
        except Exception as e:
            print(f"Error loading model with transformers: {e}")
            return False
    
    def generate(self, messages: List[Dict[str, str]], temperature: float = 0.7,
                 max_tokens: Optional[int] = None, model: Optional[str] = None) -> Dict[str, Any]:
        """Generate using transformers"""
        if not self.model or not self.tokenizer:
            raise Exception("Model not loaded")
        
        # Convert messages to prompt
        prompt = ""
        for msg in messages:
            role = msg.get("role", "user")
            content = msg.get("content", "")
            if role == "user":
                prompt += f"User: {content}\n"
            elif role == "assistant":
                prompt += f"Assistant: {content}\n"
        
        prompt += "Assistant: "
        
        # Tokenize
        inputs = self.tokenizer(prompt, return_tensors="pt")
        
        # Generate
        with torch.no_grad():
            outputs = self.model.generate(
                inputs.input_ids,
                max_length=max_tokens or 512,
                temperature=temperature,
                do_sample=temperature > 0,
                pad_token_id=self.tokenizer.eos_token_id
            )
        
        # Decode
        generated_text = self.tokenizer.decode(outputs[0], skip_special_tokens=True)
        response = generated_text[len(prompt):].strip()
        
        return {
            "content": response,
            "model": "transformers",
            "usage": len(outputs[0])
        }


def get_model_runner(runner_type: str, version: Optional[str] = None) -> Optional[ModelRunner]:
    """Factory function to get appropriate model runner"""
    if runner_type == "ollama":
        return OllamaRunner(version)
    elif runner_type == "llm":
        return LLMRunner(version)
    elif runner_type == "transformers":
        return TransformersRunner(version)
    else:
        return None

