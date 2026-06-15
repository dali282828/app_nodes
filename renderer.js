// Get DOM elements
const statusDot = document.getElementById('status-dot');
const statusText = document.getElementById('status-text');
const nodeIdEl = document.getElementById('node-id');
const osInfoEl = document.getElementById('os-info');
const modelRunnerEl = document.getElementById('model-runner');
const jobsCompletedEl = document.getElementById('jobs-completed');
const jobsFailedEl = document.getElementById('jobs-failed');
const earningsEl = document.getElementById('earnings');
const logsContainer = document.getElementById('logs-container');
const configForm = document.getElementById('config-form');
const startBtn = document.getElementById('start-btn');
const stopBtn = document.getElementById('stop-btn');
const clearLogsBtn = document.getElementById('clear-logs');

// Ollama management elements
const refreshOllamaBtn = document.getElementById('refresh-ollama');
const ollamaStatusText = document.getElementById('ollama-status-text');
const ollamaVersion = document.getElementById('ollama-version');
const ollamaModelCount = document.getElementById('ollama-model-count');
const modelsList = document.getElementById('models-list');
const pullModelBtn = document.getElementById('pull-model-btn');
const newModelNameInput = document.getElementById('new-model-name');

// Initialize
let nodeStatus = {
  running: false,
  nodeId: null,
  connected: false,
  jobsCompleted: 0,
  jobsFailed: 0,
  earnings: 0
};

// Load app version
window.electronAPI.getAppVersion().then(version => {
  document.getElementById('app-version').textContent = `v${version}`;
});

// Detect OS
const os = navigator.platform.toLowerCase();
let osName = 'Unknown';
if (os.includes('win')) osName = 'Windows';
else if (os.includes('mac')) osName = 'macOS';
else if (os.includes('linux')) osName = 'Linux';

osInfoEl.textContent = osName;

// Wallet connection
let walletAddress = null;
let walletNetwork = null;

async function connectWallet() {
  try {
    // Check if TronLink is available (might work if opened in browser context)
    if (typeof window !== 'undefined' && window.tronWeb) {
      try {
        const tronWeb = window.tronWeb;

        // Request account access
        const accountsResponse = await tronWeb.request({
          method: 'tron_requestAccounts'
        });

        // Extract address
        let address = null;
        if (Array.isArray(accountsResponse)) {
          address = accountsResponse[0];
        } else if (accountsResponse && typeof accountsResponse === 'object') {
          if (tronWeb.defaultAddress && tronWeb.defaultAddress.base58) {
            address = tronWeb.defaultAddress.base58;
          } else if (tronWeb.address) {
            address = tronWeb.address;
          }
        }

        if (address) {
          walletAddress = address.trim();
          walletNetwork = 'tron';

          // Update input field
          const walletInput = document.getElementById('wallet-address-input');
          if (walletInput) {
            walletInput.value = walletAddress;
          }

          addLog(`Wallet connected via TronLink: ${walletAddress}`, 'info');
          return true;
        }
      } catch (tronError) {
        console.log('TronLink not available:', tronError);
      }
    }

    // Fallback: Use manual input
    const walletInput = document.getElementById('wallet-address-input');
    if (walletInput && walletInput.value.trim()) {
      const address = walletInput.value.trim();
      // Validate wallet address format
      if (address.startsWith('T') && address.length === 34) {
        // Tron address
        walletAddress = address;
        walletNetwork = 'tron';
        addLog(`Wallet address set: ${walletAddress}`, 'info');
        return true;
      } else if (address.startsWith('0x') && address.length === 42) {
        // Ethereum/Polygon address
        walletAddress = address;
        walletNetwork = 'polygon';
        addLog(`Wallet address set: ${walletAddress}`, 'info');
        return true;
      } else {
        alert('Invalid wallet address format.\n\nTron: Must start with T and be 34 characters\nEthereum/Polygon: Must start with 0x and be 42 characters');
        return false;
      }
    }

    alert('Please enter your wallet address manually in the input field.');
    return false;
  } catch (error) {
    console.error('Wallet connection error:', error);
    addLog(`Wallet connection failed: ${error.message}`, 'error');
    return false;
  }
}

// Validate wallet address on input
document.addEventListener('DOMContentLoaded', () => {
  const walletInput = document.getElementById('wallet-address-input');
  if (walletInput) {
    walletInput.addEventListener('input', (e) => {
      const address = e.target.value.trim();
      if (address && ((address.startsWith('T') && address.length === 34) || (address.startsWith('0x') && address.length === 42))) {
        walletAddress = address;
        walletNetwork = address.startsWith('T') ? 'tron' : 'polygon';
        e.target.style.borderColor = '#10b981'; // Green for valid
      } else if (address) {
        e.target.style.borderColor = '#ef4444'; // Red for invalid
      } else {
        e.target.style.borderColor = '#d1d5db'; // Default
        walletAddress = null;
      }
    });
  }

  // Initialize tools management
  initializeToolsManagement();
});

