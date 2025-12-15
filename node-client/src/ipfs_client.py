import requests
from typing import Optional
from src.config import config

# Try to import ipfshttpclient, make it optional
try:
    import ipfshttpclient
    IPFS_AVAILABLE = True
except ImportError:
    IPFS_AVAILABLE = False
    ipfshttpclient = None

class IPFSClient:
    def __init__(self):
        self.client = None
        self.gateway = config.IPFS_GATEWAY
        self._connect()
    
    def _connect(self):
        """Connect to IPFS node"""
        # Use HTTP API directly instead of Multiaddr pattern
        # Multiaddr doesn't support hostnames like "localhost"
        self.client = None
        self.ipfs_api_url = f"http://{config.IPFS_HOST}:{config.IPFS_PORT}/api/v0"
        self._ipfs_available = False
        
        # Test connection silently (only log if successful)
        try:
            response = requests.post(f"{self.ipfs_api_url}/version", timeout=2)
            if response.status_code == 200:
                self._ipfs_available = True
                # Only log success, not failures (gateway fallback is expected)
        except Exception:
            # IPFS node not available - silent fail, will use gateway
            self._ipfs_available = False
    
    def download_file(self, cid: str, output_path: str) -> bool:
        """Download file from IPFS by CID"""
        import os
        
        # Try direct IPFS HTTP API first (only if available)
        if self._ipfs_available and self.ipfs_api_url:
            try:
                # Use IPFS HTTP API to get file
                response = requests.post(
                    f"{self.ipfs_api_url}/get",
                    params={"arg": cid},
                    stream=True,
                    timeout=300
                )
                response.raise_for_status()
                
                os.makedirs(os.path.dirname(output_path) or '.', exist_ok=True)
                
                with open(output_path, 'wb') as f:
                    for chunk in response.iter_content(chunk_size=8192):
                        f.write(chunk)
                return True
            except Exception:
                # Silent fallback to gateway
                pass
        
        # Fallback to gateway
        try:
            gateway_url = f"{self.gateway}/ipfs/{cid}"
            response = requests.get(gateway_url, stream=True, timeout=300)
            response.raise_for_status()
            
            os.makedirs(os.path.dirname(output_path) or '.', exist_ok=True)
            
            with open(output_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    f.write(chunk)
            return True
        except Exception as e:
            print(f"Gateway download failed: {e}")
            return False
    
    def upload_file(self, file_path: str) -> Optional[str]:
        """Upload file to IPFS and return CID"""
        if not self._ipfs_available or not self.ipfs_api_url:
            # IPFS node not available - return None silently
            return None
        
        try:
            # Use IPFS HTTP API to add file
            with open(file_path, 'rb') as f:
                files = {'file': f}
                response = requests.post(
                    f"{self.ipfs_api_url}/add",
                    files=files,
                    timeout=300
                )
                response.raise_for_status()
                result = response.json()
                
                cid = result.get('Hash')
                if cid:
                    # Try to pin it
                    try:
                        requests.post(
                            f"{self.ipfs_api_url}/pin/add",
                            params={"arg": cid},
                            timeout=10
                        )
                    except:
                        pass  # Pin is optional
                
                return cid
        except Exception as e:
            print(f"Failed to upload to IPFS: {e}")
            return None
    
    def pin(self, cid: str) -> bool:
        """Pin content to IPFS"""
        if not self.ipfs_api_url:
            return False
        
        try:
            response = requests.post(
                f"{self.ipfs_api_url}/pin/add",
                params={"arg": cid},
                timeout=10
            )
            response.raise_for_status()
            return True
        except Exception as e:
            print(f"Failed to pin IPFS content: {e}")
            return False

