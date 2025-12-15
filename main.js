const { app, BrowserWindow, ipcMain, dialog, shell } = require('electron');
const path = require('path');
const { spawn } = require('child_process');
const fs = require('fs');

let mainWindow;
let nodeProcess = null;
let nodeStatus = {
  running: false,
  nodeId: null,
  connected: false,
  jobsCompleted: 0,
  jobsFailed: 0,
  earnings: 0,
  rpcServerRunning: false,
  rpcServerHost: null,
  rpcServerPort: null
};

// Check if running in development
const isDev = process.argv.includes('--dev');

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1200,
    height: 800,
    minWidth: 800,
    minHeight: 600,
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
      preload: path.join(__dirname, 'preload.js')
    },
    icon: fs.existsSync(path.join(__dirname, 'assets', 'icon.png')) 
      ? path.join(__dirname, 'assets', 'icon.png')
      : undefined,
    titleBarStyle: 'default',
    show: false
  });

  mainWindow.loadFile('index.html');

  // Show window when ready
  mainWindow.once('ready-to-show', () => {
    mainWindow.show();
    
    if (isDev) {
      mainWindow.webContents.openDevTools();
    }
  });

  mainWindow.on('closed', () => {
    mainWindow = null;
  });
}

// App event handlers
app.whenReady().then(() => {
  createWindow();

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createWindow();
    }
  });
});

app.on('window-all-closed', () => {
  // Stop node process before quitting
  if (nodeProcess) {
    stopNode();
  }
  
  if (process.platform !== 'darwin') {
    app.quit();
  }
});

// IPC Handlers
ipcMain.handle('get-node-status', () => {
  return nodeStatus;
});

ipcMain.handle('check-setup', async () => {
  const nodeClientDir = path.resolve(__dirname, 'node-client');
  const venvPath = process.platform === 'win32' 
    ? path.join(nodeClientDir, 'venv', 'Scripts', 'python.exe')
    : path.join(nodeClientDir, 'venv', 'bin', 'python3');
  
  const requirementsPath = path.join(nodeClientDir, 'requirements.txt');
  const mainPyPath = path.join(nodeClientDir, 'src', 'main.py');
  
  return {
    venvExists: fs.existsSync(venvPath),
    requirementsExists: fs.existsSync(requirementsPath),
    mainPyExists: fs.existsSync(mainPyPath),
    nodeClientDir: nodeClientDir
  };
});

