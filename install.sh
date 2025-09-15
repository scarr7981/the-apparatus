#!/bin/bash

# The Apparatus - Complete Installation Script
# This script installs all dependencies including Ollama and required models

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
MAGENTA='\033[0;35m'
NC='\033[0m' # No Color

# Configuration
VENV_DIR="venv"
REQUIRED_PYTHON_VERSION="3.11"
TOTAL_MODEL_SIZE_GB=150

# Required Ollama models with their sizes (approximate)
declare -A MODELS=(
    ["deepseek-coder:33b"]="19GB - Security analysis & comprehensive review"
    ["starcoder2:15b"]="9GB - Logic analysis & bug detection"
    ["codellama:34b"]="19GB - Performance optimization"
    ["codestral:22b"]="13GB - Code style & polish"
    ["qwen2.5-coder:14b"]="9GB - Conversation orchestrator"
)

# Function to print colored messages
print_msg() {
    local color=$1
    local message=$2
    echo -e "${color}${message}${NC}"
}

# Function to print header
print_header() {
    echo ""
    print_msg "$CYAN" "═══════════════════════════════════════════════════════════"
    print_msg "$CYAN" "           🔬 THE APPARATUS - Installation Script"
    print_msg "$CYAN" "═══════════════════════════════════════════════════════════"
    echo ""
}

# Function to check if command exists
command_exists() {
    command -v "$1" >/dev/null 2>&1
}

# Function to check Python version
check_python_version() {
    if command_exists python3; then
        local version=$(python3 -c 'import sys; print(".".join(map(str, sys.version_info[:2])))')
        local required_major=$(echo $REQUIRED_PYTHON_VERSION | cut -d. -f1)
        local required_minor=$(echo $REQUIRED_PYTHON_VERSION | cut -d. -f2)
        local actual_major=$(echo $version | cut -d. -f1)
        local actual_minor=$(echo $version | cut -d. -f2)

        if [ "$actual_major" -ge "$required_major" ] && [ "$actual_minor" -ge "$required_minor" ]; then
            return 0
        fi
    fi
    return 1
}

# Function to check disk space
check_disk_space() {
    local available_gb=$(df -BG . | awk 'NR==2 {print $4}' | sed 's/G//')
    if [ "$available_gb" -lt "$TOTAL_MODEL_SIZE_GB" ]; then
        print_msg "$YELLOW" "⚠️  Warning: You have ${available_gb}GB available, but models require ~${TOTAL_MODEL_SIZE_GB}GB"
        print_msg "$YELLOW" "   Installation will continue, but you may run out of space."
        read -p "Continue anyway? (y/N): " -n 1 -r
        echo
        if [[ ! $REPLY =~ ^[Yy]$ ]]; then
            print_msg "$RED" "Installation cancelled."
            exit 1
        fi
    else
        print_msg "$GREEN" "✅ Sufficient disk space available (${available_gb}GB)"
    fi
}

# Function to install Ollama
install_ollama() {
    print_msg "$BLUE" "\n📦 Installing Ollama..."

    if command_exists ollama; then
        print_msg "$GREEN" "✅ Ollama is already installed"
        local version=$(ollama --version 2>/dev/null | head -1)
        print_msg "$BLUE" "   Version: $version"
    else
        print_msg "$YELLOW" "📥 Downloading and installing Ollama..."

        # Detect OS and install accordingly
        if [[ "$OSTYPE" == "linux-gnu"* ]] || [[ "$OSTYPE" == "linux" ]]; then
            curl -fsSL https://ollama.com/install.sh | sh
        elif [[ "$OSTYPE" == "darwin"* ]]; then
            print_msg "$YELLOW" "📝 For macOS, please install Ollama from: https://ollama.com/download"
            print_msg "$YELLOW" "   Or use: brew install ollama"
            read -p "Press Enter once Ollama is installed..."
        elif [[ "$OSTYPE" == "msys" ]] || [[ "$OSTYPE" == "cygwin" ]] || [[ "$OSTYPE" == "win32" ]]; then
            print_msg "$YELLOW" "📝 For Windows, please install Ollama from: https://ollama.com/download"
            read -p "Press Enter once Ollama is installed..."
        else
            print_msg "$RED" "❌ Unsupported OS: $OSTYPE"
            print_msg "$YELLOW" "   Please install Ollama manually from: https://ollama.com/download"
            exit 1
        fi

        if command_exists ollama; then
            print_msg "$GREEN" "✅ Ollama installed successfully"
        else
            print_msg "$RED" "❌ Ollama installation failed"
            exit 1
        fi
    fi
}

