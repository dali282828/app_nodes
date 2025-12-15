"""
Lightweight caching for network nodes
Uses Redis if available, falls back to in-memory cache
"""
import json
import hashlib
import logging
from typing import Optional, Any
import time

logger = logging.getLogger(__name__)

class NodeCache:
    """Simple cache for network nodes with Redis fallback"""
    
    def __init__(self):
        self._redis_client = None
        self._memory_cache = {}
        self._use_memory = True
        self._init_redis()
    
    def _init_redis(self):
        """Try to connect to Redis"""
        try:
            import redis
            # Try local Redis
            try:
                self._redis_client = redis.Redis(
                    host='localhost',
                    port=6379,
                    decode_responses=True,
                    socket_connect_timeout=1,
                    socket_timeout=1
                )
                self._redis_client.ping()
                self._use_memory = False
                logger.info("✅ Redis cache connected")
            except:
                # Check if Redis is in Docker
                import subprocess
                result = subprocess.run(
                    ["docker", "ps", "--filter", "name=redis", "--format", "{{.Names}}"],
                    capture_output=True,
                    text=True,
                    timeout=2
                )
                if result.returncode == 0 and result.stdout.strip():
                    # Redis in Docker, try connecting
                    try:
                        self._redis_client = redis.Redis(
                            host='localhost',
                            port=6379,
                            decode_responses=True,
                            socket_connect_timeout=1
                        )
                        self._redis_client.ping()
                        self._use_memory = False
                        logger.info("✅ Redis cache connected (Docker)")
                    except:
                        pass
        except ImportError:
            logger.debug("Redis not available, using memory cache")
        except Exception as e:
            logger.debug(f"Redis connection failed: {e}, using memory cache")
    
    def get(self, key: str, default: Any = None) -> Optional[Any]:
        """Get value from cache"""
        try:
            if self._redis_client and not self._use_memory:
                value = self._redis_client.get(key)
                if value:
                    return json.loads(value)
            else:
                if key in self._memory_cache:
                    entry = self._memory_cache[key]
                    # Check expiration
                    if entry.get('expires_at') and entry['expires_at'] < time.time():
                        del self._memory_cache[key]
                        return default
                    return entry['value']
        except Exception as e:
            logger.debug(f"Cache get error: {e}")
        
        return default
    
    def set(self, key: str, value: Any, ttl: Optional[int] = None):
        """Set value in cache"""
        try:
            serialized = json.dumps(value, default=str)
            
            if self._redis_client and not self._use_memory:
                if ttl:
                    self._redis_client.setex(key, ttl, serialized)
                else:
                    self._redis_client.set(key, serialized)
            else:
                entry = {
                    'value': value,
                    'expires_at': time.time() + ttl if ttl else None
                }
                self._memory_cache[key] = entry
                # Limit memory cache size
                if len(self._memory_cache) > 1000:
                    oldest_key = next(iter(self._memory_cache))
                    del self._memory_cache[oldest_key]
        except Exception as e:
            logger.debug(f"Cache set error: {e}")
    
    def delete(self, key: str):
        """Delete value from cache"""
        try:
            if self._redis_client and not self._use_memory:
                self._redis_client.delete(key)
            else:
                self._memory_cache.pop(key, None)
        except Exception as e:
            logger.debug(f"Cache delete error: {e}")


# Global cache instance
_cache_instance: Optional[NodeCache] = None

def get_cache() -> NodeCache:
    """Get cache instance"""
    global _cache_instance
    if _cache_instance is None:
        _cache_instance = NodeCache()
    return _cache_instance