ipcMain.handle('start-node', async (event, config) => {
  if (nodeProcess) {
    return { success: false, message: 'Node is already running' };
  }

  try {
    // Create config file
    const configPath = path.join(app.getPath('userData'), 'node-config.json');
    fs.writeFileSync(configPath, JSON.stringify(config, null, 2));

    // Start Python node client
    // Use local node-client folder (self-contained)
    const nodeClientDir = path.resolve(__dirname, 'node-client');
    const nodeClientPath = path.join(nodeClientDir, 'src', 'main.py');
    
    // Check if node-client files exist
    if (!fs.existsSync(nodeClientPath)) {
      return { 
        success: false, 
        message: 'Node client files not found. Please ensure the app is properly installed.' 
      };
    }
    
    // Try to use venv Python first, then system Python
    let pythonPath = null;
    if (process.platform === 'win32') {
      const venvPython = path.join(nodeClientDir, 'venv', 'Scripts', 'python.exe');
      if (fs.existsSync(venvPython)) {
        pythonPath = venvPython;
      } else {
        // Try different Python commands
        try {
          require('child_process').execSync('python --version', { stdio: 'ignore' });
          pythonPath = 'python';
        } catch {
          try {
            require('child_process').execSync('py --version', { stdio: 'ignore' });
            pythonPath = 'py';
          } catch {
            try {
              require('child_process').execSync('python3 --version', { stdio: 'ignore' });
              pythonPath = 'python3';
            } catch {
              return { success: false, message: 'Python not found. Please install Python 3.11+' };
            }
          }
        }
      }
    } else {
      const venvPython = path.join(nodeClientDir, 'venv', 'bin', 'python3');
      if (fs.existsSync(venvPython)) {
        pythonPath = venvPython;
      } else {
        pythonPath = 'python3';
        try {
          require('child_process').execSync('python3 --version', { stdio: 'ignore' });
        } catch {
          return { success: false, message: 'Python not found. Please install Python 3.11+' };
        }
      }
    }
    const pythonPathEnv = process.env.PYTHONPATH || '';
    const newPythonPath = pythonPathEnv 
      ? `${nodeClientDir}${path.delimiter}${pythonPathEnv}`
      : nodeClientDir;

    // Set initial status - process is starting
    nodeStatus.running = true;
    nodeStatus.connected = false; // Will be set to true after registration
    mainWindow.webContents.send('node-status-update', nodeStatus);

    // Build environment variables
    const envVars = {
      ...process.env,
      PYTHONPATH: newPythonPath,
      PYTHONUNBUFFERED: '1',  // Force unbuffered output
      COORDINATOR_URL: config.coordinatorUrl || 'https://aiforge-backend.fly.dev',
      NODE_NAME: config.nodeName || 'My Node',
      NODE_DESCRIPTION: config.description || '',
      GPU_ENABLED: config.gpuEnabled ? 'true' : 'false',
      MAX_CONCURRENT_JOBS: config.maxConcurrentJobs?.toString() || '1',
      WALLET_ADDRESS: config.walletAddress || '',
      WALLET_NETWORK: config.walletNetwork || 'tron',
      USER_EMAIL: config.userEmail || ''
    };
    
    // RPC Server configuration (for decentralized RPC)
    if (config.enableRpcServer) {
      envVars.ENABLE_RPC_SERVER = 'true';
      envVars.RPC_SERVER_PORT = (config.rpcServerPort || 8545).toString();
      envVars.RPC_SERVER_HOST = config.rpcServerHost || '0.0.0.0';
      if (config.rpcUpstreamUrl && config.rpcUpstreamUrl.trim()) {
        envVars.RPC_UPSTREAM_URL = config.rpcUpstreamUrl.trim();
      } else {
        // Default to public Polygon RPC if not specified
        envVars.RPC_UPSTREAM_URL = 'https://polygon-rpc.com';
      }
    } else {
      envVars.ENABLE_RPC_SERVER = 'false';
    }

    nodeProcess = spawn(pythonPath, ['-u', nodeClientPath], {  // -u flag forces unbuffered output
      cwd: nodeClientDir,
      env: envVars
    });

    // Buffer for incomplete lines
    let outputBuffer = '';
    
    nodeProcess.stdout.on('data', (data) => {
      const output = data.toString();
      console.log('Node output:', output);
      
      // Add to buffer and process complete lines
      outputBuffer += output;
      const lines = outputBuffer.split('\n');
      // Keep the last incomplete line in buffer
      outputBuffer = lines.pop() || '';
      
      // Process each complete line
      for (const line of lines) {
        const trimmedLine = line.trim();
        if (!trimmedLine) continue;
        
        // Parse resource stats JSON
        if (trimmedLine.startsWith('RESOURCE_STATS:')) {
          try {
            const jsonStr = trimmedLine.substring('RESOURCE_STATS:'.length);
            const stats = JSON.parse(jsonStr);
            mainWindow.webContents.send('resource-stats-update', stats);
          } catch (e) {
            console.error('Failed to parse resource stats:', e);
          }
          continue;
        }
        
        // Check if node client is starting
        if (trimmedLine.includes('Starting AIForge Node Client')) {
          nodeStatus.running = true;
          mainWindow.webContents.send('node-status-update', nodeStatus);
        }
        
        // Check for registration success messages (with or without exclamation)
        if (trimmedLine.includes('Node registered successfully') || 
            trimmedLine.includes('Node re-registered successfully')) {
          nodeStatus.running = true;
          nodeStatus.connected = true;
          // Try to extract node ID if not already set
          if (!nodeStatus.nodeId) {
            const match = trimmedLine.match(/(node-[\w-]+)/);
            if (match) {
              nodeStatus.nodeId = match[1] || match[0];
            }
          }
          mainWindow.webContents.send('node-status-update', nodeStatus);
        }
        
        // Parse node ID from "Node ID: ..." line
        if (trimmedLine.includes('Node ID:')) {
          let match = trimmedLine.match(/Node ID:\s*(node-[\w-]+)/i);
          if (!match) {
            match = trimmedLine.match(/Node ID:\s*([^\s\n]+)/i);
          }
          if (!match) {
            match = trimmedLine.match(/(node-[\w-]+)/);
          }
          if (match) {
            nodeStatus.nodeId = match[1] || match[0];
            nodeStatus.running = true;
            nodeStatus.connected = true;
            mainWindow.webContents.send('node-status-update', nodeStatus);
          }
        }
        
        // Check for heartbeat success
        if (trimmedLine.includes('Heartbeat sent')) {
          nodeStatus.connected = true;
          nodeStatus.running = true;
          mainWindow.webContents.send('node-status-update', nodeStatus);
        }
        
        // Check for "Node client running" message
        if (trimmedLine.includes('Node client running')) {
          nodeStatus.running = true;
          nodeStatus.connected = true;
          mainWindow.webContents.send('node-status-update', nodeStatus);
        }
        
        // Check for RPC server startup
        if (trimmedLine.includes('RPC Server started')) {
          const rpcMatch = trimmedLine.match(/RPC Server started on ([\d.]+):(\d+)/);
          if (rpcMatch) {
            nodeStatus.rpcServerRunning = true;
            nodeStatus.rpcServerHost = rpcMatch[1];
            nodeStatus.rpcServerPort = rpcMatch[2];
            mainWindow.webContents.send('node-status-update', nodeStatus);
            mainWindow.webContents.send('node-log', `✅ RPC Server: ${rpcMatch[1]}:${rpcMatch[2]}`);
          }
        }
        
        // Also check the full output buffer for patterns that might span lines
        const fullOutput = outputBuffer + '\n' + lines.join('\n');
        if (fullOutput.includes('Node registered successfully') || 
            fullOutput.includes('Node re-registered successfully')) {
          nodeStatus.running = true;
          nodeStatus.connected = true;
          if (!nodeStatus.nodeId) {
            const match = fullOutput.match(/(node-[\w-]+)/);
            if (match) {
              nodeStatus.nodeId = match[1] || match[0];
            }
          }
          mainWindow.webContents.send('node-status-update', nodeStatus);
        }
      }
      
      // Also check the raw output for immediate detection (before line processing)
      if (output.includes('Node registered successfully') || 
          output.includes('Node re-registered successfully') ||
          output.includes('Heartbeat sent') ||
          output.includes('Node client running')) {
        nodeStatus.running = true;
        nodeStatus.connected = true;
        // Extract node ID from output if present
        if (!nodeStatus.nodeId) {
          const match = output.match(/Node ID:\s*(node-[\w-]+)/i);
          if (match) {
            nodeStatus.nodeId = match[1] || match[0];
          }
        }
        mainWindow.webContents.send('node-status-update', nodeStatus);
      }
      
      // Check for RPC server startup in raw output
      if (output.includes('RPC Server started')) {
        const rpcMatch = output.match(/RPC Server started on ([\d.]+):(\d+)/);
        if (rpcMatch) {
          nodeStatus.rpcServerRunning = true;
          nodeStatus.rpcServerHost = rpcMatch[1];
          nodeStatus.rpcServerPort = rpcMatch[2];
          mainWindow.webContents.send('node-status-update', nodeStatus);
        }
      }
      
      // Parse job completion
      if (output.includes('Job') && output.includes('completed')) {
        nodeStatus.jobsCompleted++;
        mainWindow.webContents.send('node-status-update', nodeStatus);
      }
      
      // Send log to renderer
      mainWindow.webContents.send('node-log', output);
    });

    nodeProcess.stderr.on('data', (data) => {
      const error = data.toString();
      console.error('Node error:', error);
      mainWindow.webContents.send('node-log', `ERROR: ${error}`);
      
      // Check for registration failures
      if (error.includes('Registration failed') || error.includes('Failed to register')) {
        nodeStatus.connected = false;
        nodeStatus.running = false;
        mainWindow.webContents.send('node-status-update', nodeStatus);
      }
    });

    nodeProcess.on('close', (code) => {
      console.log(`Node process exited with code ${code}`);
      nodeStatus.running = false;
      nodeStatus.connected = false;
      nodeProcess = null;
      mainWindow.webContents.send('node-status-update', nodeStatus);
      mainWindow.webContents.send('node-log', `Node process exited with code ${code}`);
    });

    nodeProcess.on('error', (error) => {
      console.error('Failed to start node process:', error);
      nodeStatus.running = false;
      nodeStatus.connected = false;
      nodeProcess = null;
      mainWindow.webContents.send('node-status-update', nodeStatus);
      mainWindow.webContents.send('node-log', `ERROR: Failed to start node process: ${error.message}`);
    });

    return { success: true, message: 'Node started successfully' };
  } catch (error) {
    console.error('Error starting node:', error);
    return { success: false, message: error.message };
  }
});