// Event listeners
configForm.addEventListener('submit', async (e) => {
  e.preventDefault();

  // Get wallet address from input or try to connect
  const walletInput = document.getElementById('wallet-address-input');
  if (walletInput && walletInput.value.trim()) {
    const address = walletInput.value.trim();
    // Validate wallet address format
    if (address.startsWith('T') && address.length === 34) {
      // Tron address
      walletAddress = address;
      walletNetwork = 'tron';
    } else if (address.startsWith('0x') && address.length === 42) {
      // Ethereum/Polygon address (0x format)
      walletAddress = address;
      // Default to polygon, but could be ethereum - user should specify
      walletNetwork = 'polygon';
    } else {
      alert('Invalid wallet address format.\n\nTron: Must start with T and be 34 characters\nEthereum/Polygon: Must start with 0x and be 42 characters');
      return;
    }
  } else {
    // Try to connect via TronLink if available
    const connected = await connectWallet();
    if (!connected || !walletAddress) {
      alert('Please enter your wallet address in the input field.\n\nSupported networks:\n- Tron (T...)\n- Polygon/Ethereum (0x...)');
      return;
    }
  }

  // Get user email if provided
  const userEmailInput = document.getElementById('user-email');
  const userEmail = userEmailInput ? userEmailInput.value.trim() : '';

  // Get RPC server configuration
  const enableRpcServer = document.getElementById('enable-rpc-server').checked;
  const rpcServerPort = enableRpcServer ? parseInt(document.getElementById('rpc-server-port').value) || 8545 : null;
  const rpcUpstreamUrl = enableRpcServer ? (document.getElementById('rpc-upstream-url').value.trim() || null) : null;

  // Get Storage contribution configuration
  const enableStorageContribution = document.getElementById('enable-storage-contribution')?.checked || false;
  const storageMaxGbVal = enableStorageContribution ? parseInt(document.getElementById('storage-max-gb')?.value) || 10 : null;
  const storagePathVal = enableStorageContribution ? (document.getElementById('storage-path')?.value.trim() || './storage') : null;
  const storagePortVal = enableStorageContribution ? parseInt(document.getElementById('storage-port')?.value) || 9100 : null;

  const config = {
    nodeName: document.getElementById('node-name').value,
    description: document.getElementById('description').value,
    coordinatorUrl: document.getElementById('coordinator-url').value,
    maxConcurrentJobs: parseInt(document.getElementById('max-jobs').value),
    gpuEnabled: document.getElementById('gpu-enabled').checked,
    walletAddress: walletAddress,
    walletNetwork: walletNetwork,
    userEmail: userEmail || null,
    enableRpcServer: enableRpcServer,
    rpcServerPort: rpcServerPort,
    rpcServerHost: '0.0.0.0',
    rpcUpstreamUrl: rpcUpstreamUrl,
    enableStorageContribution: enableStorageContribution,
    storageMaxGb: storageMaxGbVal,
    storagePath: storagePathVal,
    storagePort: storagePortVal
  };

  addLog('Starting node...', 'info');
  addLog(`Coordinator: ${config.coordinatorUrl}`, 'info');
  addLog(`Wallet: ${walletAddress}`, 'info');
  if (config.enableRpcServer) {
    addLog(`RPC Server: Enabled on port ${config.rpcServerPort}`, 'info');
  }
  if (config.enableStorageContribution) {
    addLog(`Storage Contribution: Enabled (${config.storageMaxGb}GB at ${config.storagePath}, port ${config.storagePort})`, 'info');
  }

  const result = await window.electronAPI.startNode(config);

  if (result.success) {
    addLog('Node process started successfully', 'info');
    addLog('Waiting for registration...', 'info');
    startBtn.disabled = true;
    stopBtn.disabled = false;
  } else {
    addLog(`Error: ${result.message}`, 'error');
    alert(`Failed to start node: ${result.message}`);
  }
});

stopBtn.addEventListener('click', async () => {
  const result = await window.electronAPI.stopNode();

  if (result.success) {
    addLog('Node stopped', 'info');
    startBtn.disabled = false;
    stopBtn.disabled = true;
    updateStatus();
  } else {
    addLog(`Error: ${result.message}`, 'error');
  }
});

clearLogsBtn.addEventListener('click', () => {
  logsContainer.innerHTML = '';
});

// Listen for status updates
window.electronAPI.onNodeStatusUpdate((status) => {
  nodeStatus = status;
  updateStatus();
});

// Listen for logs
window.electronAPI.onNodeLog((log) => {
  addLog(log);
});

// Listen for resource stats updates
window.electronAPI.onResourceStatsUpdate((stats) => {
  updateResourceStats(stats);
});

// Update status display
function updateStatus() {
  // Update status indicator
  if (nodeStatus.running && nodeStatus.connected) {
    statusDot.className = 'status-dot running';
    statusText.textContent = 'Running';
  } else if (nodeStatus.running && !nodeStatus.connected) {
    statusDot.className = 'status-dot connecting';
    statusText.textContent = 'Connecting...';
  } else if (nodeStatus.connected) {
    statusDot.className = 'status-dot connected';
    statusText.textContent = 'Connected';
  } else {
    statusDot.className = 'status-dot';
    statusText.textContent = 'Disconnected';
  }

  // Update node info
  nodeIdEl.textContent = nodeStatus.nodeId || '-';
  jobsCompletedEl.textContent = nodeStatus.jobsCompleted || 0;
  jobsFailedEl.textContent = nodeStatus.jobsFailed || 0;
  earningsEl.textContent = `${nodeStatus.earnings || 0} USDT`;

  // Update earnings from status if available
  if (nodeStatus.totalEarnings !== undefined) {
    earningsEl.textContent = `${parseFloat(nodeStatus.totalEarnings || 0).toFixed(2)} USDT`;
  }

  // Update RPC Server status
  updateRpcServerStatus();

  // Update buttons
  startBtn.disabled = nodeStatus.running;
  stopBtn.disabled = !nodeStatus.running;
}

// Update RPC Server status display
function updateRpcServerStatus() {
  const rpcStatusEl = document.getElementById('rpc-status');
  const rpcDetailsEl = document.getElementById('rpc-details');

  if (!rpcStatusEl || !rpcDetailsEl) return;

  if (nodeStatus.rpcServerRunning && nodeStatus.rpcServerHost && nodeStatus.rpcServerPort) {
    rpcStatusEl.textContent = 'Running';
    rpcStatusEl.className = 'resource-value status-badge status-running';
    rpcDetailsEl.textContent = `Port ${nodeStatus.rpcServerPort} | ${nodeStatus.rpcServerHost}`;
  } else {
    rpcStatusEl.textContent = 'Stopped';
    rpcStatusEl.className = 'resource-value status-badge status-error';
    rpcDetailsEl.textContent = 'RPC server not enabled or not started';
  }
}

