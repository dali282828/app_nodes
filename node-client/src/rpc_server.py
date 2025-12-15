"""
RPC Server for Network Nodes
Lightweight Polygon RPC server that runs in network nodes
Provides decentralized RPC access without separate server
"""
import logging
import asyncio
from typing import Optional, Dict, Any
from web3 import Web3
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
import json
import os

logger = logging.getLogger(__name__)

# Try to import POA middleware (may not be available in newer web3 versions)
try:
    from web3.middleware import geth_poa_middleware
    HAS_POA_MIDDLEWARE = True
except ImportError:
    # Try alternative import path for newer web3 versions
    try:
        from web3.middleware import ExtraDataToPOAMiddleware
        geth_poa_middleware = ExtraDataToPOAMiddleware
        HAS_POA_MIDDLEWARE = True
    except ImportError:
        HAS_POA_MIDDLEWARE = False
        logger.warning("POA middleware not available - RPC will work without it")

logger = logging.getLogger(__name__)

class RPCServer:
    """Lightweight RPC server for Polygon network"""
    
    def __init__(
        self,
        upstream_rpc_url: str,
        port: int = 8545,
        host: str = "0.0.0.0"
    ):
        """
        Initialize RPC Server
        
        Args:
            upstream_rpc_url: Upstream RPC URL to proxy requests to
            port: Port to listen on
            host: Host to bind to
        """
        self.upstream_rpc_url = upstream_rpc_url
        self.port = port
        self.host = host
        self.app = FastAPI(title="Polygon RPC Server")
        self.web3: Optional[Web3] = None
        self._setup_routes()
        self._connect()
    
    def _connect(self):
        """Connect to upstream RPC"""
        try:
            self.web3 = Web3(Web3.HTTPProvider(self.upstream_rpc_url))
            
            # Add POA middleware for Polygon (if available)
            if HAS_POA_MIDDLEWARE:
                try:
                    self.web3.middleware_onion.inject(geth_poa_middleware, layer=0)
                except Exception as e:
                    logger.warning(f"Could not inject POA middleware: {e}")
                    # Continue without POA middleware - should still work
            
            # Test connection
            if self.web3.is_connected():
                block_number = self.web3.eth.block_number
                logger.info(f"[OK] RPC Server connected to upstream: {self.upstream_rpc_url}")
                logger.info(f"   Current block: {block_number}")
            else:
                logger.error("[FAIL] Failed to connect to upstream RPC")
                self.web3 = None
        except Exception as e:
            logger.error(f"[FAIL] RPC connection error: {e}")
            self.web3 = None
    
    def _setup_routes(self):
        """Setup RPC routes"""
        
        @self.app.post("/")
        @self.app.post("/rpc")
        async def rpc_endpoint(request: Dict[str, Any]):
            """Handle JSON-RPC requests"""
            try:
                # Get method and params
                method = request.get("method", "")
                params = request.get("params", [])
                request_id = request.get("id", 1)
                
                if not self.web3 or not self.web3.is_connected():
                    # Reconnect if needed
                    self._connect()
                    if not self.web3:
                        raise HTTPException(
                            status_code=503,
                            detail="RPC server not connected to upstream"
                        )
                
                # Route to appropriate handler
                result = await self._handle_rpc_method(method, params)
                
                return {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": result
                }
                
            except Exception as e:
                logger.error(f"RPC error: {e}")
                return {
                    "jsonrpc": "2.0",
                    "id": request.get("id", 1),
                    "error": {
                        "code": -32000,
                        "message": str(e)
                    }
                }
        
        @self.app.get("/health")
        async def health_check():
            """Health check endpoint"""
            if self.web3 and self.web3.is_connected():
                try:
                    block = self.web3.eth.block_number
                    return {
                        "status": "healthy",
                        "upstream": self.upstream_rpc_url,
                        "current_block": block,
                        "connected": True
                    }
                except:
                    return {
                        "status": "unhealthy",
                        "upstream": self.upstream_rpc_url,
                        "connected": False
                    }
            return {
                "status": "unhealthy",
                "upstream": self.upstream_rpc_url,
                "connected": False
            }
        
        @self.app.get("/")
        async def root():
            """Root endpoint"""
            return {
                "name": "Polygon RPC Server",
                "version": "1.0.0",
                "upstream": self.upstream_rpc_url,
                "status": "running" if (self.web3 and self.web3.is_connected()) else "disconnected"
            }
    
    async def _handle_rpc_method(self, method: str, params: list) -> Any:
        """Handle RPC method calls"""
        
        # Block methods
        if method == "eth_blockNumber":
            return hex(self.web3.eth.block_number)
        
        elif method == "eth_getBlockByNumber":
            block_number = params[0] if params else "latest"
            full_tx = params[1] if len(params) > 1 else False
            
            if block_number == "latest":
                block = self.web3.eth.get_block("latest", full_transactions=full_tx)
            else:
                block = self.web3.eth.get_block(int(block_number, 16), full_transactions=full_tx)
            
            return self._format_block(block)
        
        elif method == "eth_getBalance":
            address = params[0] if params else None
            block = params[1] if len(params) > 1 else "latest"
            
            if not address:
                raise ValueError("Address required")
            
            balance = self.web3.eth.get_balance(address, block)
            return hex(balance)
        
        elif method == "eth_getTransactionCount":
            address = params[0] if params else None
            block = params[1] if len(params) > 1 else "latest"
            
            if not address:
                raise ValueError("Address required")
            
            nonce = self.web3.eth.get_transaction_count(address, block)
            return hex(nonce)
        
        elif method == "eth_sendRawTransaction":
            raw_tx = params[0] if params else None
            
            if not raw_tx:
                raise ValueError("Raw transaction required")
            
            tx_hash = self.web3.eth.send_raw_transaction(raw_tx)
            return tx_hash.hex()
        
        elif method == "eth_getTransactionReceipt":
            tx_hash = params[0] if params else None
            
            if not tx_hash:
                raise ValueError("Transaction hash required")
            
            receipt = self.web3.eth.get_transaction_receipt(tx_hash)
            return self._format_receipt(receipt)
        
        elif method == "eth_call":
            tx = params[0] if params else {}
            block = params[1] if len(params) > 1 else "latest"
            
            result = self.web3.eth.call(tx, block)
            return result.hex()
        
        elif method == "eth_estimateGas":
            tx = params[0] if params else {}
            
            gas = self.web3.eth.estimate_gas(tx)
            return hex(gas)
        
        elif method == "eth_gasPrice":
            gas_price = self.web3.eth.gas_price
            return hex(gas_price)
        
        elif method == "eth_getCode":
            address = params[0] if params else None
            block = params[1] if len(params) > 1 else "latest"
            
            if not address:
                raise ValueError("Address required")
            
            code = self.web3.eth.get_code(address, block)
            return code.hex()
        
        elif method == "net_version":
            return str(self.web3.eth.chain_id)
        
        elif method == "eth_chainId":
            return hex(self.web3.eth.chain_id)
        
        elif method == "web3_clientVersion":
            return "Polygon-RPC-Node/1.0.0"
        
        # Contract call methods
        elif method.startswith("eth_"):
            # For other eth_ methods, proxy directly
            # This is a simplified implementation
            # For production, you'd want to handle all methods
            raise ValueError(f"Method {method} not yet implemented")
        
        else:
            raise ValueError(f"Unknown method: {method}")
    
    def _format_block(self, block: Dict) -> Dict:
        """Format block for JSON-RPC response"""
        return {
            "number": hex(block.get("number", 0)),
            "hash": block.get("hash", "").hex() if block.get("hash") else None,
            "parentHash": block.get("parentHash", "").hex() if block.get("parentHash") else None,
            "timestamp": hex(block.get("timestamp", 0)),
            "transactions": block.get("transactions", []),
            "gasUsed": hex(block.get("gasUsed", 0)),
            "gasLimit": hex(block.get("gasLimit", 0)),
        }
    
    def _format_receipt(self, receipt: Dict) -> Dict:
        """Format transaction receipt for JSON-RPC response"""
        return {
            "transactionHash": receipt.get("transactionHash", "").hex() if receipt.get("transactionHash") else None,
            "blockNumber": hex(receipt.get("blockNumber", 0)),
            "blockHash": receipt.get("blockHash", "").hex() if receipt.get("blockHash") else None,
            "status": hex(receipt.get("status", 0)),
            "gasUsed": hex(receipt.get("gasUsed", 0)),
            "logs": receipt.get("logs", []),
        }
    
    async def start(self):
        """Start RPC server"""
        import uvicorn
        import sys
        
        logger.info(f"[START] Starting RPC Server on {self.host}:{self.port}")
        logger.info(f"   Upstream: {self.upstream_rpc_url}")
        
        # Configure logging to prevent INFO messages from being prefixed with ERROR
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
            app=self.app,
            host=self.host,
            port=self.port,
            log_level="info",
            log_config=log_config  # Use custom log config
        )
        server = uvicorn.Server(config)
        await server.serve()
    
    def run(self):
        """Run RPC server (blocking)"""
        import uvicorn
        import sys
        
        # Configure logging to prevent INFO messages from being prefixed with ERROR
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
        
        uvicorn.run(
            self.app, 
            host=self.host, 
            port=self.port,
            log_config=log_config  # Use custom log config
        )


def create_rpc_server(
    upstream_rpc_url: Optional[str] = None,
    port: int = 8545,
    host: str = "0.0.0.0"
) -> Optional[RPCServer]:
    """
    Create and return RPC server instance
    
    Args:
        upstream_rpc_url: Upstream RPC URL (defaults to env var)
        port: Port to listen on
        host: Host to bind to
    
    Returns:
        RPCServer instance or None if disabled
    """
    # Get upstream RPC from env if not provided
    if not upstream_rpc_url:
        upstream_rpc_url = os.getenv("POLYGON_RPC_URL") or os.getenv("POLYGON_TESTNET_RPC_URL")
    
    if not upstream_rpc_url:
        logger.warning("No upstream RPC URL configured, RPC server disabled")
        return None
    
    # Check if RPC server is enabled
    enable_rpc = os.getenv("ENABLE_RPC_SERVER", "false").lower() == "true"
    if not enable_rpc:
        logger.info("RPC server disabled (set ENABLE_RPC_SERVER=true to enable)")
        return None
    
    try:
        server = RPCServer(
            upstream_rpc_url=upstream_rpc_url,
            port=port,
            host=host
        )
        return server
    except Exception as e:
        logger.error(f"Failed to create RPC server: {e}")
        return None

