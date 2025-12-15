"""
Training Job Handler
Handles training/finetune job execution
"""
import os
import json
import subprocess
import time
from typing import Dict, Any

# Try to import autotrain-advanced, but make it optional
AUTOTRAIN_AVAILABLE = False
try:
    from autotrain import train
    AUTOTRAIN_AVAILABLE = True
except ImportError:
    pass

def execute_training_job(coordinator, ipfs_client, job: Dict[str, Any], work_dir: str, config) -> Dict[str, Any]:
    """Execute a training/finetune job"""
    job_id = job.get("id")
    job_config = job.get("config", {})
    
    print(f"Executing training job {job_id}", flush=True)
    
    try:
        # Update status to running
        coordinator.update_job_status(job_id, "running", progress=0.0)
        
        # Extract training configuration
        base_model = job_config.get("base_model")
        dataset_cid = job_config.get("dataset_cid")
        dataset_path = job_config.get("dataset_path")
        training_framework = job_config.get("framework", "huggingface")
        
        # Hyperparameters
        hyperparams = job_config.get("hyperparameters", {})
        learning_rate = hyperparams.get("learning_rate", 2e-5)
        num_epochs = hyperparams.get("num_epochs", 3)
        batch_size = hyperparams.get("batch_size", 4)
        output_model_name = job_config.get("output_model_name", f"finetuned-{base_model}")
        
        print(f"Training configuration:", flush=True)
        print(f"  Base model: {base_model}", flush=True)
        print(f"  Framework: {training_framework}", flush=True)
        print(f"  Epochs: {num_epochs}, LR: {learning_rate}, Batch size: {batch_size}", flush=True)
        
        # Download base model if it's an IPFS CID
        model_dir = os.path.join(work_dir, "model")
        os.makedirs(model_dir, exist_ok=True)
        
        if base_model and base_model.startswith("Qm"):  # IPFS CID
            print(f"Downloading base model from IPFS: {base_model}", flush=True)
            if not ipfs_client.download_file(base_model, os.path.join(model_dir, "model")):
                raise Exception(f"Failed to download base model from IPFS: {base_model}")
            coordinator.update_job_status(job_id, "running", progress=0.1)
        else:
            print(f"Using model name: {base_model}", flush=True)
        
        # Download training dataset
        dataset_dir = os.path.join(work_dir, "dataset")
        os.makedirs(dataset_dir, exist_ok=True)
        
        dataset_file = None
        if dataset_cid:
            print(f"Downloading dataset from IPFS: {dataset_cid}", flush=True)
            dataset_file = os.path.join(dataset_dir, "dataset.json")
            if not ipfs_client.download_file(dataset_cid, dataset_file):
                raise Exception(f"Failed to download dataset from IPFS: {dataset_cid}")
            coordinator.update_job_status(job_id, "running", progress=0.2)
        elif dataset_path:
            print(f"Using dataset path: {dataset_path}", flush=True)
            dataset_file = dataset_path
        else:
            raise Exception("No dataset provided (dataset_cid or dataset_path required)")
        
        # Prepare training script
        training_script = prepare_training_script(
            work_dir=work_dir,
            framework=training_framework,
            base_model=base_model,
            dataset_path=dataset_file,
            output_dir=os.path.join(work_dir, "output"),
            hyperparams=hyperparams
        )
        
        coordinator.update_job_status(job_id, "running", progress=0.3)
        
        # Execute training
        print(f"Starting training...", flush=True)
        use_autotrain = hyperparams.get("use_autotrain", False)
        
        # Check if AutoTrain is requested but not available
        if use_autotrain and not AUTOTRAIN_AVAILABLE:
            print("WARNING: AutoTrain requested but not available. Falling back to HuggingFace.", flush=True)
            print("To enable AutoTrain, install it with: pip install autotrain-advanced", flush=True)
            print("Note: On Windows, this requires Visual Studio Build Tools for C++ compilation.", flush=True)
            use_autotrain = False
            # Regenerate script without AutoTrain
            training_script = prepare_training_script(
                work_dir=work_dir,
                framework=training_framework,
                base_model=base_model,
                dataset_path=dataset_file,
                output_dir=os.path.join(work_dir, "output"),
                hyperparams={**hyperparams, "use_autotrain": False}
            )
        
        training_result = run_training(
            training_script=training_script,
            work_dir=work_dir,
            framework=training_framework,
            gpus=job.get("gpus", 0),
            config=config,
            use_autotrain=use_autotrain
        )
        
        coordinator.update_job_status(job_id, "running", progress=0.7)
        
        # Upload trained model to IPFS
        output_dir = os.path.join(work_dir, "output")
        if os.path.exists(output_dir):
            print(f"Uploading trained model to IPFS...", flush=True)
            model_files = []
            for root, dirs, files in os.walk(output_dir):
                for file in files:
                    if file.endswith(('.safetensors', '.bin', '.pt', '.pth', '.onnx')):
                        model_files.append(os.path.join(root, file))
            
            if model_files:
                main_model_file = model_files[0]
                output_cid = ipfs_client.upload_file(main_model_file)
                if output_cid:
                    print(f"Model uploaded to IPFS: {output_cid}", flush=True)
                else:
                    raise Exception("Failed to upload model to IPFS")
            else:
                raise Exception("No model files found in output directory")
        else:
            raise Exception("Training output directory not found")
        
        coordinator.update_job_status(job_id, "running", progress=0.9)
        
        # Prepare result
        result = {
            "output_model_cid": output_cid,
            "output_model_name": output_model_name,
            "training_metrics": training_result.get("metrics", {}),
            "framework": training_framework,
            "hyperparameters": hyperparams,
            "training_time": training_result.get("training_time", 0)
        }
        
        print(f"Training completed successfully. Model CID: {output_cid}", flush=True)
        coordinator.complete_job(job_id, result, output_cid)
        
        return result
        
    except Exception as e:
        error_msg = str(e)
        print(f"Training job {job_id} failed: {error_msg}", flush=True)
        coordinator.update_job_status(job_id, "failed", error=error_msg)
        raise