# Function to start Ollama service
start_ollama_service() {
    print_msg "$BLUE" "\n🚀 Starting Ollama service..."

    # Check if Ollama is already running
    if curl -s http://localhost:11434/api/tags >/dev/null 2>&1; then
        print_msg "$GREEN" "✅ Ollama service is already running"
    else
        print_msg "$YELLOW" "Starting Ollama service in background..."

        # Start Ollama serve in background
        nohup ollama serve > ollama.log 2>&1 &
        local ollama_pid=$!

        # Wait for Ollama to be ready (max 30 seconds)
        local max_attempts=30
        local attempt=0
        while [ $attempt -lt $max_attempts ]; do
            if curl -s http://localhost:11434/api/tags >/dev/null 2>&1; then
                print_msg "$GREEN" "✅ Ollama service started (PID: $ollama_pid)"
                echo $ollama_pid > .ollama.pid
                break
            fi
            sleep 1
            attempt=$((attempt + 1))
        done

        if [ $attempt -eq $max_attempts ]; then
            print_msg "$RED" "❌ Failed to start Ollama service"
            print_msg "$YELLOW" "   Please start it manually with: ollama serve"
            exit 1
        fi
    fi
}

# Function to pull a single model
pull_model() {
    local model=$1
    local description=$2

    print_msg "$BLUE" "\n📥 Pulling $model..."
    print_msg "$YELLOW" "   Purpose: $description"

    # Check if model already exists
    if ollama list 2>/dev/null | grep -q "$model"; then
        print_msg "$GREEN" "✅ Model $model already available"
    else
        print_msg "$YELLOW" "   Downloading... (this may take several minutes)"
        if ollama pull "$model"; then
            print_msg "$GREEN" "✅ Successfully pulled $model"
        else
            print_msg "$RED" "❌ Failed to pull $model"
            return 1
        fi
    fi
}

