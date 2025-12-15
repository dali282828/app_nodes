const { contextBridge, ipcRenderer } = require('electron');

// Expose protected methods that allow the renderer process to use
// the ipcRenderer without exposing the entire object
contextBridge.exposeInMainWorld('electronAPI', {
  getNodeStatus: () => ipcRenderer.invoke('get-node-status'),
  checkSetup: () => ipcRenderer.invoke('check-setup'),
  startNode: (config) => ipcRenderer.invoke('start-node', config),
  stopNode: () => ipcRenderer.invoke('stop-node'),
  openExternal: (url) => ipcRenderer.invoke('open-external', url),
  getAppVersion: () => ipcRenderer.invoke('get-app-version'),
  
  // Ollama management
  getOllamaInfo: () => ipcRenderer.invoke('get-ollama-info'),
  listOllamaModels: () => ipcRenderer.invoke('list-ollama-models'),
  pullOllamaModel: (modelName) => ipcRenderer.invoke('pull-ollama-model', modelName),
  deleteOllamaModel: (modelName) => ipcRenderer.invoke('delete-ollama-model', modelName),
  
  // Auto-configure
  analyzeSystem: () => ipcRenderer.invoke('analyze-system'),
  
  // Tools & Setup management
  checkAllTools: () => ipcRenderer.invoke('check-all-tools'),
  checkPythonVenv: () => ipcRenderer.invoke('check-python-venv'),
  installTool: (toolKey) => ipcRenderer.invoke('install-tool', toolKey),
  installPythonDependencies: () => ipcRenderer.invoke('install-python-dependencies'),
  openToolDownload: (toolKey) => ipcRenderer.invoke('open-tool-download', toolKey),
  
  // Event listeners
  onNodeStatusUpdate: (callback) => {
    ipcRenderer.on('node-status-update', (event, status) => callback(status));
  },
  onNodeLog: (callback) => {
    ipcRenderer.on('node-log', (event, log) => callback(log));
  },
  onResourceStatsUpdate: (callback) => {
    ipcRenderer.on('resource-stats-update', (event, stats) => callback(stats));
  },
  onPythonInstallProgress: (callback) => {
    ipcRenderer.on('python-install-progress', (event, progress) => callback(progress));
  },
  
  // Remove listeners
  removeAllListeners: (channel) => {
    ipcRenderer.removeAllListeners(channel);
  }
});