ipcMain.handle('stop-node', async () => {
  if (!nodeProcess) {
    return { success: false, message: 'Node is not running' };
  }

  try {
    nodeProcess.kill();
    nodeProcess = null;
    nodeStatus.running = false;
    nodeStatus.connected = false;
    return { success: true, message: 'Node stopped successfully' };
  } catch (error) {
    return { success: false, message: error.message };
  }
});

ipcMain.handle('open-external', async (event, url) => {
  // Validate URL to prevent protocol-based attacks
  try {
    const parsedUrl = new URL(url);
    // Only allow http and https protocols
    if (!['http:', 'https:'].includes(parsedUrl.protocol)) {
      console.error('Invalid URL protocol:', parsedUrl.protocol);
      return { success: false, error: 'Invalid URL protocol. Only http and https are allowed.' };
    }
    await shell.openExternal(url);
    return { success: true };
  } catch (error) {
    console.error('Invalid URL:', error);
    return { success: false, error: 'Invalid URL format' };
  }
});

ipcMain.handle('get-app-version', () => {
  return app.getVersion();
});

// Auto-configure: Analyze system and recommend optimal settings
ipcMain.handle('analyze-system', async () => {
  try {
    const os = require('os');
    const { execSync } = require('child_process');
    
    // Get CPU info
    const cpuCount = os.cpus().length;
    const cpuModel = os.cpus()[0]?.model || 'Unknown';
    
    // Get memory info
    const totalMemoryGB = os.totalmem() / (1024 * 1024 * 1024);
    const freeMemoryGB = os.freemem() / (1024 * 1024 * 1024);
    
    // Check for GPU (NVIDIA)
    let hasGPU = false;
    let gpuName = null;
    try {
      const gpuInfo = execSync('nvidia-smi --query-gpu=name --format=csv,noheader', { 
        encoding: 'utf8', 
        timeout: 3000,
        stdio: ['ignore', 'pipe', 'ignore']
      });
      if (gpuInfo && gpuInfo.trim()) {
        hasGPU = true;
        gpuName = gpuInfo.trim().split('\n')[0];
      }
    } catch (e) {
      // No GPU or nvidia-smi not available
      hasGPU = false;
    }
    
    // Calculate recommended max concurrent jobs
    let recommendedJobs = 1;
    let recommendationReason = '';
    
    // Strategy based on CPU cores and RAM
    if (cpuCount >= 8 && totalMemoryGB >= 16) {
      recommendedJobs = 4;
      recommendationReason = 'High-performance system: 8+ CPU cores and 16+ GB RAM';
    } else if (cpuCount >= 4 && totalMemoryGB >= 8) {
      recommendedJobs = 2;
      recommendationReason = 'Good system: 4+ CPU cores and 8+ GB RAM';
    } else if (cpuCount >= 2 && totalMemoryGB >= 4) {
      recommendedJobs = 1;
      recommendationReason = 'Standard system: 2+ CPU cores and 4+ GB RAM';
    } else {
      recommendedJobs = 1;
      recommendationReason = 'Limited resources: Using conservative setting';
    }
    
    // Adjust based on available memory
    const availableMemoryGB = freeMemoryGB;
    const memoryPerJob = 2; // Assume 2GB per job
    const maxJobsByMemory = Math.floor(availableMemoryGB / memoryPerJob);
    
    if (maxJobsByMemory < recommendedJobs) {
      recommendedJobs = Math.max(1, maxJobsByMemory);
      recommendationReason += ` (limited by available memory: ${availableMemoryGB.toFixed(1)} GB)`;
    }
    
    // Calculate resource impact
    const cpuImpact = `${(recommendedJobs * 25).toFixed(0)}%`; // Rough estimate: 25% CPU per job
    const memoryImpact = `${(recommendedJobs * 2).toFixed(1)} GB`; // 2GB per job
    
    return {
      success: true,
      system: {
        cpuCount,
        cpuModel,
        totalMemoryGB: totalMemoryGB.toFixed(2),
        freeMemoryGB: freeMemoryGB.toFixed(2),
        hasGPU,
        gpuName
      },
      recommendations: {
        maxConcurrentJobs: recommendedJobs,
        gpuEnabled: hasGPU,
        reason: recommendationReason
      },
      impact: {
        cpu: cpuImpact,
        memory: memoryImpact
      }
    };
  } catch (error) {
    console.error('Error analyzing system:', error);
    return {
      success: false,
      error: error.message
    };
  }
});