// Add log entry
function addLog(message, type = 'info') {
  const logEntry = document.createElement('div');
  logEntry.className = `log-entry ${type}`;
  logEntry.textContent = `[${new Date().toLocaleTimeString()}] ${message}`;
  logsContainer.appendChild(logEntry);
  logsContainer.scrollTop = logsContainer.scrollHeight;
}

// Initial status check
window.electronAPI.getNodeStatus().then(status => {
  nodeStatus = status;
  updateStatus();
});

// External links
document.getElementById('docs-link').addEventListener('click', (e) => {
  e.preventDefault();
  window.electronAPI.openExternal('https://docs.aiforge.network');
});

document.getElementById('support-link').addEventListener('click', (e) => {
  e.preventDefault();
  window.electronAPI.openExternal('https://support.aiforge.network');
});

// Ollama Management Functions
async function loadOllamaInfo() {
  try {
    ollamaStatusText.textContent = 'Checking...';
    const info = await window.electronAPI.getOllamaInfo();

    if (info.installed) {
      if (info.running) {
        ollamaStatusText.textContent = 'Running';
        ollamaStatusText.className = 'status-value status-running';
      } else {
        ollamaStatusText.textContent = 'Installed (Not Running)';
        ollamaStatusText.className = 'status-value status-warning';
      }
      ollamaVersion.textContent = info.version || 'Unknown';
      ollamaModelCount.textContent = info.model_count || 0;

      // Load models
      await loadModels();
    } else {
      ollamaStatusText.textContent = 'Not Installed';
      ollamaStatusText.className = 'status-value status-error';
      ollamaVersion.textContent = '-';
      ollamaModelCount.textContent = '0';
      modelsList.innerHTML = '<div class="empty-state">Ollama is not installed. Please install Ollama from <a href="https://ollama.ai" target="_blank">ollama.ai</a></div>';
    }
  } catch (error) {
    console.error('Error loading Ollama info:', error);
    ollamaStatusText.textContent = 'Error';
    ollamaStatusText.className = 'status-value status-error';
  }
}

async function loadModels() {
  try {
    const result = await window.electronAPI.listOllamaModels();
    const models = result.models || [];

    if (models.length === 0) {
      modelsList.innerHTML = '<div class="empty-state">No models found. Pull a model to get started.</div>';
      return;
    }

    modelsList.innerHTML = models.map(model => {
      const sizeGB = model.size ? (model.size / 1024 / 1024 / 1024).toFixed(2) : '?';
      return `
        <div class="model-item">
          <div class="model-info">
            <div class="model-name">${model.name}</div>
            <div class="model-size">${sizeGB} GB</div>
          </div>
          <button class="btn btn-small btn-danger delete-model-btn" data-model="${model.name}">Delete</button>
        </div>
      `;
    }).join('');

    // Add delete button listeners
    document.querySelectorAll('.delete-model-btn').forEach(btn => {
      btn.addEventListener('click', async (e) => {
        const modelName = e.target.getAttribute('data-model');
        if (confirm(`Are you sure you want to delete "${modelName}"?`)) {
          await deleteModel(modelName);
        }
      });
    });
  } catch (error) {
    console.error('Error loading models:', error);
    modelsList.innerHTML = '<div class="empty-state error">Error loading models</div>';
  }
}

async function pullModel(modelName) {
  if (!modelName || !modelName.trim()) {
    alert('Please enter a model name');
    return;
  }

  pullModelBtn.disabled = true;
  pullModelBtn.textContent = 'Pulling...';

  try {
    const result = await window.electronAPI.pullOllamaModel(modelName.trim());
    if (result.success) {
      alert(`Model "${modelName}" pulled successfully!`);
      newModelNameInput.value = '';
      await loadOllamaInfo();
    } else {
      alert(`Failed to pull model: ${result.message}`);
    }
  } catch (error) {
    console.error('Error pulling model:', error);
    alert(`Error pulling model: ${error.message}`);
  } finally {
    pullModelBtn.disabled = false;
    pullModelBtn.textContent = 'Pull Model';
  }
}

async function deleteModel(modelName) {
  try {
    const result = await window.electronAPI.deleteOllamaModel(modelName);
    if (result.success) {
      alert(`Model "${modelName}" deleted successfully!`);
      await loadOllamaInfo();
    } else {
      alert(`Failed to delete model: ${result.message}`);
    }
  } catch (error) {
    console.error('Error deleting model:', error);
    alert(`Error deleting model: ${error.message}`);
  }
}

// Ollama event listeners
refreshOllamaBtn.addEventListener('click', () => {
  loadOllamaInfo();
});

pullModelBtn.addEventListener('click', () => {
  pullModel(newModelNameInput.value);
});

newModelNameInput.addEventListener('keypress', (e) => {
  if (e.key === 'Enter') {
    pullModel(newModelNameInput.value);
  }
});

// Wallet connect button - tries TronLink, falls back to manual input
document.getElementById('connect-wallet-btn')?.addEventListener('click', async () => {
  const connected = await connectWallet();
  if (!connected) {
    // Focus on input field for manual entry
    const walletInput = document.getElementById('wallet-address-input');
    if (walletInput) {
      walletInput.focus();
      walletInput.select();
    }
  }
});

// Load Ollama info on startup
loadOllamaInfo();

// RPC Server configuration toggle
const enableRpcServerCheckbox = document.getElementById('enable-rpc-server');
const rpcConfigDiv = document.getElementById('rpc-config');

