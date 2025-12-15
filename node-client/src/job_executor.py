import os
import json
import time
import shutil
from typing import Dict, Any, Optional
from src.config import config
from src.docker_manager import DockerManager
from src.ipfs_client import IPFSClient
from src.coordinator_client import CoordinatorClient
from src.model_runner import get_model_runner
from src.resource_monitor import ResourceMonitor

class JobExecutor:
    def __init__(self, coordinator_client: CoordinatorClient):
        self.coordinator = coordinator_client
        self.docker = DockerManager()
        self.ipfs = IPFSClient()
        self.job_work_dir = config.JOB_WORK_DIR
        os.makedirs(self.job_work_dir, exist_ok=True)
        
        # Get model runner for inference jobs
        resource_info = ResourceMonitor.get_resource_info()
        model_runner_type = resource_info.get("model_runner_type")
        model_runner_version = resource_info.get("model_runner_version")
        self.model_runner = get_model_runner(model_runner_type, model_runner_version) if model_runner_type else None
    
    def execute_job(self, job: Dict[str, Any]) -> Dict[str, Any]:
        """Execute a job"""
        job_id = job.get("id")
        job_type = job.get("type", "test")
        
        # Normalize job type to lowercase for comparison
        job_type_lower = str(job_type).lower()
        
        print(f"Starting job {job_id} of type {job_type} (normalized: {job_type_lower})", flush=True)
        
        # Handle inference jobs using model runners
        if job_type_lower == "inference":
            return self._execute_inference_job(job)
        
        # Handle training/finetune jobs
        if job_type_lower == "finetune":
            from src.training_handler import execute_training_job
            work_dir = os.path.join(self.job_work_dir, f"training_{job.get('id')}")
            os.makedirs(work_dir, exist_ok=True)
            return execute_training_job(self.coordinator, self.ipfs, job, work_dir, config)
        
        # Handle import jobs (HuggingFace, GitHub) - check both lowercase and uppercase
        if job_type_lower == "import":
            return self._execute_import_job(job)
        
        # Create work directory for this job
        work_dir = os.path.join(self.job_work_dir, f"job_{job_id}")
        os.makedirs(work_dir, exist_ok=True)
        
        try:
            # Update status to running
            self.coordinator.update_job_status(job_id, "running", progress=0.0)
            
            # Download required files from IPFS
            if job.get("input_files"):
                print("Downloading input files...")
                for file_info in job["input_files"]:
                    cid = file_info.get("cid")
                    file_path = file_info.get("path")
                    if cid and file_path:
                        full_path = os.path.join(work_dir, file_path)
                        if not self.ipfs.download_file(cid, full_path):
                            raise Exception(f"Failed to download file {cid}")
                self.coordinator.update_job_status(job_id, "running", progress=0.2)
            
            # Prepare job configuration
            job_config = {
                "job_id": job_id,
                "image": job.get("docker_image", "python:3.11"),
                "command": job.get("command", ["python", "-c", "print('Job completed')"]),
                "environment": job.get("environment", {}),
                "memory_limit": job.get("memory_limit"),
                "cpu_limit": job.get("cpu_limit"),
                "gpus": job.get("gpus")
            }
            
            # Execute in Docker container
            if self.docker.is_available() and self.docker.client:
                print("Executing job in Docker container...")
                container_id = self.docker.create_job_container(job_config, work_dir)
                
                if not container_id:
                    raise Exception("Failed to create Docker container")
                
                # Wait for container to complete
                self.coordinator.update_job_status(job_id, "running", progress=0.5)
                
                try:
                    container = self.docker.client.containers.get(container_id)
                    exit_code = container.wait(timeout=config.JOB_TIMEOUT)
                    
                    # Get logs
                    logs = self.docker.get_container_logs(container_id)
                    
                    # Clean up
                    self.docker.stop_container(container_id)
                    
                    if exit_code != 0:
                        raise Exception(f"Container exited with code {exit_code}: {logs}")
                    
                    result = {
                        "exit_code": exit_code,
                        "logs": logs,
                        "output_dir": work_dir
                    }
                except Exception as e:
                    print(f"Docker execution failed: {e}, falling back to direct execution")
                    result = self._execute_directly(job_config, work_dir)
            else:
                # Fallback: execute directly (not recommended for production)
                print("Docker not available, executing directly...")
                result = self._execute_directly(job_config, work_dir)
            
            # Upload output files to IPFS if any
            output_cid = None
            if job.get("output_files"):
                print("Uploading output files...")
                for output_file in job["output_files"]:
                    file_path = os.path.join(work_dir, output_file)
                    if os.path.exists(file_path):
                        cid = self.ipfs.upload_file(file_path)
                        if cid:
                            output_cid = cid
                            break
            
            self.coordinator.update_job_status(job_id, "running", progress=0.9)
            
            # Mark job as complete
            self.coordinator.complete_job(job_id, result, output_cid)
            
            print(f"Job {job_id} completed successfully")
            return result
            
        except Exception as e:
            error_msg = str(e)
            print(f"Job {job_id} failed: {error_msg}")
            self.coordinator.update_job_status(
                job_id, 
                "failed", 
                error=error_msg
            )
            raise
        finally:
            # Cleanup work directory (optional, keep for debugging)
            # shutil.rmtree(work_dir, ignore_errors=True)
            pass
    
    def _execute_directly(self, job_config: Dict[str, Any], work_dir: str) -> Dict[str, Any]:
        """Execute job directly without Docker (fallback)"""
        import subprocess
        
        command = job_config.get("command", [])
        env = os.environ.copy()
        env.update(job_config.get("environment", {}))
        env["WORK_DIR"] = work_dir
        
        result = subprocess.run(
            command,
            cwd=work_dir,
            env=env,
            capture_output=True,
            text=True,
            timeout=config.JOB_TIMEOUT
        )
        
        return {
            "exit_code": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr
        }
    
    def _execute_inference_job(self, job: Dict[str, Any]) -> Dict[str, Any]:
        """Execute an inference job using model runner"""
        job_id = job.get("id")
        job_config = job.get("config", {})
        
        # Check if this is a video inference job
        inference_type = job_config.get("inference_type", "text")
        
        if inference_type == "video":
            return self._execute_video_inference_job(job)
        
        print(f"Executing inference job {job_id} using model runner", flush=True)
        
        try:
            # Update status to running
            self.coordinator.update_job_status(job_id, "running", progress=0.0)
            
            if not self.model_runner:
                raise Exception("No model runner available. Cannot execute inference job.")
            
            if not self.model_runner.is_available():
                raise Exception(f"Model runner {self.model_runner.runner_type} is not available")
            
            # Extract inference parameters from job config
            messages = job_config.get("messages", [])
            model_name = job_config.get("model", "llama2")  # Default model
            temperature = job_config.get("temperature", 0.7)
            max_tokens = job_config.get("max_tokens")
            
            if not messages:
                raise Exception("No messages provided in inference job config")
            
            print(f"Using model: {model_name}", flush=True)
            print(f"Running inference with {len(messages)} message(s)...", flush=True)
            
            # Update progress
            self.coordinator.update_job_status(job_id, "running", progress=0.3)
            
            # Run inference - pass model name as parameter if runner supports it
            if hasattr(self.model_runner, 'generate'):
                # Check if generate method accepts model parameter
                import inspect
                sig = inspect.signature(self.model_runner.generate)
                if 'model' in sig.parameters:
                    inference_result = self.model_runner.generate(
                        messages=messages,
                        temperature=temperature,
                        max_tokens=max_tokens,
                        model=model_name
                    )
                else:
                    # Fallback: add model to first message
                    messages_with_model = messages.copy()
                    if messages_with_model and isinstance(messages_with_model[0], dict):
                        messages_with_model[0] = {**messages_with_model[0], "model": model_name}
                    inference_result = self.model_runner.generate(
                        messages=messages_with_model,
                        temperature=temperature,
                        max_tokens=max_tokens
                    )
            else:
                raise Exception("Model runner does not support generate method")
            
            # Update progress
            self.coordinator.update_job_status(job_id, "running", progress=0.9)
            
            # Prepare result
            result = {
                "content": inference_result.get("content", ""),
                "model": inference_result.get("model", model_name),
                "usage": inference_result.get("usage", 0),
                "tokens_used": inference_result.get("usage", 0)
            }
            
            print(f"Inference completed. Generated {len(result['content'])} characters", flush=True)
            
            # Mark job as complete
            self.coordinator.complete_job(job_id, result, None)
            
            print(f"Job {job_id} completed successfully", flush=True)
            return result
            
        except Exception as e:
            error_msg = str(e)
            print(f"Inference job {job_id} failed: {error_msg}", flush=True)
            self.coordinator.update_job_status(
                job_id,
                "failed",
                error=error_msg
            )
            raise
    
    def _execute_video_inference_job(self, job: Dict[str, Any]) -> Dict[str, Any]:
        """Execute a video inference job"""
        job_id = job.get("id")
        job_config = job.get("config", {})
        
        print(f"Executing video inference job {job_id}", flush=True)
        
        try:
            # Update status to running
            self.coordinator.update_job_status(job_id, "running", progress=0.0)
            
            # Create work directory
            work_dir = os.path.join(self.job_work_dir, f"video_inference_{job_id}")
            os.makedirs(work_dir, exist_ok=True)
            
            # Download video file
            video_path = None
            video_cid = job_config.get("video_cid")
            video_path_config = job_config.get("video_path")
            video_filename = job_config.get("video_filename", "input_video.mp4")
            
            if video_cid:
                # Download from IPFS
                print(f"Downloading video from IPFS: {video_cid}", flush=True)
                video_path = os.path.join(work_dir, video_filename)
                if not self.ipfs.download_file(video_cid, video_path):
                    raise Exception(f"Failed to download video file from IPFS: {video_cid}")
                self.coordinator.update_job_status(job_id, "running", progress=0.2)
            elif video_path_config:
                # Use provided path (MinIO or local)
                video_path = video_path_config
                if not os.path.exists(video_path):
                    raise Exception(f"Video file not found at path: {video_path}")
            else:
                raise Exception("No video file provided (video_cid or video_path required)")
            
            # Get model information
            model_id = job_config.get("model_id")
            model_name = job_config.get("model_name", "video_model")
            parameters = job_config.get("parameters", {})
            prompt = parameters.get("prompt")
            
            print(f"Processing video with model: {model_name}", flush=True)
            print(f"Video file: {video_path}", flush=True)
            
            # Update progress
            self.coordinator.update_job_status(job_id, "running", progress=0.3)
            
            # Process video (placeholder - in production, this would use actual video model)
            # For now, we'll create a placeholder output
            output_video_path = os.path.join(work_dir, "output_video.mp4")
            
            # TODO: Implement actual video model inference
            # This is a placeholder that would be replaced with:
            # - Load video model
            # - Process video frames
            # - Apply model transformations
            # - Save output video
            
            # For now, copy input as output (placeholder)
            import shutil
            shutil.copy(video_path, output_video_path)
            
            print(f"Video processing completed (placeholder)", flush=True)
            self.coordinator.update_job_status(job_id, "running", progress=0.8)
            
            # Upload output video to IPFS
            output_cid = None
            try:
                output_cid = self.ipfs.upload_file(output_video_path)
                print(f"Uploaded output video to IPFS: {output_cid}", flush=True)
            except Exception as e:
                print(f"Warning: Failed to upload output to IPFS: {e}", flush=True)
            
            # Prepare result
            result = {
                "status": "success",
                "input_video": video_filename,
                "output_video_cid": output_cid,
                "output_video_path": output_video_path if not output_cid else None,
                "model_id": model_id,
                "model_name": model_name,
                "message": "Video inference completed (placeholder implementation)"
            }
            
            # Add output files info
            output_files = []
            if output_cid:
                output_files.append({
                    "cid": output_cid,
                    "path": "output_video.mp4",
                    "filename": "output_video.mp4"
                })
            
            print(f"Video inference job {job_id} completed successfully", flush=True)
            self.coordinator.update_job_status(job_id, "running", progress=0.95)
            
            # Mark job as complete
            self.coordinator.complete_job(job_id, result, None)
            
            return result
            
        except Exception as e:
            error_msg = str(e)
            print(f"Video inference job {job_id} failed: {error_msg}", flush=True)
            self.coordinator.update_job_status(
                job_id,
                "failed",
                error=error_msg
            )
            raise
    
    def _execute_import_job(self, job: Dict[str, Any]) -> Dict[str, Any]:
        """Execute an import job (HuggingFace or GitHub)"""
        job_id = job.get("id")
        job_config = job.get("config", {})
        import_type = job_config.get("import_type")
        
        print(f"Executing import job {job_id} for {import_type}", flush=True)
        
        try:
            # Update status to running
            self.coordinator.update_job_status(job_id, "running", progress=0.1)
            
            if import_type == "huggingface":
                return self._import_from_huggingface(job_id, job_config)
            elif import_type == "github":
                return self._import_from_github(job_id, job_config)
            else:
                raise Exception(f"Unknown import type: {import_type}")
                
        except Exception as e:
            error_msg = str(e)
            print(f"Import job {job_id} failed: {error_msg}", flush=True)
            self.coordinator.update_job_status(
                job_id,
                "failed",
                error=error_msg
            )
            raise
    
    def _import_from_huggingface(self, job_id: str, config: Dict[str, Any]) -> Dict[str, Any]:
        """Import model from HuggingFace"""
        import requests
        import tempfile
        import os
        
        model_id = config.get("model_id")
        revision = config.get("revision", "main")
        files = config.get("files")
        group_id = config.get("group_id")
        user_id = config.get("user_id")
        
        print(f"Importing HuggingFace model: {model_id}@{revision}", flush=True)
        
        # Update progress
        self.coordinator.update_job_status(job_id, "running", progress=0.2)
        
        # Try to import huggingface_hub
        try:
            from huggingface_hub import hf_hub_download, snapshot_download
        except ImportError:
            error_msg = (
                "huggingface_hub library not installed. "
                "Install it with: pip install huggingface_hub\n"
                "Or install all node-client dependencies: pip install -r requirements.txt"
            )
            print(f"ERROR: {error_msg}", flush=True)
            raise Exception(error_msg)
        
        # Disable tqdm progress bar to avoid "ERROR:" prefix on progress messages
        import os
        import sys
        from io import StringIO
        
        # Set environment variable to disable progress bars
        os.environ['HF_HUB_DISABLE_PROGRESS_BARS'] = '1'
        
        # Create a null tqdm class that outputs nothing
        class NullTqdm:
            def __init__(self, *args, **kwargs):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def update(self, n=1):
                pass
            def close(self):
                pass
        
        # Download model files
        downloaded_files = []
        if files:
            # Download specific files
            total_files = len(files)
            for idx, file_name in enumerate(files):
                # Update progress during download (0.2 to 0.4)
                progress = 0.2 + (idx / total_files) * 0.2
                self.coordinator.update_job_status(job_id, "running", progress=progress)
                
                # Suppress progress bar by redirecting stderr
                old_stderr = sys.stderr
                sys.stderr = StringIO()
                try:
                    file_path = hf_hub_download(
                        repo_id=model_id,
                        filename=file_name,
                        revision=revision
                    )
                    downloaded_files.append(file_path)
                    print(f"Downloaded file {idx+1}/{total_files}: {file_name}", flush=True)
                finally:
                    sys.stderr = old_stderr
        else:
            # Download entire model - this can take a long time
            print(f"Downloading entire model (this may take several minutes)...", flush=True)
            # Update progress before download starts
            self.coordinator.update_job_status(job_id, "running", progress=0.25)
            
            # Suppress progress bar by redirecting stderr
            old_stderr = sys.stderr
            sys.stderr = StringIO()
            try:
                model_path = snapshot_download(
                    repo_id=model_id,
                    revision=revision
                )
                print(f"Model download completed: {model_path}", flush=True)
            finally:
                sys.stderr = old_stderr
            
            # Update progress after download
            self.coordinator.update_job_status(job_id, "running", progress=0.4)
            
            # Get all files in the directory
            for root, dirs, files_list in os.walk(model_path):
                for file in files_list:
                    downloaded_files.append(os.path.join(root, file))
        
        if not downloaded_files:
            raise Exception("No files found to import")
        
        # Update progress after all files downloaded
        self.coordinator.update_job_status(job_id, "running", progress=0.5)
        
        # Read the first file (or largest file)
        main_file = downloaded_files[0]
        file_size = os.path.getsize(main_file)
        
        # Upload to storage if file is not too large
        storage_result = {}
        ipfs_pinned = False
        
        if file_size <= 1024 * 1024 * 1024:  # <= 1GB
            try:
                with open(main_file, 'rb') as f:
                    file_content = f.read()
                
                # Upload to IPFS via this node
                cid = self.ipfs.upload_file(main_file)
                if cid:
                    storage_result['ipfs_cid'] = cid
                    storage_result['ipfs_gateway_url'] = f"http://localhost:8080/ipfs/{cid}"
                    # Pin the content
                    try:
                        self.ipfs.pin(cid)
                        ipfs_pinned = True
                    except:
                        pass
            except Exception as e:
                print(f"Warning: Failed to upload to IPFS: {e}", flush=True)
        
        # Update progress
        self.coordinator.update_job_status(job_id, "running", progress=0.8)
        
        # Get model info from HuggingFace API
        hf_data = {}
        try:
            api_url = f"https://huggingface.co/api/models/{model_id}"
            hf_response = requests.get(api_url, timeout=10)
            if hf_response.status_code == 200:
                hf_data = hf_response.json()
        except:
            pass
        
        # Prepare model data for backend
        model_name = model_id.split('/')[-1]
        description = hf_data.get('safetensors', {}).get('description') or hf_data.get('description') or f"Imported from HuggingFace: {model_id}"
        file_format = main_file.split('.')[-1] if '.' in main_file else None
        
        model_data = {
            "name": model_name,
            "description": description,
            "version": revision,
            "group_id": group_id,
            "owner_id": user_id,
            "ipfs_cid": storage_result.get('ipfs_cid'),
            "minio_path": None,  # Will be set by backend if needed
            "file_size": file_size,
            "file_format": file_format,
            "license": "open",
            "source": "huggingface",
            "source_url": f"https://huggingface.co/{model_id}"
        }
        
        # Call backend API to create model record
        import httpx
        backend_url = self.coordinator.base_url.rstrip('/')
        
        with httpx.Client(timeout=30.0) as client:
            # Create model via backend API
            response = client.post(
                f"{backend_url}/api/models/import/complete",
                json={
                    "job_id": job_id,
                    "model_data": model_data
                }
            )
            response.raise_for_status()
            result_data = response.json()
        
        # Update progress
        self.coordinator.update_job_status(job_id, "running", progress=0.95)
        
        # Mark job as complete
        result = {
            "model_id": result_data.get("model_id"),
            "model_name": model_name,
            "ipfs_cid": storage_result.get('ipfs_cid'),
            "ipfs_pinned": ipfs_pinned
        }
        
        self.coordinator.complete_job(job_id, result, storage_result.get('ipfs_cid'))
        
        print(f"Import job {job_id} completed successfully. Model ID: {result_data.get('model_id')}", flush=True)
        return result
    
    def _import_from_github(self, job_id: str, config: Dict[str, Any]) -> Dict[str, Any]:
        """Import model from GitHub"""
        import requests
        import tempfile
        import zipfile
        import os
        
        owner = config.get("owner")
        repo = config.get("repo")
        branch = config.get("branch", "main")
        path = config.get("path")
        files = config.get("files")
        group_id = config.get("group_id")
        user_id = config.get("user_id")
        
        print(f"Importing GitHub repo: {owner}/{repo}@{branch}", flush=True)
        
        # Update progress
        self.coordinator.update_job_status(job_id, "running", progress=0.2)
        
        # Download repository as zip
        zip_url = f"https://github.com/{owner}/{repo}/archive/refs/heads/{branch}.zip"
        if branch and '/' in branch:
            zip_url = f"https://github.com/{owner}/{repo}/archive/refs/tags/{branch}.zip"
        
        # Download zip file
        zip_response = requests.get(zip_url, timeout=60, stream=True)
        if zip_response.status_code != 200:
            raise Exception(f"Repository or branch not found: {owner}/{repo}@{branch}")
        
        # Update progress
        self.coordinator.update_job_status(job_id, "running", progress=0.4)
        
        # Extract zip to temp directory
        with tempfile.TemporaryDirectory() as temp_dir:
            zip_path = os.path.join(temp_dir, 'repo.zip')
            with open(zip_path, 'wb') as f:
                for chunk in zip_response.iter_content(chunk_size=8192):
                    f.write(chunk)
            
            # Extract zip
            extract_dir = os.path.join(temp_dir, 'extracted')
            with zipfile.ZipFile(zip_path, 'r') as zip_ref:
                zip_ref.extractall(extract_dir)
            
            # Find extracted folder
            extracted_folders = [f for f in os.listdir(extract_dir) if os.path.isdir(os.path.join(extract_dir, f))]
            if not extracted_folders:
                raise Exception("No files found in repository")
            
            repo_root = os.path.join(extract_dir, extracted_folders[0])
            
            # Navigate to specified path if provided
            target_path = repo_root
            if path:
                target_path = os.path.join(repo_root, path)
                if not os.path.exists(target_path):
                    raise Exception(f"Path not found in repository: {path}")
            
            # Collect files to upload
            files_to_upload = []
            if files:
                # Specific files requested
                for file_name in files:
                    file_path = os.path.join(target_path, file_name)
                    if os.path.isfile(file_path):
                        files_to_upload.append(file_path)
                    else:
                        raise Exception(f"File not found: {file_name}")
            else:
                # Find model files
                model_extensions = ['.safetensors', '.pth', '.pt', '.onnx', '.bin', '.ckpt', '.h5', '.pb', '.gguf', '.ggml']
                excluded_extensions = ['.txt', '.md', '.pdf', '.png', '.jpg', '.jpeg', '.gif', '.svg', '.json', '.yaml', '.yml', '.py', '.js', '.ts', '.html', '.css']
                
                model_files = []
                for root, dirs, files in os.walk(target_path):
                    for file in files:
                        file_lower = file.lower()
                        file_path = os.path.join(root, file)
                        file_size = os.path.getsize(file_path)
                        
                        if file_size < 1024:  # Skip very small files
                            continue
                        
                        if any(file_lower.endswith(ext) for ext in excluded_extensions):
                            continue
                        
                        if any(file_lower.endswith(ext) for ext in model_extensions):
                            model_files.append((file_path, file_size))
                
                # Sort by size (largest first)
                model_files.sort(key=lambda x: x[1], reverse=True)
                files_to_upload = [f[0] for f in model_files[:1]]  # Take the largest one
            
            if not files_to_upload:
                raise Exception("No files found to import")
            
            # Update progress
            self.coordinator.update_job_status(job_id, "running", progress=0.6)
            
            # Get main file
            main_file = files_to_upload[0]
            file_size = os.path.getsize(main_file)
            file_format = main_file.split('.')[-1] if '.' in main_file else 'bin'
            
            # Upload to storage if file is not too large
            storage_result = {}
            ipfs_pinned = False
            
            if file_size <= 1024 * 1024 * 1024:  # <= 1GB
                try:
                    # Upload to IPFS via this node
                    cid = self.ipfs.upload_file(main_file)
                    if cid:
                        storage_result['ipfs_cid'] = cid
                        storage_result['ipfs_gateway_url'] = f"http://localhost:8080/ipfs/{cid}"
                        # Pin the content
                        try:
                            self.ipfs.pin(cid)
                            ipfs_pinned = True
                        except:
                            pass
                except Exception as e:
                    print(f"Warning: Failed to upload to IPFS: {e}", flush=True)
            
            # Update progress
            self.coordinator.update_job_status(job_id, "running", progress=0.8)
            
            # Get repo info from GitHub API
            repo_info = {}
            try:
                api_url = f"https://api.github.com/repos/{owner}/{repo}"
                api_response = requests.get(api_url, timeout=10)
                if api_response.status_code == 200:
                    repo_info = api_response.json()
            except:
                pass
            
            # Prepare model data
            file_basename = os.path.basename(main_file)
            file_name_without_ext = file_basename.split('.')[0] if '.' in file_basename else file_basename
            
            generic_names = ['readme', 'license', 'setup', 'config', 'requirements', 'main', 'index', 'app']
            if file_name_without_ext.lower() in generic_names or len(file_name_without_ext) < 3:
                model_name = repo.replace('-', ' ').replace('_', ' ').title()
            else:
                model_name = file_name_without_ext.replace('-', ' ').replace('_', ' ').title()
                if len(model_name) < 3:
                    model_name = repo.replace('-', ' ').replace('_', ' ').title()
            
            description = repo_info.get('description') or f"Imported from GitHub: {owner}/{repo}"
            if path:
                description += f" (path: {path})"
            
            model_data = {
                "name": model_name,
                "description": description,
                "version": branch,
                "group_id": group_id,
                "owner_id": user_id,
                "ipfs_cid": storage_result.get('ipfs_cid'),
                "minio_path": None,
                "file_size": file_size,
                "file_format": file_format,
                "license": "open",
                "source": "github",
                "source_url": f"https://github.com/{owner}/{repo}",
                "github_repo_url": f"https://github.com/{owner}/{repo}",
                "github_repo_owner": owner,
                "github_repo_name": repo,
                "github_release_tag": branch if '/' not in branch else None
            }
            
            # Call backend API to create model record
            import httpx
            backend_url = self.coordinator.base_url.rstrip('/')
            
            with httpx.Client(timeout=30.0) as client:
                response = client.post(
                    f"{backend_url}/api/models/import/complete",
                    json={
                        "job_id": job_id,
                        "model_data": model_data
                    }
                )
                response.raise_for_status()
                result_data = response.json()
            
            # Update progress
            self.coordinator.update_job_status(job_id, "running", progress=0.95)
            
            # Mark job as complete
            result = {
                "model_id": result_data.get("model_id"),
                "model_name": model_name,
                "ipfs_cid": storage_result.get('ipfs_cid'),
                "ipfs_pinned": ipfs_pinned
            }
            
            self.coordinator.complete_job(job_id, result, storage_result.get('ipfs_cid'))
            
            print(f"Import job {job_id} completed successfully. Model ID: {result_data.get('model_id')}", flush=True)
            return result

