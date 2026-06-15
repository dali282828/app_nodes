"""
Secure Platform Server for Nodes
Implements strict security controls - READ ONLY operations
"""
from fastapi import FastAPI, Request, HTTPException, Depends, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import uvicorn
import threading
import os
from typing import Optional, Dict, Any, List
import logging
from sqlalchemy.orm import Session
from sqlalchemy import func

try:
    from jose import jwt, JWTError
    JWT_AVAILABLE = True
except ImportError:
    jwt = None
    JWTError = Exception
    JWT_AVAILABLE = False

logger = logging.getLogger(__name__)

# Try to import API key cache
try:
    from src.api_key_cache import get_api_key_cache, initialize_api_key_cache
    API_KEY_CACHE_AVAILABLE = True
except ImportError:
    API_KEY_CACHE_AVAILABLE = False
    logger.warning("API key cache not available")

# Try to import backend modules (if available)
# If not available, use standalone security implementations
try:
    import sys
    import os
    # Add backend to path if available
    backend_path = os.path.join(os.path.dirname(__file__), '..', '..', '..', 'backend')
    if os.path.exists(backend_path):
        sys.path.insert(0, backend_path)
    
    from app.core.database_security import SecureDatabaseConnection
    from app.core.input_validation import InputValidator
    from app.core.audit_logger import AuditLogger
    from app.core.rate_limiter import RateLimiter
    from app.models.user import User
    from app.models.model import Model
    from app.models.node import Node
    from app.models.wallet import AdminWallet, WalletNetwork
    from app.core.config import settings
    SECURITY_MODULES_AVAILABLE = True
except ImportError as e:
    # Fallback: Use standalone implementations
    SECURITY_MODULES_AVAILABLE = False
    logger.warning(f"Backend security modules not available ({e}), using standalone security")
    
    # Standalone security implementations
    class StandaloneAuditLogger:
        @staticmethod
        def log_access(*args, **kwargs):
            logger.info(f"AUDIT: Access attempt - {kwargs}")
        
        @staticmethod
        def log_data_access(*args, **kwargs):
            logger.info(f"AUDIT: Data access - {kwargs}")
        
        @staticmethod
        def log_security_event(*args, **kwargs):
            logger.warning(f"AUDIT: Security event - {kwargs}")
        
        @staticmethod
        def log_admin_action(*args, **kwargs):
            logger.info(f"AUDIT: Admin action - {kwargs}")
        
        @staticmethod
        def log_write_operation_attempt(*args, **kwargs):
            logger.warning(f"AUDIT: Write operation blocked - {kwargs}")
    
    class StandaloneRateLimiter:
        def __init__(self):
            self.requests = {}
        
        def get_identifier(self, request):
            return request.client.host if request.client else "unknown"
        
        def check_rate_limit(self, identifier, endpoint_type="default"):
            # Simple rate limiting (200 requests per minute)
            import time
            now = time.time()
            if identifier not in self.requests:
                self.requests[identifier] = []
            requests = [r for r in self.requests[identifier] if r > now - 60]
            if len(requests) >= 200:
                raise HTTPException(429, "Rate limit exceeded")
            requests.append(now)
            self.requests[identifier] = requests
    
    # Use standalone implementations
    AuditLogger = StandaloneAuditLogger()
    RateLimiter = StandaloneRateLimiter()
    settings = type('Settings', (), {
        'SECRET_KEY': os.getenv('SECRET_KEY', 'change-me-in-production'),
        'ALGORITHM': 'HS256'
    })()

