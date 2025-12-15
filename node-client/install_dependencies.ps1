# Install dependencies for node-client
# This script installs all required Python packages including huggingface_hub

Write-Host "Installing node-client dependencies..." -ForegroundColor Green

# Check if we're in a virtual environment
if ($env:VIRTUAL_ENV) {
    Write-Host "Virtual environment detected: $env:VIRTUAL_ENV" -ForegroundColor Yellow
} else {
    Write-Host "Warning: No virtual environment detected. Consider activating one first." -ForegroundColor Yellow
    Write-Host "To create and activate a virtual environment:" -ForegroundColor Yellow
    Write-Host "  python -m venv venv" -ForegroundColor Cyan
    Write-Host "  .\venv\Scripts\Activate.ps1" -ForegroundColor Cyan
}

# Install requirements
Write-Host "`nInstalling packages from requirements.txt..." -ForegroundColor Green
pip install -r requirements.txt

if ($LASTEXITCODE -eq 0) {
    Write-Host "`n✓ Dependencies installed successfully!" -ForegroundColor Green
    
    # Verify huggingface_hub installation
    Write-Host "`nVerifying huggingface_hub installation..." -ForegroundColor Green
    python -c "import huggingface_hub; print(f'✓ huggingface_hub version: {huggingface_hub.__version__}')"
    
    if ($LASTEXITCODE -eq 0) {
        Write-Host "`n✓ All dependencies are properly installed!" -ForegroundColor Green
    } else {
        Write-Host "`n✗ Warning: huggingface_hub verification failed" -ForegroundColor Red
        Write-Host "Try installing it manually: pip install huggingface_hub" -ForegroundColor Yellow
    }
} else {
    Write-Host "`n✗ Installation failed. Please check the error messages above." -ForegroundColor Red
    exit 1
}