if (enableRpcServerCheckbox && rpcConfigDiv) {
  // Show RPC config if checkbox is checked by default
  if (enableRpcServerCheckbox.checked) {
    rpcConfigDiv.style.display = 'block';
  }

  enableRpcServerCheckbox.addEventListener('change', (e) => {
    rpcConfigDiv.style.display = e.target.checked ? 'block' : 'none';
  });
}

// Storage Contribution configuration toggle
const enableStorageCheckbox = document.getElementById('enable-storage-contribution');
const storageConfigDiv = document.getElementById('storage-config');
const storageMaxSlider = document.getElementById('storage-max-slider');
const storageMaxGb = document.getElementById('storage-max-gb');

if (enableStorageCheckbox && storageConfigDiv) {
  enableStorageCheckbox.addEventListener('change', (e) => {
    storageConfigDiv.style.display = e.target.checked ? 'block' : 'none';
  });
}

// Sync storage slider and number input
if (storageMaxSlider && storageMaxGb) {
  storageMaxSlider.addEventListener('input', (e) => {
    storageMaxGb.value = e.target.value;
  });
  storageMaxGb.addEventListener('input', (e) => {
    const val = Math.max(1, Math.min(1000, parseInt(e.target.value) || 10));
    storageMaxSlider.value = Math.min(val, 100);
    storageMaxGb.value = val;
  });
}

// Model Testing Interface
const testModelSelect = document.getElementById('test-model-select');
const chatMessages = document.getElementById('chat-messages');
const chatInput = document.getElementById('chat-input');
const sendMessageBtn = document.getElementById('send-message');
const clearChatBtn = document.getElementById('clear-chat');
const chatStatus = document.getElementById('chat-status');
const toggleParamsBtn = document.getElementById('toggle-params');
const paramsContent = document.getElementById('params-content');

// Parameter controls
const paramTemperature = document.getElementById('param-temperature');
const paramTemperatureValue = document.getElementById('param-temperature-value');
const paramMaxTokens = document.getElementById('param-max-tokens');
const paramTopP = document.getElementById('param-top-p');
const paramTopPValue = document.getElementById('param-top-p-value');
const paramTopK = document.getElementById('param-top-k');

// Sync parameter sliders and inputs
if (paramTemperature && paramTemperatureValue) {
  paramTemperature.addEventListener('input', (e) => {
    paramTemperatureValue.value = e.target.value;
  });
  paramTemperatureValue.addEventListener('input', (e) => {
    const value = Math.max(0, Math.min(2, parseFloat(e.target.value) || 0.7));
    paramTemperature.value = value;
    paramTemperatureValue.value = value;
  });
}

if (paramTopP && paramTopPValue) {
  paramTopP.addEventListener('input', (e) => {
    paramTopPValue.value = e.target.value;
  });
  paramTopPValue.addEventListener('input', (e) => {
    const value = Math.max(0, Math.min(1, parseFloat(e.target.value) || 0.9));
    paramTopP.value = value;
    paramTopPValue.value = value;
  });
}

// Toggle parameters panel
if (toggleParamsBtn) {
  toggleParamsBtn.addEventListener('click', () => {
    const isVisible = paramsContent.style.display !== 'none';
    paramsContent.style.display = isVisible ? 'none' : 'block';
    toggleParamsBtn.textContent = isVisible ? 'Show' : 'Hide';
  });
}

// Load models into test selector
async function loadModelsForTesting() {
  try {
    const result = await window.electronAPI.listOllamaModels();
    const models = result.models || [];

    // Clear existing options (except first)
    testModelSelect.innerHTML = '<option value="">Select a model...</option>';

    // Add models
    models.forEach(model => {
      const option = document.createElement('option');
      option.value = model.name;
      option.textContent = model.name;
      testModelSelect.appendChild(option);
    });

    // Enable/disable send button based on model selection
    testModelSelect.addEventListener('change', () => {
      sendMessageBtn.disabled = !testModelSelect.value || !chatInput.value.trim();
    });
  } catch (error) {
    console.error('Error loading models for testing:', error);
  }
}

// Chat input handling
if (chatInput) {
  chatInput.addEventListener('input', () => {
    sendMessageBtn.disabled = !testModelSelect.value || !chatInput.value.trim();
  });

  chatInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      if (!sendMessageBtn.disabled) {
        sendMessage();
      }
    }
  });
}

// Send message
async function sendMessage() {
  const model = testModelSelect.value;
  const message = chatInput.value.trim();

  if (!model || !message) return;

  // Disable input
  chatInput.disabled = true;
  sendMessageBtn.disabled = true;

  // Add user message to chat
  addChatMessage('user', message);

  // Clear input
  chatInput.value = '';

  // Show thinking message
  const thinkingId = addChatMessage('assistant', 'Thinking...', true);

  // Update status
  chatStatus.textContent = 'Sending request...';
  chatStatus.className = '';

  try {
    // Get parameters
    const temperature = parseFloat(paramTemperatureValue.value) || 0.7;
    const maxTokens = parseInt(paramMaxTokens.value) || 512;
    const topP = parseFloat(paramTopPValue.value) || 0.9;
    const topK = parseInt(paramTopK.value) || 40;

    // Call Ollama API
    const response = await fetch('http://localhost:11434/api/generate', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        model: model,
        prompt: message,
        stream: false,
        options: {
          temperature: temperature,
          num_predict: maxTokens,
          top_p: topP,
          top_k: topK,
        }
      })
    });

    if (!response.ok) {
      throw new Error(`HTTP error! status: ${response.status}`);
    }

    const data = await response.json();

    // Remove thinking message
    const thinkingEl = document.getElementById(thinkingId);
    if (thinkingEl) {
      thinkingEl.remove();
    }

    // Add assistant response
    const responseText = data.response || 'No response generated';
    addChatMessage('assistant', responseText);

    chatStatus.textContent = 'Response received';
    chatStatus.className = 'success';

  } catch (error) {
    console.error('Error sending message:', error);

    // Remove thinking message
    const thinkingEl = document.getElementById(thinkingId);
    if (thinkingEl) {
      thinkingEl.remove();
    }

    // Show error
    addChatMessage('assistant', `Error: ${error.message}`, false, true);
    chatStatus.textContent = `Error: ${error.message}`;
    chatStatus.className = 'error';
  } finally {
    // Re-enable input
    chatInput.disabled = false;
    sendMessageBtn.disabled = !testModelSelect.value;
    chatInput.focus();
  }
}

