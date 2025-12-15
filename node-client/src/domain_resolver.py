"""
Domain Resolver for Node Client

Resolves ai-forge-hub.u domain to backend URL with fallback.
Uses synchronous requests for compatibility with node client initialization.
"""

import requests
import json
import os
from typing import Optional

BACKEND_DOMAIN = "ai-forge-hub.u"
FALLBACK_BACKEND_URLS = [
    "https://aiforge-backend.fly.dev",
]

# Cache for resolved URLs
_url_cache: Optional[str] = None


def resolve_backend_url(domain: str = BACKEND_DOMAIN, timeout: float = 5.0) -> str:
    """
    Resolve backend URL from Unstoppable Domain.
    
    Uses synchronous requests for compatibility with node client initialization.
    
    Args:
        domain: Domain name to resolve (default: ai-forge-hub.u)
        timeout: Request timeout in seconds
        
    Returns:
        Resolved backend URL
    """
    global _url_cache
    
    # Check cache first
    if _url_cache:
        return _url_cache
    
    # Try Unstoppable Domains API
    try:
        url = _resolve_via_api(domain, timeout=timeout)
        if url:
            _url_cache = url
            print(f"[OK] Resolved {domain} -> {url} (via API)", flush=True)
            return url
    except Exception as e:
        print(f"[WARN] Failed to resolve {domain} via API: {e}", flush=True)
    
    # Use fallback URLs
    for fallback_url in FALLBACK_BACKEND_URLS:
        if _test_url(fallback_url, timeout=timeout):
            _url_cache = fallback_url
            print(f"[OK] Using fallback URL for {domain}: {fallback_url}", flush=True)
            return fallback_url
    
    # Last resort: return first fallback
    final_url = FALLBACK_BACKEND_URLS[0]
    print(f"[WARN] Using untested fallback URL for {domain}: {final_url}", flush=True)
    _url_cache = final_url
    return final_url


def _resolve_via_api(domain: str, record_type: str = "crypto.POLYGON.address", timeout: float = 5.0) -> Optional[str]:
    """
    Resolve domain via Unstoppable Domains API.
    
    Args:
        domain: Domain name
        record_type: Record type to fetch
        timeout: Request timeout
        
    Returns:
        Resolved URL or None
    """
    api_url = f"https://api.unstoppabledomains.com/resolve/domains/{domain}/records/{record_type}"
    
    try:
        response = requests.get(api_url, timeout=timeout)
        if response.status_code == 200:
            data = response.json()
            if "value" in data and data["value"]:
                return data["value"].strip()
    except requests.exceptions.Timeout:
        pass
    except requests.exceptions.RequestException as e:
        print(f"Request error resolving {domain}: {e}", flush=True)
    except Exception as e:
        print(f"Error resolving {domain} via API: {e}", flush=True)
    
    return None


def _test_url(url: str, timeout: float = 3.0) -> bool:
    """
    Test if a URL is reachable.
    
    Args:
        url: URL to test
        timeout: Request timeout
        
    Returns:
        True if reachable, False otherwise
    """
    try:
        # Try health check endpoint or root
        test_url = f"{url.rstrip('/')}/health" if not url.endswith("/health") else url
        response = requests.get(test_url, timeout=timeout, allow_redirects=True)
        return response.status_code < 500  # Accept 2xx, 3xx, 4xx (not 5xx)
    except Exception:
        return False


def clear_cache():
    """Clear the resolution cache."""
    global _url_cache
    _url_cache = None
    print("Cleared domain resolver cache", flush=True)

