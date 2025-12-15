# Windows Build Requirements

## AutoTrain Installation on Windows

The `autotrain-advanced` package requires compilation of native extensions (specifically `sentencepiece` and `ipadic`), which need a C++ compiler on Windows.

### Option 1: Install Visual Studio Build Tools (Recommended)

1. **Download Visual Studio Build Tools:**
   - Visit: https://visualstudio.microsoft.com/downloads/
   - Download "Build Tools for Visual Studio"

2. **Install C++ Build Tools:**
   - Run the installer
   - Select "Desktop development with C++" workload
   - This includes:
     - MSVC v143 - VS 2022 C++ x64/x86 build tools
     - Windows 10/11 SDK
     - C++ CMake tools

3. **Install AutoTrain:**
   ```powershell
   cd app_nodes\node-client
   .\venv\Scripts\python.exe -m pip install autotrain-advanced>=0.7.0
   ```

### Option 2: Use Pre-built Wheels (If Available)

Try installing with pre-built wheels (may not always work):
```powershell
.\venv\Scripts\python.exe -m pip install --only-binary :all: autotrain-advanced>=0.7.0
```

### Option 3: Skip AutoTrain (Current Setup)

The node client works fine without AutoTrain. Training jobs will use HuggingFace Transformers instead.

**Current Status:**
- ✅ Core dependencies installed
- ⚠️ AutoTrain optional (not installed)
- ✅ Node client fully functional for inference
- ⚠️ Training will use HuggingFace (not AutoTrain)

### Verification

Check if AutoTrain is available:
```powershell
.\venv\Scripts\python.exe -c "from autotrain import train; print('AutoTrain available!')"
```

If you see an `ImportError`, AutoTrain is not installed.

## Alternative: Use Linux/WSL

If you're having trouble with Windows builds, consider:
- Using Windows Subsystem for Linux (WSL2)
- Running the node client in a Linux container
- Using a Linux-based development environment

## Impact

**Without AutoTrain:**
- ✅ Node client runs normally
- ✅ Inference jobs work
- ✅ Training jobs work (using HuggingFace Transformers)
- ❌ AutoTrain-specific lightweight training features unavailable

**With AutoTrain:**
- ✅ All features available
- ✅ Lightweight, no-code training option
- ✅ Better resource management for training