// Add chat message
function addChatMessage(role, text, isThinking = false, isError = false) {
  const messageId = 'msg-' + Date.now() + '-' + Math.random().toString(36).substr(2, 9);
  const messageEl = document.createElement('div');
  messageEl.id = messageId;
  messageEl.className = `chat-message ${role}`;

  const avatar = document.createElement('div');
  avatar.className = 'chat-avatar';
  avatar.textContent = role === 'user' ? '👤' : '🤖';

  const bubble = document.createElement('div');
  bubble.className = `chat-bubble ${isThinking ? 'thinking' : ''} ${isError ? 'error' : ''}`;
  bubble.textContent = text;

  messageEl.appendChild(avatar);
  messageEl.appendChild(bubble);

  // Remove welcome message if exists
  const welcome = chatMessages.querySelector('.chat-welcome');
  if (welcome) {
    welcome.remove();
  }

  chatMessages.appendChild(messageEl);
  chatMessages.scrollTop = chatMessages.scrollHeight;

  return messageId;
}

// Clear chat
if (clearChatBtn) {
  clearChatBtn.addEventListener('click', () => {
    chatMessages.innerHTML = `
      <div class="chat-welcome">
        <p>👋 Select a model above to start testing</p>
        <p class="chat-hint">You can chat with your models directly here to test their responses</p>
      </div>
    `;
    chatStatus.textContent = '';
    chatStatus.className = '';
  });
}

// Send button
if (sendMessageBtn) {
  sendMessageBtn.addEventListener('click', sendMessage);
}

// Load models for testing when Ollama models are loaded
async function refreshModelsForTesting() {
  await loadModelsForTesting();
}

// Call when models are loaded
const originalLoadModels = loadModels;
loadModels = async function () {
  await originalLoadModels();
  await loadModelsForTesting();
};

// Initial load
setTimeout(() => {
  loadModelsForTesting();
}, 1000);

// Max Concurrent Jobs UI enhancements
const maxJobsInput = document.getElementById('max-jobs');
const maxJobsSlider = document.getElementById('max-jobs-slider');
const autoConfigureBtn = document.getElementById('auto-configure-btn');
const jobsRecommendation = document.getElementById('jobs-recommendation');
const jobsImpact = document.getElementById('jobs-impact');
const cpuImpact = document.getElementById('cpu-impact');
const memoryImpact = document.getElementById('memory-impact');
const gpuStatusBadge = document.getElementById('gpu-status-badge');

// Sync slider and input
if (maxJobsSlider && maxJobsInput) {
  maxJobsSlider.addEventListener('input', (e) => {
    maxJobsInput.value = e.target.value;
    updateJobsRecommendation(parseInt(e.target.value));
  });

  maxJobsInput.addEventListener('input', (e) => {
    const value = Math.max(1, Math.min(10, parseInt(e.target.value) || 1));
    maxJobsSlider.value = value;
    maxJobsInput.value = value;
    updateJobsRecommendation(value);
  });
}

// Auto-configure button
if (autoConfigureBtn) {
  autoConfigureBtn.addEventListener('click', async () => {
    autoConfigureBtn.disabled = true;
    autoConfigureBtn.innerHTML = '<span>⏳</span> Analyzing...';

    try {
      const result = await window.electronAPI.analyzeSystem();

      if (result.success) {
        // Apply recommendations
        maxJobsInput.value = result.recommendations.maxConcurrentJobs;
        maxJobsSlider.value = result.recommendations.maxConcurrentJobs;
        document.getElementById('gpu-enabled').checked = result.recommendations.gpuEnabled;

        // Show recommendation
        showRecommendation(result.recommendations.maxConcurrentJobs, result.recommendations.reason, result.impact);

        // Show GPU status if available
        const gpuInfo = document.getElementById('gpu-info');
        if (result.system.hasGPU) {
          gpuStatusBadge.style.display = 'inline-block';
          gpuStatusBadge.textContent = `✓ GPU Detected`;
          gpuStatusBadge.className = 'gpu-status status-available';
          gpuInfo.style.display = 'block';
          gpuInfo.textContent = `GPU: ${result.system.gpuName} - Ready for acceleration`;
        } else {
          gpuStatusBadge.style.display = 'none';
          gpuInfo.style.display = 'block';
          gpuInfo.textContent = 'No GPU detected. GPU acceleration will not be available.';
          gpuInfo.style.color = 'var(--text-secondary)';
        }

        // Show system info
        addLog(`Auto-configured: ${result.recommendations.maxConcurrentJobs} concurrent jobs (${result.recommendations.reason})`, 'success');
      } else {
        alert(`Auto-configure failed: ${result.error}`);
        addLog(`Auto-configure error: ${result.error}`, 'error');
      }
    } catch (error) {
      console.error('Auto-configure error:', error);
      alert(`Error analyzing system: ${error.message}`);
      addLog(`Auto-configure error: ${error.message}`, 'error');
    } finally {
      autoConfigureBtn.disabled = false;
      autoConfigureBtn.innerHTML = '<span>🤖</span> Auto-Configure';
    }
  });
}