def prepare_training_script(work_dir: str, framework: str, base_model: str, 
                           dataset_path: str, output_dir: str, hyperparams: dict) -> str:
    """Prepare training script based on framework"""
    script_path = os.path.join(work_dir, "train.py")
    
    # Check if AutoTrain is available and use it for lightweight training
    use_autotrain = hyperparams.get("use_autotrain", False) and AUTOTRAIN_AVAILABLE
    
    if use_autotrain:
        # Use AutoTrain for lightweight, no-code training
        script_path = os.path.join(work_dir, "train_autotrain.py")
        script_content = f'''#!/usr/bin/env python3
"""
Lightweight AutoTrain training script
"""
import os
import json
import subprocess
import sys

try:
    from autotrain import train
except ImportError:
    print("ERROR: AutoTrain not available. Please install with: pip install autotrain-advanced", flush=True)
    print("On Windows, this requires Visual Studio Build Tools for C++ compilation.", flush=True)
    sys.exit(1)

base_model = "{base_model}"
dataset_path = "{dataset_path}"
output_dir = "{output_dir}"

# Prepare AutoTrain configuration
config = {{
    "model": base_model,
    "data_path": dataset_path,
    "project_name": "aiforge-training",
    "task": "text_generation",  # or "text_classification", "image_classification"
    "epochs": {hyperparams.get("num_epochs", 3)},
    "learning_rate": {hyperparams.get("learning_rate", 2e-5)},
    "batch_size": {hyperparams.get("batch_size", 4)},
    "output_dir": output_dir,
}}

print("Starting AutoTrain training...", flush=True)
print(f"Config: {{json.dumps(config, indent=2)}}", flush=True)

# Run AutoTrain
try:
    result = train(**config)
    print("AutoTrain training completed successfully!", flush=True)
    print(f"Output saved to: {{output_dir}}", flush=True)
except Exception as e:
    print(f"AutoTrain training failed: {{e}}", flush=True)
    raise
'''
    elif framework == "huggingface":
        script_content = f'''#!/usr/bin/env python3
import json
import os
from transformers import AutoModelForCausalLM, AutoTokenizer, TrainingArguments, Trainer
from datasets import load_dataset
import torch

model_name = "{base_model}"
print(f"Loading model: {{model_name}}")
model = AutoModelForCausalLM.from_pretrained(model_name)
tokenizer = AutoTokenizer.from_pretrained(model_name)

if tokenizer.pad_token is None:
    tokenizer.pad_token = tokenizer.eos_token

print(f"Loading dataset: {dataset_path}")
dataset = load_dataset("json", data_files="{dataset_path}", split="train")

def tokenize_function(examples):
    return tokenizer(examples["text"], truncation=True, padding="max_length", max_length=512)

tokenized_dataset = dataset.map(tokenize_function, batched=True)

training_args = TrainingArguments(
    output_dir="{output_dir}",
    num_train_epochs={hyperparams.get("num_epochs", 3)},
    per_device_train_batch_size={hyperparams.get("batch_size", 4)},
    learning_rate={hyperparams.get("learning_rate", 2e-5)},
    save_strategy="epoch",
    logging_steps=10,
    remove_unused_columns=False,
)

trainer = Trainer(
    model=model,
    args=training_args,
    train_dataset=tokenized_dataset,
)

print("Starting training...")
trainer.train()

print(f"Saving model to {{output_dir}}")
trainer.save_model()
tokenizer.save_pretrained(output_dir)

print("Training completed!")
'''
    else:
        script_content = f'''#!/usr/bin/env python3
# Generic training script for {framework}
print("Training script for {framework}")
print("Base model: {base_model}")
print("Dataset: {dataset_path}")
print("Output: {output_dir}")
'''
    
    with open(script_path, "w") as f:
        f.write(script_content)
    
    os.chmod(script_path, 0o755)
    return script_path

def run_training(training_script: str, work_dir: str, framework: str, gpus: int, config, use_autotrain: bool = False) -> dict:
    """Execute training script"""
    start_time = time.time()
    
    # Use python3 if available, otherwise python
    python_cmd = "python3" if subprocess.run(["which", "python3"], capture_output=True).returncode == 0 else "python"
    cmd = [python_cmd, training_script]
    env = os.environ.copy()
    env["CUDA_VISIBLE_DEVICES"] = ",".join(map(str, range(gpus))) if gpus > 0 else ""
    
    # AutoTrain-specific environment setup
    if use_autotrain:
        env["AUTOTRAIN_PROJECT_NAME"] = "aiforge-training"
        env["AUTOTRAIN_NO_UPLOAD"] = "1"  # Don't upload to HuggingFace Hub
    
    try:
        result = subprocess.run(
            cmd,
            cwd=work_dir,
            env=env,
            capture_output=True,
            text=True,
            timeout=config.JOB_TIMEOUT
        )
        
        if result.returncode != 0:
            raise Exception(f"Training failed: {result.stderr}")
        
        metrics = {}
        for line in result.stdout.split("\\n"):
            if "loss" in line.lower():
                pass
        
        training_time = time.time() - start_time
        
        return {
            "metrics": metrics,
            "training_time": training_time,
            "stdout": result.stdout,
            "stderr": result.stderr
        }
    except subprocess.TimeoutExpired:
        raise Exception(f"Training timed out after {config.JOB_TIMEOUT} seconds")
    except Exception as e:
        raise Exception(f"Training execution failed: {str(e)}")

