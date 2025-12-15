"""
Lightweight Platform Server
Runs on nodes using 5% of resources to serve platform API
"""
from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import uvicorn
import threading
import os
import httpx
from typing import Optional
import logging
import time

logger = logging.getLogger(__name__)

class PlatformServer:
    """Lightweight FastAPI server for platform services"""
    
    def __init__(self, port: int = 8001, coordinator_url: Optional[str] = None):
        self.port = port
        self.coordinator_url = coordinator_url or os.getenv("COORDINATOR_URL", "https://aiforge-backend.fly.dev")
        self.app = FastAPI(title="AIForge Platform Node", version="0.1.0")
        self.server_thread: Optional[threading.Thread] = None
        self.running = False
        self.server_process: Optional[uvicorn.Server] = None
        
        # Add CORS
        self.app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
        
        # Add performance optimizations
        # Use connection pooling for HTTP clients (lazy initialization)
        self._http_client: Optional[httpx.AsyncClient] = None
        
        # Register routes
        self._register_routes()
    
    def _register_routes(self):
        """Register platform API routes"""
        
        @self.app.get("/")
        async def root():
            return {
                "message": "AIForge Platform Node",
                "version": "0.1.0",
                "type": "platform_node",
                "coordinator": self.coordinator_url
            }
        
        @self.app.get("/health")
        async def health():
            return {
                "status": "healthy",
                "type": "platform_node",
                "port": self.port
            }
        
        @self.app.get("/api/v1/models")
        async def list_models(request: Request):
            """Proxy models list to main backend"""
            try:
                # Get authorization header if present
                auth_header = request.headers.get("authorization")
                headers = {}
                if auth_header:
                    headers["authorization"] = auth_header
                
                # Use persistent HTTP client for connection pooling
                if not self._http_client:
                    self._http_client = httpx.AsyncClient(
                        timeout=10.0,
                        limits=httpx.Limits(max_connections=100, max_keepalive_connections=20)
                    )
                
                response = await self._http_client.get(
                    f"{self.coordinator_url}/api/v1/models",
                    headers=headers
                )
                return response.json()
            except Exception as e:
                logger.error(f"Error proxying models list: {e}")
                # Return empty list on error
                return {"object": "list", "data": []}
        
        @self.app.post("/api/v1/chat/completions")
        async def chat_completions(request: Request):
            """Proxy chat completions to main backend"""
            try:
                # Get request body
                body = await request.body()
                
                # Get headers
                headers = dict(request.headers)
                
                # Use persistent HTTP client for connection pooling
                if not self._http_client:
                    self._http_client = httpx.AsyncClient(
                        timeout=120.0,
                        limits=httpx.Limits(max_connections=100, max_keepalive_connections=20)
                    )
                
                response = await self._http_client.post(
                    f"{self.coordinator_url}/api/v1/chat/completions",
                    content=body,
                    headers=headers
                )
                return response.json()
            except Exception as e:
                logger.error(f"Error proxying chat completion: {e}")
                raise HTTPException(status_code=502, detail=f"Backend error: {str(e)}")
        
        @self.app.get("/api/health")
        async def api_health():
            """API health check"""
            capabilities = []
            
            # Check IPFS availability - test if IPFS API is accessible
            try:
                from src.ipfs_client import IPFSClient
                import requests
                ipfs = IPFSClient()
                # Check if IPFS API is accessible (even if client is None, API might work)
                try:
                    response = requests.post(f"{ipfs.ipfs_api_url}/version", timeout=2)
                    if response.status_code == 200:
                        capabilities.append("ipfs")
                except:
                    pass
            except:
                pass
            
            # Check MinIO availability (if running locally) - check both 'minio' and 'aiforge-minio'
            try:
                import subprocess
                result1 = subprocess.run(["docker", "ps", "--filter", "name=minio", "--format", "{{.Names}}"], 
                                       capture_output=True, text=True, timeout=2)
                result2 = subprocess.run(["docker", "ps", "--filter", "name=aiforge-minio", "--format", "{{.Names}}"], 
                                       capture_output=True, text=True, timeout=2)
                if (result1.returncode == 0 and result1.stdout.strip()) or (result2.returncode == 0 and result2.stdout.strip()):
                    capabilities.append("minio")
            except:
                pass
            
            # Check Redis availability
            try:
                import redis
                try:
                    r = redis.Redis(host='localhost', port=6379, socket_connect_timeout=1)
                    r.ping()
                    capabilities.append("redis")
                except:
                    # Try checking if Redis Docker container is running (check both 'redis' and 'aiforge-redis')
                    import subprocess
                    result1 = subprocess.run(["docker", "ps", "--filter", "name=redis", "--format", "{{.Names}}"], 
                                           capture_output=True, text=True, timeout=2)
                    result2 = subprocess.run(["docker", "ps", "--filter", "name=aiforge-redis", "--format", "{{.Names}}"], 
                                           capture_output=True, text=True, timeout=2)
                    if (result1.returncode == 0 and result1.stdout.strip()) or (result2.returncode == 0 and result2.stdout.strip()):
                        capabilities.append("redis")
            except:
                pass
            
            return {
                "status": "ok", 
                "service": "platform_node",
                "capabilities": capabilities
            }
        
        # ========== IPFS Endpoints ==========
        
        @self.app.post("/api/ipfs/upload")
        async def ipfs_upload(request: Request):
            """Upload data to IPFS via this worker node"""
            try:
                import base64
                import requests
                import tempfile
                import os
                
                body = await request.json()
                data_b64 = body.get("data")
                if not data_b64:
                    raise HTTPException(status_code=400, detail="Missing 'data' field")
                
                # Decode base64 data
                data = base64.b64decode(data_b64)
                
                # Try to use IPFS HTTP API directly (works even if ipfshttpclient fails)
                # IPFS HTTP API endpoint: http://localhost:5001/api/v0/add
                try:
                    # Save to temp file
                    with tempfile.NamedTemporaryFile(delete=False) as f:
                        f.write(data)
                        temp_path = f.name
                    
                    try:
                        # Upload via IPFS HTTP API
                        with open(temp_path, 'rb') as f:
                            files = {'file': f}
                            response = requests.post(
                                'http://localhost:5001/api/v0/add',
                                files=files,
                                timeout=60
                            )
                            response.raise_for_status()
                            result = response.json()
                            cid = result.get('Hash', '')
                        
                        if not cid:
                            raise HTTPException(status_code=500, detail="Failed to get CID from IPFS")
                        
                        # Try to pin (optional)
                        try:
                            requests.post(
                                f'http://localhost:5001/api/v0/pin/add?arg={cid}',
                                timeout=10
                            )
                        except:
                            pass  # Pin is optional
                        
                        gateway_url = f"http://localhost:8080/ipfs/{cid}"
                        
                        return {
                            "success": True,
                            "cid": cid,
                            "gateway_url": gateway_url
                        }
                    finally:
                        if os.path.exists(temp_path):
                            os.unlink(temp_path)
                            
                except requests.exceptions.ConnectionError:
                    raise HTTPException(status_code=503, detail="IPFS node not available on this worker. Make sure IPFS is running on localhost:5001")
                except Exception as e:
                    logger.error(f"IPFS upload error: {e}", exc_info=True)
                    raise HTTPException(status_code=500, detail=f"Failed to upload to IPFS: {str(e)}")
                        
            except HTTPException:
                raise
            except Exception as e:
                logger.error(f"Error uploading to IPFS: {e}", exc_info=True)
                raise HTTPException(status_code=500, detail=f"IPFS upload failed: {str(e)}")
        
        @self.app.get("/api/ipfs/download/{cid}")
        async def ipfs_download(cid: str):
            """Download data from IPFS via this worker node"""
            try:
                from fastapi.responses import Response
                import requests
                
                # Try direct IPFS node API first
                try:
                    response = requests.post(
                        f'http://localhost:5001/api/v0/cat?arg={cid}',
                        timeout=60
                    )
                    response.raise_for_status()
                    return Response(content=response.content, media_type="application/octet-stream")
                except requests.exceptions.ConnectionError:
                    logger.warning("Direct IPFS node not available, trying gateway...")
                except Exception as e:
                    logger.warning(f"Direct IPFS download failed: {e}, trying gateway...")
                
                # Fallback to gateway
                gateway_url = f"http://localhost:8080/ipfs/{cid}"
                try:
                    response = requests.get(gateway_url, timeout=60)
                    response.raise_for_status()
                    return Response(content=response.content, media_type="application/octet-stream")
                except Exception as e:
                    logger.error(f"Gateway download failed: {e}")
                    raise HTTPException(status_code=500, detail=f"IPFS download failed: {str(e)}")
                
            except Exception as e:
                logger.error(f"Error downloading from IPFS: {e}", exc_info=True)
                raise HTTPException(status_code=500, detail=f"IPFS download failed: {str(e)}")
        
        @self.app.post("/api/ipfs/pin/{cid}")
        async def ipfs_pin(cid: str):
            """Pin content to IPFS via this worker node"""
            try:
                from src.ipfs_client import IPFSClient
                
                ipfs = IPFSClient()
                if not ipfs.client:
                    raise HTTPException(status_code=503, detail="IPFS node not available on this worker")
                
                ipfs.client.pin.add(cid)
                return {"success": True, "cid": cid, "pinned": True}
                
            except HTTPException:
                raise
            except Exception as e:
                logger.error(f"Error pinning to IPFS: {e}", exc_info=True)
                raise HTTPException(status_code=500, detail=f"IPFS pin failed: {str(e)}")
        
        # ========== Redis Endpoints ==========
        
        @self.app.post("/api/redis/set")
        async def redis_set(request: Request):
            """Set a key-value pair in Redis via this worker node"""
            try:
                import redis
                import json
                
                body = await request.json()
                key = body.get("key")
                value = body.get("value")
                ttl = body.get("ttl")  # Optional TTL in seconds
                
                if not key or value is None:
                    raise HTTPException(status_code=400, detail="Missing 'key' or 'value' field")
                
                # Connect to local Redis
                try:
                    r = redis.Redis(host='localhost', port=6379, decode_responses=True, socket_connect_timeout=2)
                    r.ping()
                except:
                    # Try Docker Redis (check both 'redis' and 'aiforge-redis')
                    import subprocess
                    result1 = subprocess.run(["docker", "ps", "--filter", "name=redis", "--format", "{{.Names}}"], 
                                           capture_output=True, text=True, timeout=2)
                    result2 = subprocess.run(["docker", "ps", "--filter", "name=aiforge-redis", "--format", "{{.Names}}"], 
                                           capture_output=True, text=True, timeout=2)
                    if (result1.returncode != 0 or not result1.stdout.strip()) and (result2.returncode != 0 or not result2.stdout.strip()):
                        raise HTTPException(status_code=503, detail="Redis not available on this worker")
                    # If Docker Redis exists, try connecting to it
                    r = redis.Redis(host='localhost', port=6379, decode_responses=True, socket_connect_timeout=2)
                
                # Set value
                if isinstance(value, (dict, list)):
                    value = json.dumps(value)
                
                if ttl:
                    r.setex(key, ttl, value)
                else:
                    r.set(key, value)
                
                return {"success": True, "key": key}
            except HTTPException:
                raise
            except Exception as e:
                logger.error(f"Redis set error: {e}")
                raise HTTPException(status_code=500, detail=f"Redis set failed: {str(e)}")
        
        @self.app.get("/api/redis/get/{key}")
        async def redis_get(key: str):
            """Get a value from Redis via this worker node"""
            try:
                import redis
                import json
                
                # Connect to local Redis
                try:
                    r = redis.Redis(host='localhost', port=6379, decode_responses=True, socket_connect_timeout=2)
                    r.ping()
                except:
                    # Try Docker Redis (check both 'redis' and 'aiforge-redis')
                    import subprocess
                    result1 = subprocess.run(["docker", "ps", "--filter", "name=redis", "--format", "{{.Names}}"], 
                                           capture_output=True, text=True, timeout=2)
                    result2 = subprocess.run(["docker", "ps", "--filter", "name=aiforge-redis", "--format", "{{.Names}}"], 
                                           capture_output=True, text=True, timeout=2)
                    if (result1.returncode != 0 or not result1.stdout.strip()) and (result2.returncode != 0 or not result2.stdout.strip()):
                        raise HTTPException(status_code=503, detail="Redis not available on this worker")
                    r = redis.Redis(host='localhost', port=6379, decode_responses=True, socket_connect_timeout=2)
                
                # Get value
                value = r.get(key)
                if value is None:
                    raise HTTPException(status_code=404, detail=f"Key '{key}' not found")
                
                # Try to parse as JSON, if fails return as string
                try:
                    value = json.loads(value)
                except:
                    pass
                
                return {"success": True, "key": key, "value": value}
            except HTTPException:
                raise
            except Exception as e:
                logger.error(f"Redis get error: {e}")
                raise HTTPException(status_code=500, detail=f"Redis get failed: {str(e)}")
        
        @self.app.delete("/api/redis/delete/{key}")
        async def redis_delete(key: str):
            """Delete a key from Redis via this worker node"""
            try:
                import redis
                
                # Connect to local Redis
                try:
                    r = redis.Redis(host='localhost', port=6379, decode_responses=True, socket_connect_timeout=2)
                    r.ping()
                except:
                    # Try Docker Redis (check both 'redis' and 'aiforge-redis')
                    import subprocess
                    result1 = subprocess.run(["docker", "ps", "--filter", "name=redis", "--format", "{{.Names}}"], 
                                           capture_output=True, text=True, timeout=2)
                    result2 = subprocess.run(["docker", "ps", "--filter", "name=aiforge-redis", "--format", "{{.Names}}"], 
                                           capture_output=True, text=True, timeout=2)
                    if (result1.returncode != 0 or not result1.stdout.strip()) and (result2.returncode != 0 or not result2.stdout.strip()):
                        raise HTTPException(status_code=503, detail="Redis not available on this worker")
                    r = redis.Redis(host='localhost', port=6379, decode_responses=True, socket_connect_timeout=2)
                
                # Delete key
                deleted = r.delete(key)
                
                return {"success": True, "key": key, "deleted": deleted > 0}
            except HTTPException:
                raise
            except Exception as e:
                logger.error(f"Redis delete error: {e}")
                raise HTTPException(status_code=500, detail=f"Redis delete failed: {str(e)}")
        
        # ========== MinIO Endpoints ==========
        
        @self.app.post("/api/storage/upload")
        async def storage_upload(request: Request):
            """Upload data to MinIO via this worker node"""
            try:
                import base64
                import subprocess
                import tempfile
                import os
                import json
                
                body = await request.json()
                data_b64 = body.get("data")
                bucket = body.get("bucket", "temp")
                object_name = body.get("object_name")
                
                if not data_b64:
                    raise HTTPException(status_code=400, detail="Missing 'data' field")
                if not object_name:
                    raise HTTPException(status_code=400, detail="Missing 'object_name' field")
                
                # Decode base64 data
                data = base64.b64decode(data_b64)
                
                # Check if MinIO is available (via Docker)
                result = subprocess.run(["docker", "ps", "--filter", "name=minio", "--format", "{{.Names}}"], 
                                       capture_output=True, text=True, timeout=2)
                if result.returncode != 0 or not result.stdout.strip():
                    raise HTTPException(status_code=503, detail="MinIO not available on this worker")
                
                # Use MinIO Python client (supports AWS signature v4)
                # Try to use minio library first, fallback to requests with proper auth
                try:
                    from minio import Minio
                    from minio.error import S3Error
                    from io import BytesIO
                    
                    # Connect to local MinIO
                    # MinIO Python client automatically uses AWS4-HMAC-SHA256
                    minio_client = Minio(
                        "localhost:9000",
                        access_key="minioadmin",
                        secret_key="minioadmin",
                        secure=False,
                        region="us-east-1"  # Explicitly set region for AWS4 signature
                    )
                    
                    # Ensure bucket exists (this uses AWS4 signature automatically)
                    try:
                        if not minio_client.bucket_exists(bucket):
                            minio_client.make_bucket(bucket)
                    except S3Error as e:
                        # If bucket check fails, log but continue (might be permission issue)
                        logger.warning(f"MinIO bucket check failed: {e}")
                        # Try to create bucket anyway
                        try:
                            minio_client.make_bucket(bucket)
                        except S3Error as e2:
                            logger.error(f"MinIO bucket creation failed: {e2}")
                            raise
                    
                    # Upload object
                    data_stream = BytesIO(data)
                    minio_client.put_object(
                        bucket,
                        object_name,
                        data_stream,
                        length=len(data),
                        content_type="application/octet-stream"
                    )
                    
                    return {
                        "success": True,
                        "bucket": bucket,
                        "object_name": object_name,
                        "path": f"{bucket}/{object_name}"
                    }
                except ImportError:
                    # MinIO library not available - use subprocess with mc CLI
                    with tempfile.NamedTemporaryFile(delete=False) as f:
                        f.write(data)
                        temp_path = f.name
                    
                    try:
                        # Configure mc alias if not exists
                        subprocess.run(
                            ["mc", "alias", "set", "local", "http://localhost:9000", "minioadmin", "minioadmin"],
                            capture_output=True,
                            text=True,
                            timeout=5
                        )
                        
                        # Ensure bucket exists
                        subprocess.run(
                            ["mc", "mb", "--ignore-existing", f"local/{bucket}"],
                            capture_output=True,
                            text=True,
                            timeout=5
                        )
                        
                        # Upload using mc
                        result = subprocess.run(
                            ["mc", "cp", temp_path, f"local/{bucket}/{object_name}"],
                            capture_output=True,
                            text=True,
                            timeout=30
                        )
                        
                        if result.returncode != 0:
                            raise Exception(f"mc upload failed: {result.stderr}")
                        
                        return {
                            "success": True,
                            "bucket": bucket,
                            "object_name": object_name,
                            "path": f"{bucket}/{object_name}"
                        }
                    finally:
                        if os.path.exists(temp_path):
                            os.unlink(temp_path)
                except requests.exceptions.ConnectionError:
                    raise HTTPException(status_code=503, detail="MinIO not available on this worker. Make sure MinIO is running on localhost:9000")
                except Exception as e:
                    logger.error(f"MinIO upload error: {e}", exc_info=True)
                    raise HTTPException(status_code=500, detail=f"MinIO upload failed: {str(e)}")
                            
            except HTTPException:
                raise
            except Exception as e:
                logger.error(f"Error uploading to MinIO: {e}", exc_info=True)
                raise HTTPException(status_code=500, detail=f"MinIO upload failed: {str(e)}")
        
        @self.app.get("/api/storage/download/{bucket}/{object_name:path}")
        async def storage_download(bucket: str, object_name: str):
            """Download data from MinIO via this worker node"""
            try:
                from fastapi.responses import Response
                
                # Try MinIO Python client first
                try:
                    from minio import Minio
                    from minio.error import S3Error
                    
                    minio_client = Minio(
                        "localhost:9000",
                        access_key="minioadmin",
                        secret_key="minioadmin",
                        secure=False,
                        region="us-east-1"  # Explicitly set region for AWS4 signature
                    )
                    
                    response = minio_client.get_object(bucket, object_name)
                    data = response.read()
                    response.close()
                    response.release_conn()
                    
                    return Response(content=data, media_type="application/octet-stream")
                except ImportError:
                    # Use mc CLI as fallback
                    import subprocess
                    import tempfile
                    import os
                    
                    temp_path = tempfile.mktemp()
                    try:
                        result = subprocess.run(
                            ["mc", "cp", f"local/{bucket}/{object_name}", temp_path],
                            capture_output=True,
                            text=True,
                            timeout=30
                        )
                        if result.returncode != 0:
                            raise HTTPException(status_code=404, detail="Object not found")
                        
                        with open(temp_path, 'rb') as f:
                            data = f.read()
                        
                        return Response(content=data, media_type="application/octet-stream")
                    finally:
                        if os.path.exists(temp_path):
                            os.unlink(temp_path)
                except Exception as e:
                    if "404" in str(e) or "not found" in str(e).lower():
                        raise HTTPException(status_code=404, detail="Object not found")
                    raise HTTPException(status_code=500, detail=f"MinIO download failed: {str(e)}")
                            
            except HTTPException:
                raise
            except Exception as e:
                logger.error(f"Error downloading from MinIO: {e}", exc_info=True)
                raise HTTPException(status_code=500, detail=f"MinIO download failed: {str(e)}")
        
        @self.app.post("/api/tools/execute")
        async def execute_tool(request: Request):
            """Execute a tool on this worker node"""
            try:
                from pydantic import BaseModel
                from typing import Dict, Any, Optional
                
                class ToolExecuteRequest(BaseModel):
                    tool_id: str
                    parameters: Dict[str, Any]
                    user_id: Optional[int] = None
                    librechat_user_id: Optional[str] = None
                
                body = await request.json()
                execute_request = ToolExecuteRequest(**body)
                
                # Import core executor if available
                try:
                    # Try to use core executor if it's available in the context
                    # This will be set by the main node process
                    if hasattr(self, 'core_executor') and self.core_executor:
                        job = {
                            "id": f"tool_exec_{execute_request.tool_id}_{int(time.time())}",
                            "type": "tool_execution",
                            "config": {
                                "tool_id": execute_request.tool_id,
                                "parameters": execute_request.parameters
                            }
                        }
                        result = await self.core_executor.execute(job)
                        return {
                            "success": True,
                            "result": result.get("result"),
                            "tool_id": execute_request.tool_id
                        }
                except Exception as e:
                    logger.debug(f"Core executor not available, using direct execution: {e}")
                
                # Fallback: Direct tool execution
                # This loads and executes the tool directly
                from src.tool_executor import ToolExecutor as NodeToolExecutor
                executor = NodeToolExecutor(self.coordinator_url)
                result = await executor.execute(
                    tool_id=execute_request.tool_id,
                    parameters=execute_request.parameters
                )
                
                return {
                    "success": True,
                    "result": result,
                    "tool_id": execute_request.tool_id
                }
                
            except Exception as e:
                logger.error(f"Error executing tool: {e}", exc_info=True)
                raise HTTPException(status_code=500, detail=f"Tool execution failed: {str(e)}")
        
        @self.app.post("/api/execute/code")
        async def execute_code(request: Request):
            """Execute code on this worker node"""
            try:
                from pydantic import BaseModel
                from typing import Dict, Any, Optional
                
                class CodeExecuteRequest(BaseModel):
                    code: str
                    language: str = "python"
                    timeout: int = 60
                    user_id: Optional[int] = None
                    librechat_user_id: Optional[str] = None
                
                body = await request.json()
                execute_request = CodeExecuteRequest(**body)
                
                # Execute code in sandboxed environment
                # For now, we'll use a simple Python executor
                # In production, this would use proper sandboxing (Docker, etc.)
                import subprocess
                import tempfile
                import os
                
                execution_start = time.time()
                
                try:
                    # Create temporary file for code
                    with tempfile.NamedTemporaryFile(mode='w', suffix=f'.{execute_request.language}', delete=False) as f:
                        f.write(execute_request.code)
                        temp_file = f.name
                    
                    try:
                        # Execute code based on language
                        if execute_request.language == "python":
                            result = subprocess.run(
                                ["python", temp_file],
                                capture_output=True,
                                text=True,
                                timeout=execute_request.timeout
                            )
                            output = result.stdout
                            error = result.stderr if result.returncode != 0 else None
                            success = result.returncode == 0
                        elif execute_request.language == "javascript" or execute_request.language == "js":
                            result = subprocess.run(
                                ["node", temp_file],
                                capture_output=True,
                                text=True,
                                timeout=execute_request.timeout
                            )
                            output = result.stdout
                            error = result.stderr if result.returncode != 0 else None
                            success = result.returncode == 0
                        else:
                            # Unsupported language
                            output = None
                            error = f"Unsupported language: {execute_request.language}"
                            success = False
                        
                        execution_time = time.time() - execution_start
                        
                        return {
                            "success": success,
                            "output": output,
                            "error": error,
                            "execution_time": execution_time
                        }
                    finally:
                        # Clean up temp file
                        if os.path.exists(temp_file):
                            os.unlink(temp_file)
                            
                except subprocess.TimeoutExpired:
                    execution_time = time.time() - execution_start
                    return {
                        "success": False,
                        "output": None,
                        "error": f"Execution timeout after {execute_request.timeout} seconds",
                        "execution_time": execution_time
                    }
                except Exception as e:
                    execution_time = time.time() - execution_start
                    logger.error(f"Error executing code: {e}", exc_info=True)
                    return {
                        "success": False,
                        "output": None,
                        "error": str(e),
                        "execution_time": execution_time
                    }
                    
            except Exception as e:
                logger.error(f"Error in code execution endpoint: {e}", exc_info=True)
                raise HTTPException(status_code=500, detail=f"Code execution failed: {str(e)}")
    
    def start(self):
        """Start platform server in background thread"""
        if self.running:
            print("Platform server already running", flush=True)
            return
        
        def run_server():
            # Configure logging to prevent INFO messages from being prefixed with ERROR
            import logging
            import sys
            
            # Create a custom logging handler that writes to stdout instead of stderr
            class StdoutHandler(logging.StreamHandler):
                def __init__(self):
                    super().__init__(sys.stdout)
            
            # Configure uvicorn logging
            log_config = {
                "version": 1,
                "disable_existing_loggers": False,
                "formatters": {
                    "default": {
                        "format": "%(message)s",
                    },
                },
                "handlers": {
                    "default": {
                        "formatter": "default",
                        "class": "logging.StreamHandler",
                        "stream": sys.stdout,
                    },
                },
                "loggers": {
                    "uvicorn": {
                        "handlers": ["default"],
                        "level": "INFO",
                        "propagate": False,
                    },
                    "uvicorn.error": {
                        "handlers": ["default"],
                        "level": "INFO",
                        "propagate": False,
                    },
                },
            }
            
            config = uvicorn.Config(
                self.app,
                host="0.0.0.0",
                port=self.port,
                log_level="info",
                access_log=False,  # Reduce logging overhead
                log_config=log_config  # Use custom log config
            )
            self.server_process = uvicorn.Server(config)
            self.server_process.run()
        
        self.server_thread = threading.Thread(target=run_server, daemon=True)
        self.server_thread.start()
        self.running = True
        print(f"Platform server started on port {self.port}", flush=True)
        print(f"Platform service URL: http://localhost:{self.port}", flush=True)
    
    def stop(self):
        """Stop platform server"""
        if not self.running:
            return
        
        self.running = False
        if self.server_process:
            self.server_process.should_exit = True
        
        # Close HTTP client
        if self._http_client:
            import asyncio
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    asyncio.create_task(self._http_client.aclose())
                else:
                    loop.run_until_complete(self._http_client.aclose())
            except:
                pass
            self._http_client = None
        
        print("Platform server stopped", flush=True)
    
    def is_running(self) -> bool:
        """Check if server is running"""
        return self.running