// Update jobs recommendation display
function updateJobsRecommendation(value) {
  if (!value || value < 1) return;

  // Calculate impact
  const cpuEstimate = value * 25; // Rough estimate: 25% CPU per job
  const memoryEstimate = value * 2; // 2GB per job

  cpuImpact.textContent = `${cpuEstimate}%`;
  memoryImpact.textContent = `${memoryEstimate.toFixed(1)} GB`;
  jobsImpact.style.display = 'flex';

  // Show recommendation based on value
  let recommendation = '';
  if (value === 1) {
    recommendation = 'Conservative setting - safe for all systems';
  } else if (value <= 2) {
    recommendation = 'Good balance - suitable for most systems';
  } else if (value <= 4) {
    recommendation = 'High performance - requires 4+ CPU cores and 8+ GB RAM';
  } else {
    recommendation = 'Maximum performance - requires powerful hardware (8+ cores, 16+ GB RAM)';
  }

  jobsRecommendation.querySelector('.recommendation-text').textContent = recommendation;
  jobsRecommendation.style.display = 'flex';
}

// Show recommendation from auto-configure
function showRecommendation(jobs, reason, impact) {
  jobsRecommendation.querySelector('.recommendation-text').textContent =
    `Recommended: ${jobs} concurrent jobs - ${reason}`;
  jobsRecommendation.style.display = 'flex';
  jobsRecommendation.className = 'recommendation recommendation-auto';

  cpuImpact.textContent = impact.cpu;
  memoryImpact.textContent = impact.memory;
  jobsImpact.style.display = 'flex';

  updateJobsRecommendation(jobs);
}

// Update resource stats display
function updateResourceStats(stats) {
  // CPU
  const cpuUsage = stats.cpu?.usage_percent || 0;
  const cpuCores = stats.cpu?.cores || 0;
  const cpuLogical = stats.cpu?.logical_cores || 0;
  document.getElementById('cpu-usage').textContent = `${cpuUsage.toFixed(1)}%`;
  document.getElementById('cpu-progress').style.width = `${cpuUsage}%`;
  document.getElementById('cpu-progress').style.backgroundColor = cpuUsage > 80 ? '#ef4444' : cpuUsage > 60 ? '#f59e0b' : '#10b981';
  document.getElementById('cpu-details').textContent = `${cpuCores} physical cores, ${cpuLogical} logical cores`;

  // Memory
  const memUsage = stats.memory?.usage_percent || 0;
  const memUsed = stats.memory?.used_gb || 0;
  const memTotal = stats.memory?.total_gb || 0;
  document.getElementById('memory-usage').textContent = `${memUsage.toFixed(1)}%`;
  document.getElementById('memory-progress').style.width = `${memUsage}%`;
  document.getElementById('memory-progress').style.backgroundColor = memUsage > 80 ? '#ef4444' : memUsage > 60 ? '#f59e0b' : '#10b981';
  document.getElementById('memory-details').textContent = `${memUsed.toFixed(2)} GB / ${memTotal.toFixed(2)} GB`;

  // Disk
  const diskUsage = stats.disk?.usage_percent || 0;
  const diskUsed = stats.disk?.used_gb || 0;
  const diskTotal = stats.disk?.total_gb || 0;
  document.getElementById('disk-usage').textContent = `${diskUsage.toFixed(1)}%`;
  document.getElementById('disk-progress').style.width = `${diskUsage}%`;
  document.getElementById('disk-progress').style.backgroundColor = diskUsage > 80 ? '#ef4444' : diskUsage > 60 ? '#f59e0b' : '#10b981';
  document.getElementById('disk-details').textContent = `${diskUsed.toFixed(2)} GB / ${diskTotal.toFixed(2)} GB`;

  // GPU
  if (stats.gpu && stats.gpu.gpus && stats.gpu.gpus.length > 0) {
    document.getElementById('gpu-section').style.display = 'block';
    const gpu = stats.gpu.gpus[0];
    const gpuMemUsed = gpu.memory_used_mb || 0;
    const gpuMemTotal = gpu.memory_total_mb || 0;
    const gpuMemPercent = gpuMemTotal > 0 ? (gpuMemUsed / gpuMemTotal) * 100 : 0;
    document.getElementById('gpu-usage').textContent = `${gpuMemPercent.toFixed(1)}%`;
    document.getElementById('gpu-progress').style.width = `${gpuMemPercent}%`;
    document.getElementById('gpu-progress').style.backgroundColor = gpuMemPercent > 80 ? '#ef4444' : gpuMemPercent > 60 ? '#f59e0b' : '#10b981';
    document.getElementById('gpu-details').innerHTML = `
      <div><strong>${gpu.name}</strong></div>
      <div>${(gpuMemUsed / 1024).toFixed(2)} GB / ${(gpuMemTotal / 1024).toFixed(2)} GB</div>
      ${stats.gpu.count > 1 ? `<div>+ ${stats.gpu.count - 1} more GPU(s)</div>` : ''}
    `;
  } else {
    document.getElementById('gpu-section').style.display = 'none';
  }

  // Platform Service
  const platform = stats.platform_service || {};
  const platformStatus = platform.status || 'unknown';
  const platformStatusEl = document.getElementById('platform-status');
  platformStatusEl.textContent = platformStatus === 'running' ? 'Running' : 'Stopped';
  platformStatusEl.className = `resource-value status-badge ${platformStatus === 'running' ? 'status-running' : 'status-error'}`;

  if (platform.resources) {
    const cpuCores = platform.resources.cpu_cores || 0;
    const memMB = platform.resources.memory_mb || 0;
    document.getElementById('platform-details').textContent =
      `Port ${platform.port || 8001} | ${cpuCores.toFixed(2)} CPU cores | ${(memMB / 1024).toFixed(2)} GB RAM (5% reserved)`;
  }

  // Storage Contribution
  const storage = stats.storage_contribution || {};
  const storageStatusEl = document.getElementById('storage-status');
  if (storageStatusEl) {
    const isEnabled = stats.storage_enabled || false;
    storageStatusEl.textContent = isEnabled ? 'Active' : 'Not Participating';
    storageStatusEl.className = `resource-value status-badge ${isEnabled ? 'status-running' : 'status-secondary'}`;

    const storageDetailsEl = document.getElementById('storage-details');
    if (storageDetailsEl && isEnabled) {
      const used = stats.storage_used_gb || 0;
      const total = stats.storage_max_gb || 0;
      const port = stats.storage_port || 9100;
      storageDetailsEl.textContent = `Serving on port ${port} | Used: ${used.toFixed(2)} GB / ${total} GB`;
    } else if (storageDetailsEl) {
      storageDetailsEl.textContent = 'Storage sharing is disabled';
    }
  }

  // Available Models
  document.getElementById('models-count').textContent = stats.available_models || 0;
}

