#!/bin/bash
# Install dependencies for node-client
# This script installs all required Python packages including huggingface_hub

echo "Installing node-client dependencies..."

# Check if we're in a virtual environment
if [ -n "$VIRTUAL_ENV" ]; then
    echo "Virtual environment detected: $VIRTUAL_ENV"
else
    echo "Warning: No virtual environment detected. Consider activating one first."
    echo "To create and activate a virtual environment:"
    echo "  python3 -m venv venv"
    echo "  source venv/bin/activate"
fi

# Install requirements
echo ""
echo "Installing packages from requirements.txt..."
pip install -r requirements.txt

if [ $? -eq 0 ]; then
    echo ""
    echo "✓ Dependencies installed successfully!"
    
    # Verify huggingface_hub installation
    echo ""
    echo "Verifying huggingface_hub installation..."
    python3 -c "import huggingface_hub; print(f'✓ huggingface_hub version: {huggingface_hub.__version__}')"
    
    if [ $? -eq 0 ]; then
        echo ""
        echo "✓ All dependencies are properly installed!"
    else
        echo ""
        echo "✗ Warning: huggingface_hub verification failed"
        echo "Try installing it manually: pip install huggingface_hub"
    fi
else
    echo ""
    echo "✗ Installation failed. Please check the error messages above."
    exit 1
fi