# Function to pull all required models
pull_all_models() {
    print_msg "$BLUE" "\n🤖 Pulling required models..."
    print_msg "$YELLOW" "This will download approximately ${TOTAL_MODEL_SIZE_GB}GB of model data."

    read -p "Do you want to pull all models now? (y/N): " -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        print_msg "$YELLOW" "⚠️  Skipping model downloads. You can pull them later with:"
        for model in "${!MODELS[@]}"; do
            echo "    ollama pull $model"
        done
        return
    fi

    local failed_models=()

    for model in "${!MODELS[@]}"; do
        if ! pull_model "$model" "${MODELS[$model]}"; then
            failed_models+=("$model")
        fi
    done

    if [ ${#failed_models[@]} -gt 0 ]; then
        print_msg "$YELLOW" "\n⚠️  Some models failed to download:"
        for model in "${failed_models[@]}"; do
            print_msg "$YELLOW" "   - $model"
        done
        print_msg "$YELLOW" "You can retry with: ollama pull <model_name>"
    else
        print_msg "$GREEN" "\n✅ All models successfully downloaded!"
    fi
}

# Function to install Python dependencies
install_python_deps() {
    print_msg "$BLUE" "\n🐍 Setting up Python environment..."

    # Check Python version
    if ! check_python_version; then
        print_msg "$RED" "❌ Python $REQUIRED_PYTHON_VERSION+ is required"
        print_msg "$YELLOW" "   Please install Python $REQUIRED_PYTHON_VERSION or higher"
        exit 1
    fi

    print_msg "$GREEN" "✅ Python version check passed"

    # Create virtual environment if it doesn't exist
    if [ ! -d "$VENV_DIR" ]; then
        print_msg "$YELLOW" "📦 Creating virtual environment..."
        python3 -m venv "$VENV_DIR"
        print_msg "$GREEN" "✅ Virtual environment created"
    else
        print_msg "$GREEN" "✅ Virtual environment already exists"
    fi

    # Activate virtual environment
    if [ -f "$VENV_DIR/bin/activate" ]; then
        source "$VENV_DIR/bin/activate"
    elif [ -f "$VENV_DIR/Scripts/activate" ]; then
        source "$VENV_DIR/Scripts/activate"
    else
        print_msg "$RED" "❌ Failed to activate virtual environment"
        exit 1
    fi

    print_msg "$GREEN" "✅ Virtual environment activated"

    # Upgrade pip
    print_msg "$YELLOW" "📦 Upgrading pip..."
    pip install --upgrade pip --quiet

    # Install requirements
    if [ -f "requirements.txt" ]; then
        print_msg "$YELLOW" "📦 Installing Python dependencies from requirements.txt..."
        pip install -r requirements.txt --quiet
        print_msg "$GREEN" "✅ Dependencies installed"
    fi

    if [ -f "apparatus_cli_requirements.txt" ]; then
        print_msg "$YELLOW" "📦 Installing CLI dependencies..."
        pip install -r apparatus_cli_requirements.txt --quiet
        print_msg "$GREEN" "✅ CLI dependencies installed"
    fi
}

# Function to test the installation
test_installation() {
    print_msg "$BLUE" "\n🧪 Testing installation..."

    # Test Python imports
    print_msg "$YELLOW" "Testing Python imports..."
    if python -c "import fastapi, uvicorn, requests" 2>/dev/null; then
        print_msg "$GREEN" "✅ Python packages OK"
    else
        print_msg "$RED" "❌ Some Python packages are missing"
        return 1
    fi

    # Test Ollama connection
    print_msg "$YELLOW" "Testing Ollama connection..."
    if curl -s http://localhost:11434/api/tags >/dev/null 2>&1; then
        print_msg "$GREEN" "✅ Ollama service OK"
    else
        print_msg "$RED" "❌ Cannot connect to Ollama service"
        return 1
    fi

    # List available models
    print_msg "$BLUE" "\n📋 Available models:"
    ollama list 2>/dev/null | grep -E "deepseek|starcoder|codellama|codestral|qwen" || echo "   No required models installed yet"

    return 0
}

# Function to show next steps
show_next_steps() {
    print_msg "$CYAN" "\n═══════════════════════════════════════════════════════════"
    print_msg "$GREEN" "           ✅ Installation Complete!"
    print_msg "$CYAN" "═══════════════════════════════════════════════════════════"

    print_msg "$BLUE" "\n📝 Next steps:"
    print_msg "$YELLOW" "1. Ensure Ollama is running:"
    print_msg "$NC" "   ollama serve"

    print_msg "$YELLOW" "\n2. Start The Apparatus API:"
    print_msg "$NC" "   ./run_apparatus.sh"

    print_msg "$YELLOW" "\n3. In another terminal, start the CLI:"
    print_msg "$NC" "   source venv/bin/activate"
    print_msg "$NC" "   python apparatus_cli_simple.py"

    print_msg "$BLUE" "\n💡 Tips:"
    print_msg "$NC" "   - Check API health: curl http://localhost:8001/health"
    print_msg "$NC" "   - View API docs: http://localhost:8001/docs"
    print_msg "$NC" "   - Stop API: ./run_apparatus.sh stop"
    print_msg "$NC" "   - View logs: tail -f apparatus_api.log"

    if [ -f ".ollama.pid" ]; then
        local pid=$(cat .ollama.pid)
        print_msg "$YELLOW" "\n⚠️  Ollama is running in background (PID: $pid)"
        print_msg "$NC" "   To stop: kill $pid"
    fi
}

# Main installation flow
main() {
    print_header

    print_msg "$BLUE" "This script will install:"
    print_msg "$NC" "  • Ollama (if not installed)"
    print_msg "$NC" "  • Python dependencies"
    print_msg "$NC" "  • 5 AI models (~${TOTAL_MODEL_SIZE_GB}GB total)"
    echo ""

    read -p "Continue with installation? (y/N): " -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        print_msg "$RED" "Installation cancelled."
        exit 0
    fi

    # Check disk space
    check_disk_space

    # Install Python dependencies
    install_python_deps

    # Install and configure Ollama
    install_ollama
    start_ollama_service

    # Pull models
    pull_all_models

    # Test installation
    test_installation

    # Show next steps
    show_next_steps
}

# Handle script arguments
case "${1:-}" in
    models-only)
        print_header
        start_ollama_service
        pull_all_models
        ;;
    test)
        print_header
        test_installation
        ;;
    help|--help|-h)
        print_header
        echo "Usage: $0 [command]"
        echo ""
        echo "Commands:"
        echo "  (none)        Full installation (default)"
        echo "  models-only   Only pull Ollama models"
        echo "  test          Test the installation"
        echo "  help          Show this help message"
        ;;
    *)
        main
        ;;
esac