"""
Node Core Executor
Efficient execution of all job types on nodes
"""

import asyncio
import logging
from typing import Dict, Any, Optional
from concurrent.futures import ThreadPoolExecutor
import time
import os
import httpx

logger = logging.getLogger(__name__)

class NodeCoreExecutor:
    """
    Node-side core executor:
    - Handles all execution types
    - Fast and efficient
    - Resource management
    - Model/tool caching
    """
    
    def __init__(self, coordinator_client, ipfs_client):
        self.coordinator = coordinator_client
        self.ipfs = ipfs_client
        
        # Caches
        self.model_cache: Dict[str, Any] = {}  # model_id -> loaded model
        self.tool_cache: Dict[str, Any] = {}   # tool_id -> loaded tool
        
        # Resource tracking
        self.running_jobs: Dict[str, Dict[str, Any]] = {}  # job_id -> job info
        self.execution_pool = ThreadPoolExecutor(max_workers=10)
        
        # Execution handlers
        self.handlers = {
            "inference": self._execute_inference,
            "tool_execution": self._execute_tool,
            "tool": self._execute_tool,
            "training": self._execute_training,
            "finetune": self._execute_training,
        }
    
    async def execute(self, job: Dict[str, Any]) -> Dict[str, Any]:
        """Execute any job type"""
        job_id = job.get("id")
        job_type = job.get("type", "test")
        
        logger.info(f"Node executing job {job_id} of type {job_type}")
        
        # Track job
        self.running_jobs[job_id] = {
            "job": job,
            "started_at": time.time(),
            "status": "running"
        }
        
        try:
            # Get handler
            handler = self.handlers.get(job_type)
            if not handler:
                raise ValueError(f"Unknown job type: {job_type}")
            
            # Execute
            result = await handler(job)
            
            # Update tracking
            self.running_jobs[job_id]["status"] = "completed"
            self.running_jobs[job_id]["result"] = result
            
            return result
        
        except Exception as e:
            logger.error(f"Job {job_id} execution error: {e}", exc_info=True)
            self.running_jobs[job_id]["status"] = "failed"
            self.running_jobs[job_id]["error"] = str(e)
            raise
    
    async def _execute_inference(self, job: Dict[str, Any]) -> Dict[str, Any]:
        """Fast inference execution"""
        config = job.get("config", {})
        model_id = config.get("model_id") or config.get("model")
        
        if not model_id:
            raise ValueError("Model ID not specified")
        
        # Check cache
        if model_id in self.model_cache:
            model = self.model_cache[model_id]
            logger.debug(f"Using cached model: {model_id}")
        else:
            # Load model (this would use existing model runner)
            from src.model_runner import get_model_runner
            resource_info = self.coordinator.get_resource_info()
            model_runner_type = resource_info.get("model_runner_type")
            model = get_model_runner(model_runner_type, resource_info.get("model_runner_version"))
            
            # Cache model
            self.model_cache[model_id] = model
            logger.info(f"Loaded and cached model: {model_id}")
        
        # Execute inference
        parameters = config.get("parameters", {})
        result = await model.generate(**parameters)
        
        return {
            "success": True,
            "result": result,
            "model_id": model_id
        }
    
    async def _execute_tool(self, job: Dict[str, Any]) -> Dict[str, Any]:
        """Fast tool execution"""
        config = job.get("config", {})
        tool_id = config.get("tool_id")
        
        if not tool_id:
            raise ValueError("Tool ID not specified")
        
        # Check cache
        if tool_id in self.tool_cache:
            tool = self.tool_cache[tool_id]
            logger.debug(f"Using cached tool: {tool_id}")
        else:
            # Load tool
            tool = await self._load_tool(tool_id)
            self.tool_cache[tool_id] = tool
            logger.info(f"Loaded and cached tool: {tool_id}")
        
        # Execute tool
        parameters = config.get("parameters", {})
        result = await tool.execute(**parameters)
        
        return {
            "success": True,
            "result": result,
            "tool_id": tool_id
        }
    
    async def _execute_training(self, job: Dict[str, Any]) -> Dict[str, Any]:
        """Fast training execution"""
        # Use existing training handler
        from src.training_handler import execute_training_job
        import os
        
        work_dir = os.path.join(self.coordinator.job_work_dir, f"training_{job.get('id')}")
        os.makedirs(work_dir, exist_ok=True)
        
        result = await execute_training_job(
            self.coordinator,
            self.ipfs,
            job,
            work_dir,
            self.coordinator.config
        )
        
        return result
    
    async def _load_tool(self, tool_id: str):
        """Load tool from backend registry"""
        try:
            # Fetch tool definition from backend
            backend_url = self.coordinator.backend_url if hasattr(self.coordinator, 'backend_url') else os.getenv("COORDINATOR_URL", "https://aiforge-backend.fly.dev")
            
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(f"{backend_url}/api/tools/{tool_id}")
                if response.status_code == 404:
                    raise ValueError(f"Tool {tool_id} not found in registry")
                response.raise_for_status()
                tool_data = response.json()
            
            # Create a tool executor instance
            from src.tool_executor import ToolExecutor as NodeToolExecutor
            tool_executor = NodeToolExecutor(backend_url)
            tool_executor.tool_definition = tool_data
            
            return tool_executor
            
        except httpx.HTTPError as e:
            logger.error(f"Failed to fetch tool {tool_id} from backend: {e}")
            raise ValueError(f"Failed to load tool {tool_id}: {str(e)}")
        except Exception as e:
            logger.error(f"Error loading tool {tool_id}: {e}", exc_info=True)
            raise
    
    def get_stats(self) -> Dict[str, Any]:
        """Get executor statistics"""
        return {
            "running_jobs": len(self.running_jobs),
            "cached_models": len(self.model_cache),
            "cached_tools": len(self.tool_cache),
            "jobs": {
                job_id: {
                    "status": info["status"],
                    "duration": time.time() - info["started_at"]
                }
                for job_id, info in self.running_jobs.items()
            }
        }