// Ollama management IPC handlers
ipcMain.handle('get-ollama-info', async () => {
  try {
    const nodeClientDir = path.resolve(__dirname, 'node-client');
    const ollamaManagerPath = path.join(nodeClientDir, 'src', 'ollama_manager.py');
    
    // Try venv Python first
    let pythonPath = null;
    if (process.platform === 'win32') {
      const venvPython = path.join(nodeClientDir, 'venv', 'Scripts', 'python.exe');
      if (fs.existsSync(venvPython)) {
        pythonPath = venvPython;
      } else {
        pythonPath = 'python';
      }
    } else {
      const venvPython = path.join(nodeClientDir, 'venv', 'bin', 'python3');
      if (fs.existsSync(venvPython)) {
        pythonPath = venvPython;
      } else {
        pythonPath = 'python3';
      }
    }
    
    // Check if Python script exists
    if (!fs.existsSync(ollamaManagerPath)) {
      console.error('Ollama manager script not found:', ollamaManagerPath);
      return { installed: false, running: false, models: [], model_count: 0, error: 'Script not found' };
    }
    
    const { execSync } = require('child_process');
    const result = execSync(
      `"${pythonPath}" "${ollamaManagerPath}" info`,
      { cwd: nodeClientDir, encoding: 'utf-8', timeout: 10000, stdio: ['ignore', 'pipe', 'pipe'] }
    );
    
    // Parse JSON result
    const output = result.trim();
    if (!output) {
      console.error('Empty output from ollama_manager.py');
      return { installed: false, running: false, models: [], model_count: 0, error: 'Empty output' };
    }
    
    try {
      return JSON.parse(output);
    } catch (parseError) {
      console.error('Error parsing Ollama info JSON:', parseError);
      console.error('Raw output:', output);
      return { installed: false, running: false, models: [], model_count: 0, error: 'Parse error' };
    }
  } catch (error) {
    console.error('Error getting Ollama info:', error);
    console.error('Error details:', error.message, error.stack);
    return { installed: false, running: false, models: [], model_count: 0, error: error.message };
  }
});

