# AIForge Node - Desktop Application

Cross-platform desktop application for running AIForge Network nodes.

## Features

- 🖥️ **Cross-Platform**: Windows, macOS, and Linux support
- 🎨 **Modern UI**: Clean and intuitive interface
- ⚡ **Easy Setup**: Simple configuration and one-click start
- 📊 **Real-time Status**: Monitor node status, jobs, and earnings
- 📝 **Live Logs**: View node logs in real-time
- 🔧 **Auto-Detection**: Automatically detects OS and model runners

## Installation

### Development

1. Install dependencies:
```bash
npm install
```

2. Start the app:
```bash
npm start
```

### Building Installers

#### Windows
```bash
npm run build:win
```
Creates a `.exe` installer in the `dist` folder.

#### macOS
```bash
npm run build:mac
```
Creates a `.dmg` file in the `dist` folder.

#### Linux
```bash
npm run build:linux
```
Creates `.AppImage` and `.deb` packages in the `dist` folder.

## Configuration

The app requires:
- Python 3.11+ installed
- Node client dependencies installed (in `../node-client`)
- Coordinator URL (default: http://localhost:8000)

## Usage

1. **Configure Node**:
   - Enter node name
   - Set coordinator URL
   - Configure max concurrent jobs
   - Enable GPU if available

2. **Start Node**:
   - Click "Start Node"
   - Node will automatically:
     - Detect OS
     - Detect model runner (Ollama, LLM, or Transformers)
     - Register with coordinator
     - Start polling for jobs

3. **Monitor**:
   - View real-time status
   - Check job completion count
   - View earnings
   - Read logs

## Requirements

- **Windows**: Python 3.11+, Ollama (optional)
- **macOS**: Python 3.11+, Ollama (optional)
- **Linux**: Python 3.11+, Ollama or LLM (optional)

## Project Structure

```
app_nodes/
├── main.js          # Electron main process
├── preload.js       # Preload script (IPC bridge)
├── renderer.js      # Renderer process (UI logic)
├── index.html       # UI markup
├── styles.css       # Styles
├── package.json     # Dependencies and build config
└── assets/          # Icons and assets
```

## Development

The app uses:
- **Electron**: Desktop app framework
- **IPC**: Communication between main and renderer processes
- **Python Shell**: Runs the node client Python script

## Building for Production

1. Update version in `package.json`
2. Add icons to `assets/` folder:
   - `icon.ico` (Windows)
   - `icon.icns` (macOS)
   - `icon.png` (Linux)
3. Run build command for your platform
4. Installers will be in `dist/` folder

## Troubleshooting

### Node won't start
- Check Python is installed and in PATH
- Verify node-client dependencies are installed
- Check coordinator URL is correct

### No jobs received
- Verify node is registered (check Node ID)
- Check coordinator has jobs available
- Verify OS requirements match group requirements

## License

MIT

