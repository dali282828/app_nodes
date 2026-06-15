import http.server
import socketserver
import threading
import json
import os
from typing import Optional

class StorageServer:
    """
    Simple server for Proof of Availability (PoA) checks.
    In Phase 1, it just responds with node status and capacity info.
    """
    def __init__(self, port: int, host: str = "0.0.0.0", node_id: Optional[str] = None, storage_path: Optional[str] = None):
        self.port = port
        self.host = host
        self.node_id = node_id
        self.storage_path = storage_path
        self.server: Optional[socketserver.TCPServer] = None
        self.thread: Optional[threading.Thread] = None
        self.running = False

    def start(self):
        if self.running:
            return
            
        handler = self.create_handler(self.node_id, self.storage_path)
        try:
            # Allow address reuse to avoid "address already in use" errors on restart
            socketserver.TCPServer.allow_reuse_address = True
            self.server = socketserver.TCPServer((self.host, self.port), handler)
            self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
            self.thread.start()
            self.running = True
            print(f"[OK] Storage PoA Server started on {self.host}:{self.port}", flush=True)
        except Exception as e:
            print(f"[ERROR] Failed to start Storage PoA Server on {self.port}: {e}", flush=True)

    def stop(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.running = False
            print("Storage PoA Server stopped", flush=True)

    @staticmethod
    def create_handler(node_id: Optional[str], storage_path: Optional[str]):
        class PoAHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == '/status' or self.path == '/':
                    self.send_response(200)
                    self.send_header('Content-type', 'application/json')
                    self.end_headers()
                    status = {
                        "status": "online",
                        "node_id": node_id,
                        "service": "AIForge Storage Contribution",
                        "version": "1.0.0",
                        "storage_path": storage_path,
                        "files_available": self._count_files()
                    }
                    self.wfile.write(json.dumps(status).encode())
                elif self.path == '/list':
                    self.send_response(200)
                    self.send_header('Content-type', 'application/json')
                    self.end_headers()
                    files = self._list_files()
                    self.wfile.write(json.dumps({"files": files}).encode())
                else:
                    self.send_response(404)
                    self.end_headers()
            
            def _count_files(self):
                if not storage_path or not os.path.exists(storage_path):
                    return 0
                count = 0
                for _, _, filenames in os.walk(storage_path):
                    count += len(filenames)
                return count

            def _list_files(self):
                if not storage_path or not os.path.exists(storage_path):
                    return []
                files = []
                for root, _, filenames in os.walk(storage_path):
                    for f in filenames:
                        rel_path = os.path.relpath(os.path.join(root, f), storage_path)
                        size = os.path.getsize(os.path.join(root, f))
                        files.append({"name": rel_path, "size_bytes": size})
                return files

            def log_message(self, format, *args):
                # Suppress standard logging to keep node output clean
                pass
                
        return PoAHandler
