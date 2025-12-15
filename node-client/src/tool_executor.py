"""
Tool Executor for Node Client
Handles tool execution on worker nodes
"""
import logging
import httpx
import os
from typing import Dict, Any, Optional
import json

logger = logging.getLogger(__name__)


class ToolExecutor:
    """Executes tools on worker nodes"""
    
    def __init__(self, backend_url: Optional[str] = None):
        self.backend_url = backend_url or os.getenv("COORDINATOR_URL", "https://aiforge-backend.fly.dev")
        self.tool_definition: Optional[Dict[str, Any]] = None
    
    async def execute(self, tool_id: str, parameters: Dict[str, Any]) -> Any:
        """
        Execute a tool with given parameters.
        
        Args:
            tool_id: Tool identifier
            parameters: Tool execution parameters
            
        Returns:
            Tool execution result
        """
        try:
            # If we have a tool definition, use it to execute
            if self.tool_definition:
                return await self._execute_from_definition(parameters)
            
            # Otherwise, fetch tool definition first
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(f"{self.backend_url}/api/tools/{tool_id}")
                if response.status_code == 404:
                    raise ValueError(f"Tool {tool_id} not found")
                response.raise_for_status()
                self.tool_definition = response.json()
            
            return await self._execute_from_definition(parameters)
            
        except httpx.HTTPError as e:
            logger.error(f"HTTP error executing tool {tool_id}: {e}")
            raise Exception(f"Failed to execute tool: {str(e)}")
        except Exception as e:
            logger.error(f"Error executing tool {tool_id}: {e}", exc_info=True)
            raise
    
    async def _execute_from_definition(self, parameters: Dict[str, Any]) -> Any:
        """
        Execute tool based on its definition.
        
        This is a simplified executor that handles common tool types.
        For more complex tools, this would load and execute the actual tool code.
        """
        if not self.tool_definition:
            raise ValueError("Tool definition not available")
        
        tool_schema = self.tool_definition.get("schema", {})
        execution_type = tool_schema.get("type", "function")
        
        # Validate parameters against schema
        if "function" in tool_schema:
            func_schema = tool_schema["function"]
            params_schema = func_schema.get("parameters", {})
            required = params_schema.get("required", [])
            
            # Check required parameters
            for param in required:
                if param not in parameters:
                    raise ValueError(f"Missing required parameter: {param}")
        
        # For now, return a placeholder result
        # In a full implementation, this would:
        # 1. Load the tool's execution code (Python script, container, etc.)
        # 2. Execute it with the parameters
        # 3. Return the result
        
        # Check if tool has a custom execution handler
        execution_handler = self.tool_definition.get("execution_handler")
        if execution_handler:
            # Execute custom handler (could be a Python function, script path, etc.)
            return await self._execute_custom_handler(execution_handler, parameters)
        
        # Default: Return parameters as result (placeholder)
        # In production, this would execute the actual tool logic
        logger.info(f"Executing tool with parameters: {parameters}")
        
        # For tools that are registered but don't have custom handlers,
        # we return a structured response indicating the tool was called
        return {
            "status": "executed",
            "tool_id": self.tool_definition.get("tool_id"),
            "parameters": parameters,
            "message": "Tool execution completed (placeholder - implement custom handler for actual execution)"
        }
    
    async def _execute_custom_handler(self, handler: str, parameters: Dict[str, Any]) -> Any:
        """
        Execute a custom tool handler.
        
        Handlers can be:
        - Python function paths (module.function) - e.g., "tools.video.upscale_video"
        - Script paths - e.g., "/path/to/script.py" or "scripts/video_processor.py"
        - Container images - e.g., "docker://image:tag"
        - HTTP endpoints - e.g., "http://api.example.com/process"
        """
        import importlib
        import subprocess
        import asyncio
        import json
        import os
        from pathlib import Path
        
        handler_lower = handler.lower()
        
        # 1. HTTP Endpoint Handler
        if handler.startswith("http://") or handler.startswith("https://"):
            return await self._execute_http_handler(handler, parameters)
        
        # 2. Docker Container Handler
        elif handler.startswith("docker://"):
            return await self._execute_docker_handler(handler, parameters)
        
        # 3. Python Script Path Handler
        elif handler.endswith(".py") or "/" in handler or "\\" in handler:
            return await self._execute_script_handler(handler, parameters)
        
        # 4. Python Function Path Handler (module.function)
        elif "." in handler and not handler.startswith("/") and not handler.startswith("\\"):
            return await self._execute_python_function(handler, parameters)
        
        # Unknown handler type
        else:
            logger.error(f"Unknown handler type: {handler}")
            raise ValueError(f"Unknown handler type: {handler}. Supported: http://, docker://, .py script, or module.function")
    
    async def _execute_http_handler(self, endpoint: str, parameters: Dict[str, Any]) -> Any:
        """Execute tool via HTTP endpoint"""
        try:
            async with httpx.AsyncClient(timeout=300.0) as client:  # 5 minute timeout for video processing
                response = await client.post(
                    endpoint,
                    json=parameters,
                    headers={"Content-Type": "application/json"}
                )
                response.raise_for_status()
                return response.json()
        except httpx.HTTPError as e:
            logger.error(f"HTTP handler error: {e}")
            raise Exception(f"HTTP handler failed: {str(e)}")
    
    async def _execute_docker_handler(self, image: str, parameters: Dict[str, Any]) -> Any:
        """Execute tool via Docker container"""
        import subprocess
        import json
        
        # Extract image name (remove docker:// prefix)
        image_name = image.replace("docker://", "")
        
        try:
            # Run docker container with parameters as environment variables or JSON input
            cmd = [
                "docker", "run", "--rm",
                "-e", f"PARAMETERS={json.dumps(parameters)}",
                image_name
            ]
            
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=300  # 5 minute timeout
            )
            
            if result.returncode != 0:
                raise Exception(f"Docker execution failed: {result.stderr}")
            
            # Try to parse JSON output, otherwise return text
            try:
                return json.loads(result.stdout)
            except json.JSONDecodeError:
                return {"output": result.stdout, "status": "success"}
                
        except subprocess.TimeoutExpired:
            raise Exception("Docker execution timed out")
        except Exception as e:
            logger.error(f"Docker handler error: {e}")
            raise Exception(f"Docker handler failed: {str(e)}")
    
    async def _execute_script_handler(self, script_path: str, parameters: Dict[str, Any]) -> Any:
        """Execute Python script handler"""
        import subprocess
        import json
        import os
        from pathlib import Path
        
        # Resolve script path
        if not os.path.isabs(script_path):
            # Relative path - look in tools directory
            tools_dir = Path(__file__).parent.parent / "tools"
            script_path = tools_dir / script_path
            if not script_path.exists():
                # Try current directory
                script_path = Path(script_path)
        
        if not os.path.exists(script_path):
            raise FileNotFoundError(f"Script not found: {script_path}")
        
        try:
            # Run script with parameters as JSON input
            cmd = ["python", str(script_path)]
            
            # Pass parameters via stdin as JSON
            input_data = json.dumps(parameters).encode()
            
            result = subprocess.run(
                cmd,
                input=input_data,
                capture_output=True,
                text=True,
                timeout=300  # 5 minute timeout
            )
            
            if result.returncode != 0:
                raise Exception(f"Script execution failed: {result.stderr}")
            
            # Try to parse JSON output, otherwise return text
            try:
                return json.loads(result.stdout)
            except json.JSONDecodeError:
                return {"output": result.stdout, "status": "success"}
                
        except subprocess.TimeoutExpired:
            raise Exception("Script execution timed out")
        except Exception as e:
            logger.error(f"Script handler error: {e}")
            raise Exception(f"Script handler failed: {str(e)}")
    
    async def _execute_python_function(self, function_path: str, parameters: Dict[str, Any]) -> Any:
        """Execute Python function handler (module.function)"""
        try:
            # Split module and function name
            parts = function_path.rsplit(".", 1)
            if len(parts) != 2:
                raise ValueError(f"Invalid function path format: {function_path}. Expected: module.function")
            
            module_path, function_name = parts
            
            # Import module
            try:
                module = importlib.import_module(module_path)
            except ImportError as e:
                # Try importing from tools directory
                try:
                    from importlib.util import spec_from_file_location, module_from_spec
                    tools_dir = Path(__file__).parent.parent / "tools"
                    module_file = tools_dir / f"{module_path.replace('.', '/')}.py"
                    
                    if module_file.exists():
                        spec = spec_from_file_location(module_path, module_file)
                        module = module_from_spec(spec)
                        spec.loader.exec_module(module)
                    else:
                        raise ImportError(f"Module not found: {module_path}") from e
                except Exception as e2:
                    raise ImportError(f"Could not import module {module_path}: {e2}") from e
            
            # Get function
            if not hasattr(module, function_name):
                raise AttributeError(f"Function {function_name} not found in module {module_path}")
            
            func = getattr(module, function_name)
            
            # Check if function is async
            import inspect
            if inspect.iscoroutinefunction(func):
                result = await func(**parameters)
            else:
                # Run sync function in thread pool to avoid blocking
                import asyncio
                loop = asyncio.get_event_loop()
                result = await loop.run_in_executor(None, lambda: func(**parameters))
            
            return result
            
        except Exception as e:
            logger.error(f"Python function handler error: {e}", exc_info=True)
            raise Exception(f"Python function handler failed: {str(e)}")

