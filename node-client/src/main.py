#!/usr/bin/env python3
"""
AIForge Network Node Client
Connects to coordinator and executes training jobs
"""

import time
import signal
import sys
import json
import os
import socket
import httpx
from typing import Dict, Any
from src.config import config
from src.coordinator_client import CoordinatorClient
from src.resource_monitor import ResourceMonitor
from src.job_executor import JobExecutor
from src.platform_server import PlatformServer
from src.platform_resource_manager import PlatformResourceManager

# Force unbuffered output for Electron app
sys.stdout.reconfigure(line_buffering=True) if hasattr(sys.stdout, 'reconfigure') else None

class NodeClient:
    def __init__(self):
        self.running = False
        self.coordinator = CoordinatorClient()
        self.executor = JobExecutor(self.coordinator)
        self.heartbeat_interval = 30  # seconds
        self.job_poll_interval = 5  # seconds
        self.last_heartbeat = 0
        
        # Initialize platform service (5% resources for platform)
        self.platform_manager = PlatformResourceManager()
        
        # Use secure platform server if enabled (recommended for production)
        use_secure = os.getenv("USE_SECURE_PLATFORM_SERVER", "true").lower() == "true"
        if use_secure:
            try:
                from src.platform_server_secure import SecurePlatformServer
                print("Using SECURE platform server (read-only mode)", flush=True)
                self.platform_server = SecurePlatformServer(port=8001)
            except ImportError:
                print("Warning: Secure platform server not available, using basic server", flush=True)
                self.platform_server = PlatformServer(port=8001, coordinator_url=config.COORDINATOR_URL)
        else:
            print("Using basic platform server (proxying mode)", flush=True)
            self.platform_server = PlatformServer(port=8001, coordinator_url=config.COORDINATOR_URL)
        
        # Start platform server on node startup
        print("Initializing platform service (5% resources)...", flush=True)
        platform_resources = self.platform_manager.get_resource_limits()
        print(f"Platform allocation: {platform_resources['cpu_cores']:.2f} CPU cores, {platform_resources['memory_mb']:.2f} MB RAM", flush=True)
        self.platform_server.start()
        
        # Initialize API key cache (for decentralized API key validation)
        if hasattr(config, 'API_KEY_REGISTRY_ADDRESS') and config.API_KEY_REGISTRY_ADDRESS:
            try:
                from src.api_key_cache import initialize_api_key_cache
                from web3 import Web3
                
                # Use Polygon RPC for API key cache
                upstream_rpc = config.RPC_UPSTREAM_URL or config.POLYGON_RPC_URL or config.POLYGON_TESTNET_RPC_URL or "https://polygon-rpc.com"
                web3 = Web3(Web3.HTTPProvider(upstream_rpc))
                
                if web3 and web3.is_connected():
                    initialize_api_key_cache(web3, config.API_KEY_REGISTRY_ADDRESS)
                    print(f"[OK] API Key Cache initialized (contract: {config.API_KEY_REGISTRY_ADDRESS})", flush=True)
                else:
                    print(f"[WARNING] Failed to connect to RPC for API key cache", flush=True)
            except Exception as e:
                print(f"[WARNING] Failed to initialize API key cache: {e}", flush=True)
                print("   API key validation will use database fallback", flush=True)
        
        # Initialize RPC Server (for decentralized RPC)
        self.rpc_server = None
        if config.ENABLE_RPC_SERVER:
            try:
                from src.rpc_server import create_rpc_server
                upstream_rpc = config.RPC_UPSTREAM_URL or config.POLYGON_RPC_URL or config.POLYGON_TESTNET_RPC_URL or "https://polygon-rpc.com"
                self.rpc_server = create_rpc_server(
                    port=config.RPC_SERVER_PORT,
                    host=config.RPC_SERVER_HOST,
                    upstream_rpc_url=upstream_rpc
                )
                
                # Start RPC server in background thread
                import threading
                rpc_thread = threading.Thread(
                    target=self.rpc_server.run,
                    daemon=True,
                    name="RPC-Server"
                )
                rpc_thread.start()
                time.sleep(0.1) # Brief pause
                print(f"[OK] RPC Server started on {config.RPC_SERVER_HOST}:{config.RPC_SERVER_PORT}", flush=True)
            except Exception as e:
                print(f"WARNING: Failed to start RPC server: {e}", flush=True)
                print("   Node will continue without RPC server", flush=True)
        
        # Initialize Storage PoA Server (for Decentralized CDN)
        self.storage_server = None
        if config.ENABLE_STORAGE_CONTRIBUTION:
            try:
                from src.storage_server import StorageServer
                self.storage_server = StorageServer(
                    port=config.STORAGE_PORT,
                    node_id=self.coordinator.node_id,
                    storage_path=config.STORAGE_PATH
                )
                self.storage_server.start()
                print(f"[OK] Storage Contribution enabled on port {config.STORAGE_PORT}", flush=True)
                print(f"   Max Capacity: {config.STORAGE_MAX_GB} GB", flush=True)
                if config.STORAGE_PATH:
                    if not os.path.exists(config.STORAGE_PATH):
                        os.makedirs(config.STORAGE_PATH, exist_ok=True)
                    print(f"   Path: {config.STORAGE_PATH}", flush=True)
            except Exception as e:
                print(f"WARNING: Failed to start Storage PoA server: {e}", flush=True)
                print("   Node will continue without storage contribution", flush=True)
    
    def _get_public_ip(self) -> str:
        """Get node's public IP address"""
        try:
            # Try multiple services for reliability
            services = [
                "https://api.ipify.org",
                "https://ifconfig.me/ip",
                "https://icanhazip.com",
                "https://checkip.amazonaws.com"
            ]
            
            for service in services:
                try:
                    response = httpx.get(service, timeout=3.0)
                    if response.status_code == 200:
                        ip = response.text.strip()
                        # Validate IP address format
                        socket.inet_aton(ip)
                        return ip
                except:
                    continue
        except Exception as e:
            print(f"Warning: Could not detect public IP: {e}", flush=True)
        
        return None
    
    def _get_platform_url(self) -> str:
        """Get platform URL - prefer manual config, then public IP, fallback to localhost"""
        port = self.platform_server.port
        
        # Priority 1: Manual configuration (for production deployments)
        if hasattr(config, 'PLATFORM_PUBLIC_URL') and config.PLATFORM_PUBLIC_URL:
            platform_url = config.PLATFORM_PUBLIC_URL.rstrip('/')
            print(f"Platform URL: {platform_url} (manually configured)", flush=True)
            return platform_url
        
        # Priority 2: Auto-detect public IP
        public_ip = self._get_public_ip()
        if public_ip:
            platform_url = f"http://{public_ip}:{port}"
            print(f"Platform URL: {platform_url} (public IP detected)", flush=True)
            return platform_url
        
        # Priority 3: Fallback to localhost (for local testing only)
        platform_url = f"http://localhost:{port}"
        print(f"Platform URL: {platform_url} (localhost - backend may not be able to access)", flush=True)
        print(f"  To fix: Set PLATFORM_PUBLIC_URL environment variable to your public IP/domain", flush=True)
        return platform_url
    
    def register_node(self) -> bool:
        """Register this node with the coordinator"""
        resource_info = ResourceMonitor.get_resource_info()
        
        # Extract OS and model runner from resource info
        operating_system = resource_info.get("operating_system", "unknown")
        model_runner_type = resource_info.get("model_runner_type")
        model_runner_version = resource_info.get("model_runner_version")
        
        # Add platform service information (5% resources)
        platform_resources = self.platform_manager.calculate_platform_resources()
        
        # Get platform URL - try to get external IP or use localhost
        platform_url = self._get_platform_url()
        
        # Check capabilities (IPFS, MinIO, and Redis)
        capabilities = []
        try:
            # Check IPFS - test if IPFS API is accessible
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
        
        try:
            # Check MinIO (via Docker) - check both 'minio' and 'aiforge-minio'
            import subprocess
            result1 = subprocess.run(["docker", "ps", "--filter", "name=minio", "--format", "{{.Names}}"], 
                                   capture_output=True, text=True, timeout=2)
            result2 = subprocess.run(["docker", "ps", "--filter", "name=aiforge-minio", "--format", "{{.Names}}"], 
                                   capture_output=True, text=True, timeout=2)
            if (result1.returncode == 0 and result1.stdout.strip()) or (result2.returncode == 0 and result2.stdout.strip()):
                capabilities.append("minio")
        except:
            pass
        
        try:
            # Check Redis (local Redis server or Docker container)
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
        
        resource_info["platform_service"] = {
            "enabled": True,
            "port": 8001,
            "resources": platform_resources,
            "url": platform_url,
            "status": "running" if self.platform_server.is_running() else "stopped",
            "capabilities": capabilities
        }
        
        # Also add platform_url at root level for easier access
        resource_info["platform_url"] = platform_url
        
        node_info = {
            "name": config.NODE_NAME,
            "description": config.NODE_DESCRIPTION,
            "resources": resource_info,
            "max_concurrent_jobs": config.MAX_CONCURRENT_JOBS,
            "gpu_enabled": config.GPU_ENABLED,
            "operating_system": operating_system,
            "model_runner_type": model_runner_type,
            "model_runner_version": model_runner_version,
            "enable_storage_contribution": config.ENABLE_STORAGE_CONTRIBUTION,
            "storage_max_gb": config.STORAGE_MAX_GB,
            "storage_path": config.STORAGE_PATH,
            "storage_port": config.STORAGE_PORT
        }
        
        # Add wallet information if available
        if hasattr(config, 'WALLET_ADDRESS') and config.WALLET_ADDRESS:
            node_info["wallet_address"] = config.WALLET_ADDRESS
        if hasattr(config, 'WALLET_NETWORK') and config.WALLET_NETWORK:
            node_info["wallet_network"] = config.WALLET_NETWORK
        
        # Add user email if available (for linking node to user account)
        if hasattr(config, 'USER_EMAIL') and config.USER_EMAIL:
            node_info["user_email"] = config.USER_EMAIL
        
        print(f"Registering node '{config.NODE_NAME}' with coordinator...", flush=True)
        print(f"  OS: {operating_system}", flush=True)
        print(f"  Model Runner: {model_runner_type} {model_runner_version or ''}", flush=True)
        print(f"  Platform Service: Running on port {self.platform_server.port} (5% resources)", flush=True)
        
        # Show capabilities
        platform_service = resource_info.get("platform_service", {})
        detected_capabilities = platform_service.get("capabilities", [])
        if detected_capabilities:
            print(f"  Capabilities: {', '.join(detected_capabilities)}", flush=True)
        else:
            print(f"  Capabilities: None detected", flush=True)
        
        # Show available models if detected
        available_models = resource_info.get("available_models")
        if available_models:
            print(f"  Available Models: {available_models.get('count', 0)} models detected")
            if available_models.get('models'):
                model_list = available_models['models'][:5]  # Show first 5
                print(f"    - {', '.join(model_list)}")
                if available_models.get('count', 0) > 5:
                    print(f"    ... and {available_models.get('count', 0) - 5} more")
        else:
            print(f"  Available Models: None detected (will use IPFS/remote models)")
        
        return self.coordinator.register(node_info)
    
    def send_heartbeat(self):
        """Send periodic heartbeat to coordinator"""
        current_time = time.time()
        if current_time - self.last_heartbeat >= self.heartbeat_interval:
            # Update platform URL in heartbeat (IP might have changed)
            platform_url = self._get_platform_url()
            platform_resources = self.platform_manager.calculate_platform_resources()
            
            # Get capabilities
            capabilities = []
            try:
                # Check IPFS - test if IPFS API is accessible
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
            
            try:
                # Check MinIO (via Docker) - check both 'minio' and 'aiforge-minio'
                import subprocess
                result1 = subprocess.run(["docker", "ps", "--filter", "name=minio", "--format", "{{.Names}}"], 
                                       capture_output=True, text=True, timeout=2)
                result2 = subprocess.run(["docker", "ps", "--filter", "name=aiforge-minio", "--format", "{{.Names}}"], 
                                       capture_output=True, text=True, timeout=2)
                if (result1.returncode == 0 and result1.stdout.strip()) or (result2.returncode == 0 and result2.stdout.strip()):
                    capabilities.append("minio")
            except:
                pass
            
            try:
                # Check Redis (local Redis server or Docker container)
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
            
            # STORAGE PROOF: Calculate current storage usage
            storage_used_gb = 0.0
            if config.ENABLE_STORAGE_CONTRIBUTION and config.STORAGE_PATH:
                try:
                    # Very basic check: just calculate space used in that directory
                    # In production, this would be actual verified content usage
                    storage_path = config.STORAGE_PATH
                    if os.path.exists(storage_path):
                        total_size = 0
                        for dirpath, dirnames, filenames in os.walk(storage_path):
                            for f in filenames:
                                fp = os.path.join(dirpath, f)
                                total_size += os.path.getsize(fp)
                        storage_used_gb = total_size / (1024**3)
                except Exception as e:
                    print(f"Warning: Failed to calculate storage usage: {e}", flush=True)
            
            if self.coordinator.heartbeat_with_platform_info(platform_url, platform_resources, capabilities, self.platform_server, storage_used_gb):
                self.last_heartbeat = current_time
                print("Heartbeat sent", flush=True)
            else:
                print("Warning: Heartbeat failed", flush=True)
    
    def handle_websocket_job(self, job: Dict[str, Any]):
        """Handle job received via WebSocket"""
        print(f"Received job via WebSocket: {job.get('id')}", flush=True)
        # Execute job in a separate thread to avoid blocking heartbeats
        import threading
        job_thread = threading.Thread(
            target=self._execute_job_safely,
            args=(job,),
            daemon=True
        )
        job_thread.start()
    
    def _execute_job_safely(self, job: Dict[str, Any]):
        """Execute job in a separate thread with error handling"""
        try:
            self.executor.execute_job(job)
        except Exception as e:
            print(f"Error executing job: {e}", flush=True)
            import traceback
            print(f"Traceback: {traceback.format_exc()}", flush=True)
    
    def process_jobs(self):
        """Poll for and process jobs (fallback if WebSocket not available)"""
        # Only poll if WebSocket is not connected
        if not self.coordinator.websocket_connected:
            job = self.coordinator.poll_job()
            if job:
                print(f"Received job via polling: {job.get('id')}", flush=True)
                # Execute job in a separate thread to avoid blocking heartbeats
                import threading
                job_thread = threading.Thread(
                    target=self._execute_job_safely,
                    args=(job,),
                    daemon=True
                )
                job_thread.start()
    
    def run(self):
        """Main loop"""
        print("Starting AIForge Node Client...", flush=True)
        print(f"Coordinator URL: {config.COORDINATOR_URL}", flush=True)
        print(f"Node Name: {config.NODE_NAME}", flush=True)
        
        # Register node
        if not self.register_node():
            print("Failed to register node. Exiting.", flush=True)
            return
        
        print("Node registered successfully!", flush=True)
        print(f"Node ID: {self.coordinator.node_id}", flush=True)
        
        # Try to connect WebSocket for instant job assignment
        # Set callback for jobs received via WebSocket
        self.coordinator.set_job_callback(self.handle_websocket_job)
        websocket_connected = self.coordinator.connect_websocket()
        if websocket_connected:
            print("WebSocket connected - using instant job assignment", flush=True)
        else:
            print("WebSocket not available - using polling mode", flush=True)
        
        # Setup signal handlers (Windows-compatible)
        def signal_handler(sig, frame):
            print("\nShutting down node client...", flush=True)
            self.running = False
            # Stop platform server
            try:
                self.platform_server.stop()
            except:
                pass
            # RPC server will stop automatically (daemon thread)
            sys.exit(0)
        
        # SIGINT works on all platforms (Ctrl+C)
        signal.signal(signal.SIGINT, signal_handler)
        
        # SIGTERM only works on Unix-like systems (Linux, macOS)
        # On Windows, this will raise ValueError, so we catch it
        try:
            signal.signal(signal.SIGTERM, signal_handler)
        except (ValueError, AttributeError, OSError):
            # SIGTERM not available on Windows - that's OK
            pass
        
        self.running = True
        
        print("Node client running. Press Ctrl+C to stop.")
        
        # Main loop
        last_resource_update = 0
        resource_update_interval = 5  # Update resources every 5 seconds
        
        while self.running:
            try:
                # Send heartbeat
                self.send_heartbeat()
                
                # Poll for jobs
                self.process_jobs()
                
                # Update resource stats periodically (for UI display)
                current_time = time.time()
                if current_time - last_resource_update >= resource_update_interval:
                    resource_info = ResourceMonitor.get_resource_info()
                    
                    # Output resource stats in JSON format for Electron to parse
                    stats = {
                        "type": "resource_stats",
                        "cpu": {
                            "cores": resource_info["cpu"]["cores"],
                            "logical_cores": resource_info["cpu"]["logical_cores"],
                            "usage_percent": resource_info["cpu"]["usage_percent"]
                        },
                        "memory": {
                            "total_gb": round(resource_info["memory"]["total"] / (1024**3), 2),
                            "used_gb": round(resource_info["memory"]["used"] / (1024**3), 2),
                            "available_gb": round(resource_info["memory"]["available"] / (1024**3), 2),
                            "usage_percent": resource_info["memory"]["percent"]
                        },
                        "disk": {
                            "total_gb": round(resource_info["disk"]["total"] / (1024**3), 2),
                            "used_gb": round(resource_info["disk"]["used"] / (1024**3), 2),
                            "free_gb": round(resource_info["disk"]["free"] / (1024**3), 2),
                            "usage_percent": resource_info["disk"]["percent"]
                        },
                        "gpu": resource_info.get("gpu"),
                        "platform_service": {
                            "enabled": True,
                            "port": self.platform_server.port,
                            "status": "running" if self.platform_server.is_running() else "stopped",
                            "resources": self.platform_manager.calculate_platform_resources()
                        },
                        "available_models": resource_info.get("available_models", {}).get("count", 0)
                    }
                    print(f"RESOURCE_STATS:{json.dumps(stats)}", flush=True)
                    last_resource_update = current_time
                
                # Sleep before next iteration
                time.sleep(self.job_poll_interval)
                
            except KeyboardInterrupt:
                break
            except Exception as e:
                print(f"Error in main loop: {e}")
                time.sleep(5)
        
        print("Node client stopped.")

def main():
    client = NodeClient()
    client.run()

if __name__ == "__main__":
    main()

