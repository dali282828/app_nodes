import os
from typing import Optional

# Try to use pydantic, fallback to simple config if not available
_pydantic_available = False
BaseSettings = None

try:
    try:
        from pydantic_settings import BaseSettings
        _pydantic_available = True
    except ImportError:
        try:
            from pydantic import BaseSettings
            _pydantic_available = True
        except ImportError:
            pass
except Exception:
    pass

if _pydantic_available and BaseSettings:
    # Use pydantic if available
    class NodeConfig(BaseSettings):
        # Coordinator connection
        COORDINATOR_URL: str = "https://backend.infitask.com"
        NODE_TOKEN: Optional[str] = None  # Authentication token for node
        
        # Node identification
        NODE_NAME: str = "node-1"
        NODE_DESCRIPTION: Optional[str] = None
        
        # Wallet information
        WALLET_ADDRESS: Optional[str] = None
        WALLET_NETWORK: Optional[str] = None
        
        # User identification (for linking node to account)
        USER_EMAIL: Optional[str] = None
        
        # Resource limits
        MAX_CONCURRENT_JOBS: int = 1
        GPU_ENABLED: bool = True
        CPU_LIMIT: Optional[float] = None  # CPU cores limit
        
        # Docker settings
        DOCKER_NETWORK: str = "bridge"
        JOB_TIMEOUT: int = 3600  # Job timeout in seconds
        
        # IPFS settings
        IPFS_HOST: str = "localhost"
        IPFS_PORT: int = 5001
        IPFS_GATEWAY: str = "http://localhost:8080"
        
        # Job storage
        JOB_WORK_DIR: str = "./jobs"
        
        # Platform service URL (optional - for manual configuration)
        # If set, this will be used instead of auto-detecting public IP
        PLATFORM_PUBLIC_URL: Optional[str] = None  # e.g., "http://your-ip:8001" or "https://your-domain.com"
        
        # RPC Server settings (for decentralized RPC)
        ENABLE_RPC_SERVER: bool = False  # Set to True to enable RPC server
        RPC_SERVER_PORT: int = 8545  # Port for RPC server
        RPC_SERVER_HOST: str = "0.0.0.0"  # Host to bind RPC server
        RPC_UPSTREAM_URL: Optional[str] = None  # Upstream RPC URL (optional)
        POLYGON_RPC_URL: Optional[str] = None  # Polygon mainnet RPC
        POLYGON_TESTNET_RPC_URL: Optional[str] = None  # Polygon testnet RPC
        
        # API Key Registry (for decentralized API key validation)
        API_KEY_REGISTRY_ADDRESS: Optional[str] = None  # APIKeyRegistry contract address
        
        # Storage Contribution
        ENABLE_STORAGE_CONTRIBUTION: bool = False
        STORAGE_MAX_GB: int = 10
        STORAGE_PATH: Optional[str] = None
        STORAGE_PORT: int = 9100
        
        class Config:
            env_file = ".env"
            case_sensitive = True
            extra = "ignore"
    
    config = NodeConfig()
else:
    # Fallback: Simple config using environment variables
    class NodeConfig:
        def __init__(self):
            # Coordinator connection
            self.COORDINATOR_URL = os.getenv("COORDINATOR_URL", "https://backend.infitask.com")
            self.NODE_TOKEN = os.getenv("NODE_TOKEN", None)
            
            # Node identification
            self.NODE_NAME = os.getenv("NODE_NAME", "node-1")
            self.NODE_DESCRIPTION = os.getenv("NODE_DESCRIPTION", None)
            
            # Wallet information
            self.WALLET_ADDRESS = os.getenv("WALLET_ADDRESS", None)
            self.WALLET_NETWORK = os.getenv("WALLET_NETWORK", None)
            
            # User identification (for linking node to account)
            self.USER_EMAIL = os.getenv("USER_EMAIL", None)
            
            # Resource limits
            self.MAX_CONCURRENT_JOBS = int(os.getenv("MAX_CONCURRENT_JOBS", "1"))
            self.GPU_ENABLED = os.getenv("GPU_ENABLED", "true").lower() == "true"
            cpu_limit = os.getenv("CPU_LIMIT")
            self.CPU_LIMIT = float(cpu_limit) if cpu_limit else None
            
            # Docker settings
            self.DOCKER_NETWORK = os.getenv("DOCKER_NETWORK", "bridge")
            self.JOB_TIMEOUT = int(os.getenv("JOB_TIMEOUT", "3600"))
            
            # IPFS settings
            self.IPFS_HOST = os.getenv("IPFS_HOST", "localhost")
            self.IPFS_PORT = int(os.getenv("IPFS_PORT", "5001"))
            self.IPFS_GATEWAY = os.getenv("IPFS_GATEWAY", "http://localhost:8080")
            
            # Job storage
            self.JOB_WORK_DIR = os.getenv("JOB_WORK_DIR", "./jobs")
            
            # Platform service URL (optional - for manual configuration)
            # If set, this will be used instead of auto-detecting public IP
            self.PLATFORM_PUBLIC_URL = os.getenv("PLATFORM_PUBLIC_URL", None)
            
            # RPC Server settings (for decentralized RPC)
            self.ENABLE_RPC_SERVER = os.getenv("ENABLE_RPC_SERVER", "false").lower() == "true"
            self.RPC_SERVER_PORT = int(os.getenv("RPC_SERVER_PORT", "8545"))
            self.RPC_SERVER_HOST = os.getenv("RPC_SERVER_HOST", "0.0.0.0")
            # Upstream RPC (if not set, uses POLYGON_RPC_URL or POLYGON_TESTNET_RPC_URL)
            self.RPC_UPSTREAM_URL = os.getenv("RPC_UPSTREAM_URL", None)
            self.POLYGON_RPC_URL = os.getenv("POLYGON_RPC_URL", None)
            self.POLYGON_TESTNET_RPC_URL = os.getenv("POLYGON_TESTNET_RPC_URL", None)
            
            # API Key Registry (for decentralized API key validation)
            self.API_KEY_REGISTRY_ADDRESS = os.getenv("API_KEY_REGISTRY_ADDRESS", None)
            
            # Storage Contribution
            self.ENABLE_STORAGE_CONTRIBUTION = os.getenv("ENABLE_STORAGE_CONTRIBUTION", "false").lower() == "true"
            self.STORAGE_MAX_GB = int(os.getenv("STORAGE_MAX_GB", "10"))
            self.STORAGE_PATH = os.getenv("STORAGE_PATH", None)
            self.STORAGE_PORT = int(os.getenv("STORAGE_PORT", "9100"))
    
    config = NodeConfig()