ipcMain.handle('list-ollama-models', async () => {
  try {
    const nodeClientDir = path.resolve(__dirname, 'node-client');
    const ollamaManagerPath = path.join(nodeClientDir, 'src', 'ollama_manager.py');
    
    let pythonPath = null;
    if (process.platform === 'win32') {
      const venvPython = path.join(nodeClientDir, 'venv', 'Scripts', 'python.exe');
      pythonPath = fs.existsSync(venvPython) ? venvPython : 'python';
    } else {
      const venvPython = path.join(nodeClientDir, 'venv', 'bin', 'python3');
      pythonPath = fs.existsSync(venvPython) ? venvPython : 'python3';
    }
    
    const { execSync } = require('child_process');
    const result = execSync(
      `"${pythonPath}" "${ollamaManagerPath}" list`,
      { cwd: nodeClientDir, encoding: 'utf-8', timeout: 5000 }
    );
    
    return JSON.parse(result);
  } catch (error) {
    console.error('Error listing Ollama models:', error);
    return { models: [] };
  }
});

ipcMain.handle('pull-ollama-model', async (event, modelName) => {
  try {
    const nodeClientDir = path.resolve(__dirname, 'node-client');
    const ollamaManagerPath = path.join(nodeClientDir, 'src', 'ollama_manager.py');
    
    let pythonPath = null;
    if (process.platform === 'win32') {
      const venvPython = path.join(nodeClientDir, 'venv', 'Scripts', 'python.exe');
      pythonPath = fs.existsSync(venvPython) ? venvPython : 'python';
    } else {
      const venvPython = path.join(nodeClientDir, 'venv', 'bin', 'python3');
      pythonPath = fs.existsSync(venvPython) ? venvPython : 'python3';
    }
    
    const { execSync } = require('child_process');
    const result = execSync(
      `"${pythonPath}" "${ollamaManagerPath}" pull "${modelName}"`,
      { cwd: nodeClientDir, encoding: 'utf-8', timeout: 600000 } // 10 minutes timeout
    );
    
    return JSON.parse(result);
  } catch (error) {
    console.error('Error pulling Ollama model:', error);
    return { success: false, message: error.message };
  }
});