// ==================== Tools & Setup Management ====================

// Tools management elements
const toolsGrid = document.getElementById('tools-grid');
const refreshToolsBtn = document.getElementById('refresh-tools');
const installAllBtn = document.getElementById('install-all-btn');
const checkSetupBtn = document.getElementById('check-setup-btn');
const setupStatus = document.getElementById('setup-status');
const setupStatusMessage = document.getElementById('setup-status-message');

let toolsStatus = {};

// Initialize tools management
function initializeToolsManagement() {
  if (!toolsGrid || !refreshToolsBtn) {
    // Tools panel not available, skip initialization
    return;
  }

  // Check tools on load
  checkAllTools();

  // Refresh tools button
  refreshToolsBtn.addEventListener('click', () => {
    checkAllTools();
  });

  // Install all missing tools button
  if (installAllBtn) {
    installAllBtn.addEventListener('click', async () => {
      await installAllMissingTools();
    });
  }

  // Check setup button
  if (checkSetupBtn) {
    checkSetupBtn.addEventListener('click', async () => {
      await verifySetup();
    });
  }
}

// Check all tools
async function checkAllTools() {
  if (!toolsGrid) return;

  try {
    toolsGrid.innerHTML = '<div class="tools-loading">Checking tools...</div>';

    const results = await window.electronAPI.checkAllTools();
    toolsStatus = results;

    // Also check Python venv
    const venvStatus = await window.electronAPI.checkPythonVenv();

    toolsGrid.innerHTML = '';

    // Render each tool
    for (const [toolKey, result] of Object.entries(results)) {
      const toolCard = createToolCard(toolKey, result);
      toolsGrid.appendChild(toolCard);
    }

    // Add Python venv card
    const venvCard = createPythonVenvCard(venvStatus);
    toolsGrid.appendChild(venvCard);

    // Update install all button
    updateInstallAllButton();

  } catch (error) {
    console.error('Error checking tools:', error);
    toolsGrid.innerHTML = `<div class="tools-error">Error checking tools: ${error.message}</div>`;
  }
}

// Create tool card
function createToolCard(toolKey, result) {
  const tool = result.tool;
  const installed = result.installed;
  const version = result.version || '';
  const error = result.error;

  const card = document.createElement('div');
  card.className = `tool-card ${installed ? 'tool-installed' : 'tool-missing'} ${tool.required ? 'tool-required' : ''}`;

  const statusIcon = installed ? '✅' : (tool.required ? '❌' : '⚠️');
  const statusText = installed ? 'Installed' : (tool.required ? 'Required' : 'Optional');

  card.innerHTML = `
    <div class="tool-header">
      <div class="tool-info">
        <h3>${tool.name}</h3>
        <span class="tool-status ${installed ? 'status-installed' : 'status-missing'}">
          ${statusIcon} ${statusText}
        </span>
      </div>
      ${!installed ? `<button class="btn btn-small btn-primary install-tool-btn" data-tool="${toolKey}">Install</button>` : ''}
    </div>
    <p class="tool-description">${tool.description}</p>
    ${installed && version ? `<div class="tool-version">Version: ${version}</div>` : ''}
    ${error && !installed ? `<div class="tool-error">${error}</div>` : ''}
    ${!installed ? `<div class="tool-instructions">${tool.installInstructions}</div>` : ''}
  `;

  // Add install button handler
  if (!installed) {
    const installBtn = card.querySelector('.install-tool-btn');
    installBtn.addEventListener('click', () => installTool(toolKey));
  }

  return card;
}

// Create Python venv card
function createPythonVenvCard(venvStatus) {
  const card = document.createElement('div');
  card.className = `tool-card ${venvStatus.dependenciesInstalled ? 'tool-installed' : 'tool-missing'} tool-required`;

  const venvInstalled = venvStatus.venvExists;
  const depsInstalled = venvStatus.dependenciesInstalled;

  card.innerHTML = `
    <div class="tool-header">
      <div class="tool-info">
        <h3>Python Virtual Environment</h3>
        <span class="tool-status ${depsInstalled ? 'status-installed' : 'status-missing'}">
          ${depsInstalled ? '✅ Installed' : '❌ Required'}
        </span>
      </div>
      ${!depsInstalled ? `<button class="btn btn-small btn-primary install-venv-btn">Setup</button>` : ''}
    </div>
    <p class="tool-description">Python virtual environment and dependencies for node client</p>
    <div class="tool-details">
      <div>Virtual Environment: ${venvInstalled ? '✅ Created' : '❌ Missing'}</div>
      <div>Dependencies: ${depsInstalled ? '✅ Installed' : '❌ Missing'}</div>
    </div>
    ${!depsInstalled ? `<div class="tool-instructions">Click "Setup" to create venv and install dependencies</div>` : ''}
  `;

  if (!depsInstalled) {
    const setupBtn = card.querySelector('.install-venv-btn');
    setupBtn.addEventListener('click', () => setupPythonVenv());
  }

  return card;
}