class SecurePlatformServer:
    """
    Secure platform server with strict access controls
    READ-ONLY operations only - no data modification allowed
    """
    
    def __init__(self, port: int = 8001):
        self.port = port
        self.app = FastAPI(title="AIForge Platform Node (Secure)", version="0.2.0")
        self.server_thread: Optional[threading.Thread] = None
        self.running = False
        self.server_process: Optional[uvicorn.Server] = None
        
        # Initialize security components
        if SECURITY_MODULES_AVAILABLE:
            self.rate_limiter = RateLimiter()
        else:
            # Use standalone rate limiter
            self.rate_limiter = RateLimiter() if 'RateLimiter' in globals() else None
        
        # Add security middleware
        self._add_security_middleware()
        
        # Register secure routes
        self._register_secure_routes()
    
    def _add_security_middleware(self):
        """Add security middleware"""
        
        # CORS - restrict origins (more secure than *)
        allowed_origins = [
            "https://frontend-one-delta-78.vercel.app",
            "https://*.vercel.app",
            "http://localhost:5173",
            "http://localhost:3000",
        ]
        
        self.app.add_middleware(
            CORSMiddleware,
            allow_origins=allowed_origins,
            allow_credentials=True,
            allow_methods=["GET"],  # Only GET allowed for read-only
            allow_headers=["Authorization", "Content-Type", "X-Wallet-Address", "X-Wallet-Network"],
            expose_headers=[],
        )
        
        # Security headers middleware
        @self.app.middleware("http")
        async def add_security_headers(request: Request, call_next):
            response = await call_next(request)
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["X-XSS-Protection"] = "1; mode=block"
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
            response.headers["X-Node-Backend"] = "read-only"
            return response
        
        # Block all write operations
        @self.app.middleware("http")
        async def block_write_operations(request: Request, call_next):
            """
            BLOCK ALL WRITE OPERATIONS
            Nodes can only serve read requests
            """
            # Allow health checks
            if request.url.path in ["/health", "/api/health", "/"]:
                return await call_next(request)
            
            # Block all write methods
            if request.method in ["POST", "PUT", "DELETE", "PATCH"]:
                client_ip = request.client.host if request.client else "unknown"
                
                # Log security event
                if SECURITY_MODULES_AVAILABLE:
                    AuditLogger.log_write_operation_attempt(
                        user_id=None,
                        endpoint=request.url.path,
                        method=request.method,
                        ip_address=client_ip,
                        blocked=True
                    )
                
                raise HTTPException(
                    status_code=403,
                    detail="Write operations are not allowed on node backends. "
                           "All modifications must go through the main backend: "
                           "https://backend.infitask.com"
                )
            
            return await call_next(request)
        
        # Rate limiting middleware
        if self.rate_limiter:
            @self.app.middleware("http")
            async def rate_limit_middleware(request: Request, call_next):
                # Skip rate limiting for health checks
                if request.url.path in ["/health", "/api/health"]:
                    return await call_next(request)
                
                identifier = self.rate_limiter.get_identifier(request)
                endpoint_type = "node"  # Nodes have their own rate limit
                
                try:
                    self.rate_limiter.check_rate_limit(identifier, endpoint_type)
                except HTTPException:
                    raise  # Re-raise rate limit exception
                
                return await call_next(request)
    
    def _register_secure_routes(self):
        """Register secure read-only routes"""
        
        @self.app.get("/")
        async def root():
            return {
                "message": "AIForge Platform Node (Secure)",
                "version": "0.2.0",
                "type": "platform_node",
                "mode": "read-only",
                "security": "enabled"
            }
        
        @self.app.get("/health")
        async def health():
            return {
                "status": "healthy",
                "type": "platform_node",
                "mode": "read-only",
                "port": self.port
            }
        
        @self.app.get("/api/health")
        async def api_health():
            """API health check"""
            return {"status": "ok", "service": "platform_node", "mode": "read-only"}
        
        # ========== READ-ONLY ENDPOINTS ==========
        
        @self.app.get("/api/models")
        async def list_models(
            authorization: Optional[str] = Header(None),
            request: Request = None
        ):
            """
            List models - READ ONLY
            Requires authentication
            """
            client_ip = request.client.host if request.client else "unknown"
            
            # Verify JWT token
            try:
                user = self._verify_jwt_token(authorization)
                
                # Log access
                if SECURITY_MODULES_AVAILABLE:
                    AuditLogger.log_access(
                        user_id=user.id,
                        endpoint="/api/models",
                        method="GET",
                        ip_address=client_ip,
                        success=True
                    )
                
                # If backend modules available, query database
                if SECURITY_MODULES_AVAILABLE:
                    db = self._get_readonly_db()
                    models = db.query(Model).filter(
                        Model.is_published == True
                    ).limit(100).all()
                    result = [
                        {
                            "id": m.id,
                            "name": m.name,
                            "description": m.description,
                            "version": m.version,
                            "is_published": m.is_published,
                        }
                        for m in models
                    ]
                    return {"object": "list", "data": result}
                else:
                    # Standalone: Return empty list (can't access database without backend)
                    logger.warning("Database access not available, returning empty list")
                    return {"object": "list", "data": []}
            
            except HTTPException:
                raise
            except Exception as e:
                logger.error(f"Error listing models: {e}")
                if SECURITY_MODULES_AVAILABLE:
                    AuditLogger.log_access(
                        user_id=None,
                        endpoint="/api/models",
                        method="GET",
                        ip_address=client_ip,
                        success=False,
                        details={"error": str(e)}
                    )
                raise HTTPException(status_code=500, detail="Internal server error")
        
        @self.app.get("/api/models/my-models")
        async def my_models(
            authorization: Optional[str] = Header(None),
            request: Request = None
        ):
            """
            Get user's models - READ ONLY
            Only returns models owned by authenticated user
            """
            client_ip = request.client.host if request.client else "unknown"
            
            # Verify JWT token
            user = self._verify_jwt_token(authorization)
            
            # Log access
            if SECURITY_MODULES_AVAILABLE:
                AuditLogger.log_data_access(
                    user_id=user.id,
                    resource_type="model",
                    resource_id=0,  # All user's models
                    action="read",
                    authorized=True
                )
            
            # If backend modules available, query database
            if SECURITY_MODULES_AVAILABLE:
                db = self._get_readonly_db()
                models = db.query(Model).filter(
                    Model.owner_id == user.id
                ).all()
                return [{"id": m.id, "name": m.name, "description": m.description} for m in models]
            else:
                # Standalone: Return empty list
                logger.warning("Database access not available, returning empty list")
                return []
        
        @self.app.get("/api/admin/stats")
        async def admin_stats_readonly(
            x_wallet_address: str = Header(..., alias="X-Wallet-Address"),
            x_wallet_network: str = Header(..., alias="X-Wallet-Network"),
            request: Request = None
        ):
            """
            Admin stats - READ ONLY (view only, no modifications)
            Requires admin wallet verification
            """
            client_ip = request.client.host if request.client else "unknown"
            
            # Verify admin wallet
            if not self._is_admin_wallet(x_wallet_address, x_wallet_network):
                if SECURITY_MODULES_AVAILABLE:
                    AuditLogger.log_security_event(
                        event_type="unauthorized_admin_access",
                        severity="high",
                        details={
                            "wallet_address": x_wallet_address,
                            "network": x_wallet_network
                        },
                        ip_address=client_ip
                    )
                raise HTTPException(403, "Not authorized as admin")
            
            # If backend modules available, query database
            if SECURITY_MODULES_AVAILABLE:
                db = self._get_readonly_db()
                stats = {
                    "total_users": db.query(func.count(User.id)).scalar(),
                    "total_nodes": db.query(func.count(Node.id)).scalar(),
                    "total_models": db.query(func.count(Model.id)).scalar(),
                }
            else:
                # Standalone: Return placeholder stats
                stats = {
                    "total_users": 0,
                    "total_nodes": 0,
                    "total_models": 0,
                    "note": "Database access not available in standalone mode"
                }
            
            if SECURITY_MODULES_AVAILABLE:
                AuditLogger.log_admin_action(
                    admin_user_id=0,  # Wallet-based admin
                    action="view_stats",
                    target_type="platform",
                    target_id=None,
                    ip_address=client_ip
                )
            
            return stats
    
    def _verify_jwt_token(self, authorization: Optional[str]):
        """
        Verify JWT token - READ ONLY validation
        Cannot create tokens, only validates existing ones
        Returns user_id if valid
        """
        if not authorization:
            raise HTTPException(401, "Authorization required")
        
        if not JWT_AVAILABLE or jwt is None:
            raise HTTPException(503, "JWT validation not available - install python-jose")
        
        try:
            token = authorization.replace("Bearer ", "")
            
            # Decode token
            payload = jwt.decode(
                token,
                settings.SECRET_KEY,
                algorithms=[settings.ALGORITHM]
            )
            
            user_id = int(payload.get("sub"))
            
            # If backend modules available, verify user in database
            if SECURITY_MODULES_AVAILABLE:
                db = self._get_readonly_db()
                user = db.query(User).filter(User.id == user_id).first()
                if not user or not user.is_active:
                    raise HTTPException(401, "Invalid or inactive user")
                return user
            else:
                # Standalone: just return user_id
                return type('User', (), {'id': user_id})()
        except JWTError as e:
            raise HTTPException(401, f"Invalid token: {str(e)}")
        except Exception as e:
            logger.error(f"JWT verification error: {e}")
            raise HTTPException(401, f"Authentication failed: {str(e)}")
    
    def _is_admin_wallet(self, wallet_address: str, network: str) -> bool:
        """
        Verify admin wallet - READ ONLY check
        Uses environment variable (no database write needed)
        """
        # Normalize address
        if network.lower() in ['ethereum', 'polygon']:
            normalized = wallet_address.lower()
        else:
            normalized = wallet_address
        
        # Check environment variable (always available, no DB needed)
        admin_wallets = os.getenv("ADMIN_WALLETS", "").split(",")
        admin_list = [w.strip().lower() for w in admin_wallets if w.strip()]
        
        if normalized in admin_list:
            return True
        
        # Check database (read-only query) if available
        if SECURITY_MODULES_AVAILABLE:
            try:
                db = self._get_readonly_db()
                admin_wallet = db.query(AdminWallet).filter(
                    AdminWallet.wallet_address == normalized,
                    AdminWallet.network == WalletNetwork(network.lower()),
                    AdminWallet.is_active == True
                ).first()
                return admin_wallet is not None
            except Exception as e:
                logger.error(f"Error checking admin wallet: {e}")
        
        # Fallback: Only check environment variable
        return False
    
    def _verify_api_key(self, api_key: Optional[str]) -> Optional[Dict[str, Any]]:
        """
        Verify API key using blockchain cache (fast, no database needed)
        Falls back to database if cache not available
        """
        if not api_key:
            return None
        
        # Try API key cache first (blockchain-based, works without database)
        if API_KEY_CACHE_AVAILABLE:
            cache = get_api_key_cache()
            if cache:
                subscription_data = cache.validate_api_key(api_key)
                if subscription_data:
                    logger.debug(f"API key validated via blockchain cache")
                    return subscription_data
        
        # Fallback to database if available
        if SECURITY_MODULES_AVAILABLE:
            try:
                import hashlib
                db = self._get_readonly_db()
                from app.models.api_service import APISubscription
                from datetime import datetime
                
                api_key_hash = hashlib.sha256(api_key.encode()).hexdigest()
                subscription = db.query(APISubscription).filter(
                    APISubscription.api_key_hash == api_key_hash,
                    APISubscription.is_active == True
                ).first()
                
                if subscription:
                    # Check expiration
                    if subscription.expires_at and subscription.expires_at < datetime.utcnow():
                        return None
                    
                    return {
                        "api_key_hash": api_key_hash,
                        "subscription_id": subscription.id,
                        "service_id": subscription.service_id,
                        "is_active": subscription.is_active,
                        "expires_at": subscription.expires_at.timestamp() if subscription.expires_at else None
                    }
            except Exception as e:
                logger.error(f"Error validating API key in database: {e}")
        
        return None
    
    def _get_readonly_db(self) -> Session:
        """Get read-only database session"""
        if not SECURITY_MODULES_AVAILABLE:
            raise HTTPException(503, "Database security modules not available")
        
        try:
            engine = SecureDatabaseConnection.create_readonly_connection()
            from sqlalchemy.orm import sessionmaker
            SessionLocal = sessionmaker(bind=engine)
            return SessionLocal()
        except Exception as e:
            logger.error(f"Error creating read-only database connection: {e}")
            raise HTTPException(503, "Database service unavailable")
    
    def start(self):
        """Start platform server in background thread"""
        if self.running:
            print("Platform server already running", flush=True)
            return
        
        def run_server():
            import sys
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
                access_log=False,
                log_config=log_config
            )
            self.server_process = uvicorn.Server(config)
            self.server_process.run()
        
        self.server_thread = threading.Thread(target=run_server, daemon=True)
        self.server_thread.start()
        self.running = True
        print(f"Secure platform server started on port {self.port} (READ-ONLY MODE)", flush=True)
        print(f"Platform service URL: http://localhost:{self.port}", flush=True)
    
    def stop(self):
        """Stop platform server"""
        if not self.running:
            return
        
        self.running = False
        if self.server_process:
            self.server_process.should_exit = True
        print("Platform server stopped", flush=True)
    
    def is_running(self) -> bool:
        """Check if server is running"""
        return self.running