ipcMain.handle('delete-ollama-model', async (event, modelName) => {
  try {
    const nodeClientDir = path.resolve(__dirname, 'node-client');
    const ollamaManagerPath = path.join(nodeClientDir, 'src', 'ollama_manager.py');
    
    let pythonPath = null;
    if (process.platform === 'win32') {
      const venvPython = path.join(nodeClientDir, 'venv', 'Scripts', 'python.exe');
      pythonPath = fs.existsSync(venvPython) ? venvPython : 'python';
    } else {
      const venvPython = path.join(nodeClientDir, 'venv', 'bin', 'python3');
      pythonPath = fs.existsSync(venvPython) ? venvPython : 'python3';
    }
    
    const { execSync } = require('child_process');
    const result = execSync(
      `"${pythonPath}" "${ollamaManagerPath}" delete "${modelName}"`,
      { cwd: nodeClientDir, encoding: 'utf-8', timeout: 30000 }
    );
    
    return JSON.parse(result);
  } catch (error) {
    console.error('Error deleting Ollama model:', error);
    return { success: false, message: error.message };
  }
});

function stopNode() {
  if (nodeProcess) {
    nodeProcess.kill();
    nodeProcess = null;
  }
}

// ==================== Tools & Setup Management ====================

// Tool definitions with detection and installation info
const TOOLS = {
  python: {
    name: 'Python',
    description: 'Python 3.11+ required for node client',
    required: true,
    checkCommand: process.platform === 'win32' ? ['python', '--version'] : ['python3', '--version'],
    minVersion: '3.11',
    installUrl: 'https://www.python.org/downloads/',
    installInstructions: 'Download from python.org and ensure "Add to PATH" is checked'
  },
  nodejs: {
    name: 'Node.js',
    description: 'Node.js 18+ required for Electron app',
    required: true,
    checkCommand: ['node', '--version'],
    minVersion: '18',
    installUrl: 'https://nodejs.org/',
    installInstructions: 'Download LTS version from nodejs.org'
  },
  ollama: {
    name: 'Ollama',
    description: 'Optional: For running local AI models',
    required: false,
    checkCommand: ['ollama', '--version'],
    installUrl: process.platform === 'win32' 
      ? 'https://ollama.com/download/windows'
      : process.platform === 'darwin'
      ? 'https://ollama.com/download/mac'
      : 'https://ollama.com/download/linux',
    installInstructions: 'Download installer from ollama.com'
  },
  cuda: {
    name: 'CUDA (NVIDIA GPU)',
    description: 'Optional: For GPU acceleration',
    required: false,
    checkCommand: ['nvidia-smi'],
    installUrl: 'https://developer.nvidia.com/cuda-downloads',
    installInstructions: 'Download CUDA Toolkit from NVIDIA'
  },
  docker: {
    name: 'Docker',
    description: 'Optional: For containerized workloads',
    required: false,
    checkCommand: ['docker', '--version'],
    installUrl: process.platform === 'win32'
      ? 'https://www.docker.com/products/docker-desktop'
      : 'https://docs.docker.com/get-docker/',
    installInstructions: 'Download Docker Desktop'
  },
  git: {
    name: 'Git',
    description: 'Optional: For version control',
    required: false,
    checkCommand: ['git', '--version'],
    installUrl: 'https://git-scm.com/downloads',
    installInstructions: 'Download from git-scm.com'
  }
};

// Check if a tool is installed
async function checkToolInstalled(toolKey) {
  const tool = TOOLS[toolKey];
  if (!tool) return { installed: false, error: 'Unknown tool' };

  try {
    const { execSync } = require('child_process');
    const result = execSync(tool.checkCommand.join(' '), {
      encoding: 'utf-8',
      timeout: 5000,
      stdio: ['ignore', 'pipe', 'ignore']
    });
    
    let version = result.trim();
    let installed = true;
    
    // Check minimum version if specified
    if (tool.minVersion && version) {
      const versionMatch = version.match(/(\d+)\.(\d+)/);
      if (versionMatch) {
        const major = parseInt(versionMatch[1]);
        const minor = parseInt(versionMatch[2]);
        const [minMajor, minMinor] = tool.minVersion.split('.').map(Number);
        if (major < minMajor || (major === minMajor && minor < minMinor)) {
          installed = false;
          version = `${version} (requires ${tool.minVersion}+)`;
        }
      }
    }
    
    return { installed, version, path: tool.checkCommand[0] };
  } catch (error) {
    return { installed: false, error: error.message };
  }
}

// Check all tools
ipcMain.handle('check-all-tools', async () => {
  const results = {};
  
  for (const toolKey of Object.keys(TOOLS)) {
    results[toolKey] = await checkToolInstalled(toolKey);
    results[toolKey].tool = TOOLS[toolKey];
  }
  
  return results;
});

