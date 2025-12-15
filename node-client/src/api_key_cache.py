"""
API Key Cache Service
Syncs API keys from blockchain for fast validation without database access
"""
import logging
import hashlib
import time
import threading
from typing import Optional, Dict, Any
from datetime import datetime, timedelta
from web3 import Web3
from web3.exceptions import Web3Exception

logger = logging.getLogger(__name__)

class APIKeyCache:
    """
    In-memory cache of API keys synced from blockchain
    Allows fast validation without database access
    """
    
    def __init__(self, web3: Optional[Web3] = None, contract_address: Optional[str] = None):
        self.web3 = web3
        self.contract_address = contract_address
        self.contract = None
        self.cache: Dict[str, Dict[str, Any]] = {}  # api_key_hash -> data
        self.last_sync = 0
        self.sync_interval = 300  # Sync every 5 minutes
        self.lock = threading.Lock()
        self.running = False
        self.sync_thread = None
        
        if web3 and contract_address:
            self._load_contract()
    
    def _load_contract(self):
        """Load APIKeyRegistry contract ABI"""
        try:
            # Minimal ABI for APIKeyRegistry
            abi = [
                {
                    "inputs": [{"internalType": "bytes32", "name": "apiKeyHash", "type": "bytes32"}],
                    "name": "isValidAPIKey",
                    "outputs": [
                        {"internalType": "bool", "name": "isValid", "type": "bool"},
                        {
                            "components": [
                                {"internalType": "bytes32", "name": "apiKeyHash", "type": "bytes32"},
                                {"internalType": "address", "name": "owner", "type": "address"},
                                {"internalType": "uint256", "name": "serviceId", "type": "uint256"},
                                {"internalType": "uint256", "name": "subscriptionId", "type": "uint256"},
                                {"internalType": "uint256", "name": "expiresAt", "type": "uint256"},
                                {"internalType": "bool", "name": "isActive", "type": "bool"},
                                {"internalType": "uint256", "name": "registeredAt", "type": "uint256"}
                            ],
                            "internalType": "struct APIKeyRegistry.APIKeyData",
                            "name": "data",
                            "type": "tuple"
                        }
                    ],
                    "stateMutability": "view",
                    "type": "function"
                },
                {
                    "inputs": [{"internalType": "uint256", "name": "serviceId", "type": "uint256"}],
                    "name": "getServiceKeys",
                    "outputs": [{"internalType": "bytes32[]", "name": "keys", "type": "bytes32[]"}],
                    "stateMutability": "view",
                    "type": "function"
                }
            ]
            
            self.contract = self.web3.eth.contract(
                address=Web3.to_checksum_address(self.contract_address),
                abi=abi
            )
            logger.info(f"APIKeyRegistry contract loaded: {self.contract_address}")
        except Exception as e:
            logger.error(f"Failed to load APIKeyRegistry contract: {e}")
            self.contract = None
    
    def start_sync(self):
        """Start background sync thread"""
        if self.running:
            return
        
        if not self.contract:
            logger.warning("APIKeyRegistry contract not loaded, cache sync disabled")
            return
        
        self.running = True
        self.sync_thread = threading.Thread(target=self._sync_loop, daemon=True, name="APIKeyCache-Sync")
        self.sync_thread.start()
        logger.info("API key cache sync started")
    
    def stop_sync(self):
        """Stop background sync thread"""
        self.running = False
        if self.sync_thread:
            self.sync_thread.join(timeout=5)
        logger.info("API key cache sync stopped")
    
    def _sync_loop(self):
        """Background sync loop"""
        while self.running:
            try:
                self.sync_from_blockchain()
                time.sleep(self.sync_interval)
            except Exception as e:
                logger.error(f"Error in API key cache sync loop: {e}")
                time.sleep(60)  # Retry after 1 minute on error
    
    def sync_from_blockchain(self):
        """Sync API keys from blockchain contract"""
        if not self.contract:
            return
        
        try:
            # For now, we'll validate keys on-demand
            # Full sync would require iterating all services (can be optimized later)
            self.last_sync = time.time()
            logger.debug("API key cache sync completed (on-demand validation mode)")
        except Exception as e:
            logger.error(f"Error syncing API keys from blockchain: {e}")
    
    def validate_api_key(self, api_key: str) -> Optional[Dict[str, Any]]:
        """
        Validate API key using cache (fast, no database needed)
        
        Args:
            api_key: The API key string
            
        Returns:
            Dict with subscription data if valid, None if invalid
        """
        if not api_key:
            return None
        
        # Hash the API key
        api_key_hash = hashlib.sha256(api_key.encode()).hexdigest()
        api_key_hash_bytes = bytes.fromhex(api_key_hash)
        
        # Check cache first
        with self.lock:
            cached = self.cache.get(api_key_hash)
            if cached:
                # Check if expired
                if cached.get("expires_at") and cached["expires_at"] < time.time():
                    del self.cache[api_key_hash]
                    return None
                
                if cached.get("is_active", False):
                    return cached
        
        # If not in cache, check blockchain
        if self.contract:
            try:
                result = self.contract.functions.isValidAPIKey(api_key_hash_bytes).call()
                isValid, data = result
                
                if isValid:
                    # Convert to dict and cache
                    subscription_data = {
                        "api_key_hash": api_key_hash,
                        "owner": data[1],  # owner address
                        "service_id": data[2],  # serviceId
                        "subscription_id": data[3],  # subscriptionId
                        "expires_at": data[4] if data[4] > 0 else None,  # expiresAt
                        "is_active": data[5],  # isActive
                        "registered_at": data[6],  # registeredAt
                        "validated_at": time.time()
                    }
                    
                    # Cache it
                    with self.lock:
                        self.cache[api_key_hash] = subscription_data
                    
                    return subscription_data
            except Exception as e:
                logger.error(f"Error validating API key on blockchain: {e}")
        
        return None
    
    def clear_cache(self):
        """Clear the cache"""
        with self.lock:
            self.cache.clear()
        logger.info("API key cache cleared")
    
    def get_cache_stats(self) -> Dict[str, Any]:
        """Get cache statistics"""
        with self.lock:
            return {
                "cached_keys": len(self.cache),
                "last_sync": self.last_sync,
                "sync_interval": self.sync_interval,
                "contract_loaded": self.contract is not None,
                "contract_address": self.contract_address
            }

# Global instance
_api_key_cache: Optional[APIKeyCache] = None

def get_api_key_cache() -> Optional[APIKeyCache]:
    """Get global API key cache instance"""
    return _api_key_cache

def initialize_api_key_cache(web3: Optional[Web3] = None, contract_address: Optional[str] = None):
    """Initialize global API key cache"""
    global _api_key_cache
    
    if contract_address and web3:
        _api_key_cache = APIKeyCache(web3, contract_address)
        _api_key_cache.start_sync()
        logger.info("API key cache initialized")
    else:
        logger.warning("API key cache not initialized (no contract address or web3)")