// Install tool
async function installTool(toolKey) {
  try {
    const result = await window.electronAPI.installTool(toolKey);

    if (result.success) {
      if (result.requiresManual) {
        addLog(`Opening download page for ${toolKey}. Please install manually.`, 'info');
        alert(`Please download and install ${toolKey} from the opened page. After installation, click "Refresh Status" to verify.`);
      } else {
        addLog(`${toolKey} installed successfully`, 'success');
        alert(`${toolKey} installed successfully!`);
      }

      // Refresh tools after a delay
      setTimeout(() => {
        checkAllTools();
      }, 2000);
    } else {
      addLog(`Failed to install ${toolKey}: ${result.message}`, 'error');
      alert(`Failed to install ${toolKey}: ${result.message}`);
    }
  } catch (error) {
    console.error(`Error installing ${toolKey}:`, error);
    addLog(`Error installing ${toolKey}: ${error.message}`, 'error');
    alert(`Error installing ${toolKey}: ${error.message}`);
  }
}

// Setup Python venv
async function setupPythonVenv() {
  const setupBtn = document.querySelector('.install-venv-btn');
  if (setupBtn) {
    setupBtn.disabled = true;
    setupBtn.textContent = 'Setting up...';
  }

  try {
    addLog('Setting up Python virtual environment and installing dependencies...', 'info');

    // Listen for progress updates
    window.electronAPI.onPythonInstallProgress?.((progress) => {
      addLog(progress, 'info');
    });

    const result = await window.electronAPI.installPythonDependencies();

    if (result.success) {
      addLog(result.message, 'success');
      alert('Python virtual environment and dependencies installed successfully!');

      // Refresh tools
      setTimeout(() => {
        checkAllTools();
      }, 1000);
    } else {
      addLog(`Failed to setup Python venv: ${result.message}`, 'error');
      alert(`Failed to setup Python venv: ${result.message}`);
    }
  } catch (error) {
    console.error('Error setting up Python venv:', error);
    addLog(`Error setting up Python venv: ${error.message}`, 'error');
    alert(`Error setting up Python venv: ${error.message}`);
  } finally {
    if (setupBtn) {
      setupBtn.disabled = false;
      setupBtn.textContent = 'Setup';
    }
  }
}

// Install all missing tools
async function installAllMissingTools() {
  const missingRequired = [];

  for (const [toolKey, result] of Object.entries(toolsStatus)) {
    if (result.tool.required && !result.installed) {
      missingRequired.push(toolKey);
    }
  }

  if (missingRequired.length === 0) {
    alert('All required tools are already installed!');
    return;
  }

  if (!confirm(`Install ${missingRequired.length} missing required tool(s)?`)) {
    return;
  }

  installAllBtn.disabled = true;
  installAllBtn.textContent = 'Installing...';

  try {
    for (const toolKey of missingRequired) {
      addLog(`Installing ${toolKey}...`, 'info');
      await installTool(toolKey);
      await new Promise(resolve => setTimeout(resolve, 2000)); // Wait between installs
    }

    addLog('All tools installation completed. Please refresh to verify.', 'success');
    alert('Installation process completed. Please click "Refresh Status" to verify all tools are installed.');
  } catch (error) {
    addLog(`Error installing tools: ${error.message}`, 'error');
  } finally {
    installAllBtn.disabled = false;
    installAllBtn.textContent = '📦 Install All Missing Tools';
    checkAllTools();
  }
}

// Verify setup
async function verifySetup() {
  checkSetupBtn.disabled = true;
  checkSetupBtn.textContent = 'Checking...';

  try {
    const tools = await window.electronAPI.checkAllTools();
    const venv = await window.electronAPI.checkPythonVenv();

    const missingRequired = [];
    for (const [toolKey, result] of Object.entries(tools)) {
      if (result.tool.required && !result.installed) {
        missingRequired.push(result.tool.name);
      }
    }

    if (!venv.dependenciesInstalled) {
      missingRequired.push('Python Virtual Environment');
    }

    if (missingRequired.length === 0) {
      setupStatus.style.display = 'block';
      setupStatusMessage.className = 'status-message status-success';
      setupStatusMessage.textContent = '✅ All required tools and dependencies are installed and ready!';
      addLog('Setup verification: All tools ready!', 'success');
    } else {
      setupStatus.style.display = 'block';
      setupStatusMessage.className = 'status-message status-error';
      setupStatusMessage.textContent = `❌ Missing: ${missingRequired.join(', ')}. Please install these tools.`;
      addLog(`Setup verification: Missing ${missingRequired.join(', ')}`, 'error');
    }
  } catch (error) {
    setupStatus.style.display = 'block';
    setupStatusMessage.className = 'status-message status-error';
    setupStatusMessage.textContent = `Error verifying setup: ${error.message}`;
    addLog(`Setup verification error: ${error.message}`, 'error');
  } finally {
    checkSetupBtn.disabled = false;
    checkSetupBtn.textContent = '✅ Verify Setup';
  }
}

// Update install all button
function updateInstallAllButton() {
  if (!installAllBtn) return;

  const missingRequired = [];
  for (const [toolKey, result] of Object.entries(toolsStatus)) {
    if (result.tool.required && !result.installed) {
      missingRequired.push(toolKey);
    }
  }

  if (missingRequired.length > 0) {
    installAllBtn.disabled = false;
    installAllBtn.textContent = `📦 Install All Missing Tools (${missingRequired.length})`;
  } else {
    installAllBtn.disabled = true;
    installAllBtn.textContent = '📦 All Tools Installed';
  }
}