// Check Python virtual environment
ipcMain.handle('check-python-venv', async () => {
  const nodeClientDir = path.resolve(__dirname, 'node-client');
  const venvPath = process.platform === 'win32' 
    ? path.join(nodeClientDir, 'venv', 'Scripts', 'python.exe')
    : path.join(nodeClientDir, 'venv', 'bin', 'python3');
  
  const requirementsPath = path.join(nodeClientDir, 'requirements.txt');
  
  const venvExists = fs.existsSync(venvPath);
  const requirementsExists = fs.existsSync(requirementsPath);
  
  // Check if dependencies are installed
  let dependenciesInstalled = false;
  if (venvExists) {
    try {
      const { execSync } = require('child_process');
      execSync(`"${venvPath}" -c "import requests"`, {
        timeout: 5000,
        stdio: 'ignore'
      });
      dependenciesInstalled = true;
    } catch (e) {
      dependenciesInstalled = false;
    }
  }
  
  return {
    venvExists,
    requirementsExists,
    dependenciesInstalled,
    venvPath,
    requirementsPath,
    nodeClientDir
  };
});

// Install Python virtual environment and dependencies
ipcMain.handle('install-python-dependencies', async () => {
  try {
    const nodeClientDir = path.resolve(__dirname, 'node-client');
    const requirementsPath = path.join(nodeClientDir, 'requirements.txt');
    
    if (!fs.existsSync(requirementsPath)) {
      return { success: false, message: 'requirements.txt not found' };
    }
    
    // Find Python executable
    let pythonPath = null;
    if (process.platform === 'win32') {
      try {
        require('child_process').execSync('python --version', { stdio: 'ignore' });
        pythonPath = 'python';
      } catch {
        try {
          require('child_process').execSync('py --version', { stdio: 'ignore' });
          pythonPath = 'py';
        } catch {
          return { success: false, message: 'Python not found. Please install Python 3.11+' };
        }
      }
    } else {
      try {
        require('child_process').execSync('python3 --version', { stdio: 'ignore' });
        pythonPath = 'python3';
      } catch {
        return { success: false, message: 'Python not found. Please install Python 3.11+' };
      }
    }
    
    const { spawn } = require('child_process');
    
    // Create virtual environment
    const venvPath = process.platform === 'win32'
      ? path.join(nodeClientDir, 'venv')
      : path.join(nodeClientDir, 'venv');
    
    if (!fs.existsSync(venvPath)) {
      return new Promise((resolve) => {
        const venvProcess = spawn(pythonPath, ['-m', 'venv', 'venv'], {
          cwd: nodeClientDir,
          stdio: 'pipe'
        });
        
        let venvOutput = '';
        venvProcess.stdout.on('data', (data) => {
          venvOutput += data.toString();
        });
        venvProcess.stderr.on('data', (data) => {
          venvOutput += data.toString();
        });
        
        venvProcess.on('close', (code) => {
          if (code !== 0) {
            resolve({ success: false, message: `Failed to create venv: ${venvOutput}` });
            return;
          }
          
          // Install dependencies
          const pipPath = process.platform === 'win32'
            ? path.join(nodeClientDir, 'venv', 'Scripts', 'pip.exe')
            : path.join(nodeClientDir, 'venv', 'bin', 'pip');
          
          const pipProcess = spawn(pipPath, ['install', '-r', 'requirements.txt'], {
            cwd: nodeClientDir,
            stdio: 'pipe'
          });
          
          let pipOutput = '';
          pipProcess.stdout.on('data', (data) => {
            pipOutput += data.toString();
            mainWindow?.webContents.send('python-install-progress', data.toString());
          });
          pipProcess.stderr.on('data', (data) => {
            pipOutput += data.toString();
            mainWindow?.webContents.send('python-install-progress', data.toString());
          });
          
          pipProcess.on('close', (pipCode) => {
            if (pipCode !== 0) {
              resolve({ success: false, message: `Failed to install dependencies: ${pipOutput}` });
            } else {
              resolve({ success: true, message: 'Python dependencies installed successfully' });
            }
          });
        });
      });
    } else {
      // Venv exists, just install/upgrade dependencies
      const pipPath = process.platform === 'win32'
        ? path.join(nodeClientDir, 'venv', 'Scripts', 'pip.exe')
        : path.join(nodeClientDir, 'venv', 'bin', 'pip');
      
      return new Promise((resolve) => {
        const pipProcess = spawn(pipPath, ['install', '-r', 'requirements.txt'], {
          cwd: nodeClientDir,
          stdio: 'pipe'
        });
        
        let pipOutput = '';
        pipProcess.stdout.on('data', (data) => {
          pipOutput += data.toString();
          mainWindow?.webContents.send('python-install-progress', data.toString());
        });
        pipProcess.stderr.on('data', (data) => {
          pipOutput += data.toString();
          mainWindow?.webContents.send('python-install-progress', data.toString());
        });
        
        pipProcess.on('close', (code) => {
          if (code !== 0) {
            resolve({ success: false, message: `Failed to install dependencies: ${pipOutput}` });
          } else {
            resolve({ success: true, message: 'Python dependencies updated successfully' });
          }
        });
      });
    }
  } catch (error) {
    return { success: false, message: error.message };
  }
});

// Open tool download page
ipcMain.handle('open-tool-download', async (event, toolKey) => {
  const tool = TOOLS[toolKey];
  if (!tool || !tool.installUrl) {
    return { success: false, message: 'Download URL not available' };
  }
  
  try {
    // Validate URL before opening
    const parsedUrl = new URL(tool.installUrl);
    if (!['http:', 'https:'].includes(parsedUrl.protocol)) {
      return { success: false, message: 'Invalid URL protocol' };
    }
    await shell.openExternal(tool.installUrl);
    return { success: true };
  } catch (error) {
    return { success: false, message: error.message };
  }
});

// Try to install tool using package manager (if available)
ipcMain.handle('install-tool', async (event, toolKey) => {
  const tool = TOOLS[toolKey];
  if (!tool) {
    return { success: false, message: 'Unknown tool' };
  }
  
  // For most tools, we'll open the download page
  // Some tools can be installed via package managers on Linux/Mac
  if (process.platform === 'linux') {
    // Try to use package manager
    try {
      const { execSync } = require('child_process');
      
      // Check for apt (Debian/Ubuntu)
      try {
        execSync('which apt-get', { stdio: 'ignore' });
        
        if (toolKey === 'python') {
          execSync('sudo apt-get update && sudo apt-get install -y python3 python3-pip python3-venv', {
            stdio: 'pipe',
            timeout: 300000 // 5 minutes
          });
          return { success: true, message: 'Python installed via apt-get' };
        } else if (toolKey === 'nodejs') {
          execSync('curl -fsSL https://deb.nodesource.com/setup_18.x | sudo -E bash - && sudo apt-get install -y nodejs', {
            stdio: 'pipe',
            timeout: 300000
          });
          return { success: true, message: 'Node.js installed via apt-get' };
        } else if (toolKey === 'git') {
          execSync('sudo apt-get install -y git', {
            stdio: 'pipe',
            timeout: 60000
          });
          return { success: true, message: 'Git installed via apt-get' };
        }
      } catch (aptError) {
        // Fall through to download page
      }
    } catch (error) {
      // Fall through to download page
    }
  } else if (process.platform === 'darwin') {
    // macOS - try Homebrew
    try {
      const { execSync } = require('child_process');
      execSync('which brew', { stdio: 'ignore' });
      
      if (toolKey === 'python') {
        execSync('brew install python@3.11', {
          stdio: 'pipe',
          timeout: 300000
        });
        return { success: true, message: 'Python installed via Homebrew' };
      } else if (toolKey === 'nodejs') {
        execSync('brew install node', {
          stdio: 'pipe',
          timeout: 300000
        });
        return { success: true, message: 'Node.js installed via Homebrew' };
      } else if (toolKey === 'ollama') {
        execSync('brew install ollama', {
          stdio: 'pipe',
          timeout: 300000
        });
        return { success: true, message: 'Ollama installed via Homebrew' };
      }
    } catch (brewError) {
      // Fall through to download page
    }
  }
  
  // Fallback: Open download page
  try {
    // Validate URL before opening
    const parsedUrl = new URL(tool.installUrl);
    if (!['http:', 'https:'].includes(parsedUrl.protocol)) {
      return { success: false, message: 'Invalid URL protocol' };
    }
    await shell.openExternal(tool.installUrl);
    return { 
      success: true, 
      message: `Please download and install ${tool.name} from the opened page`,
      requiresManual: true
    };
  } catch (error) {
    return { success: false, message: error.message };
  }
});

