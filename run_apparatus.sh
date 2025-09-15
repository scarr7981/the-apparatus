#!/bin/bash

# The Apparatus - Multi-Model Chain Review System
# Startup script for running the API server

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Configuration
API_PORT="${API_PORT:-8001}"
API_URL="${API_URL:-http://localhost:$API_PORT}"
VENV_DIR="venv"
API_PID_FILE=".apparatus_api.pid"

# Function to print colored messages
print_msg() {
    local color=$1
    local message=$2
    echo -e "${color}${message}${NC}"
}

# Function to check if command exists
command_exists() {
    command -v "$1" >/dev/null 2>&1
}

# Function to check if port is in use
port_in_use() {
    lsof -i:$1 >/dev/null 2>&1 || netstat -an | grep -q ":$1.*LISTEN"
}

# Function to setup virtual environment
setup_venv() {
    if [ ! -d "$VENV_DIR" ]; then
        print_msg "$YELLOW" "📦 Creating virtual environment..."
        python3 -m venv "$VENV_DIR"
        print_msg "$GREEN" "✅ Virtual environment created"
    else
        print_msg "$BLUE" "ℹ️  Virtual environment already exists"
    fi
}

# Function to activate virtual environment
activate_venv() {
    if [ -f "$VENV_DIR/bin/activate" ]; then
        source "$VENV_DIR/bin/activate"
        print_msg "$GREEN" "✅ Virtual environment activated"
    elif [ -f "$VENV_DIR/Scripts/activate" ]; then
        source "$VENV_DIR/Scripts/activate"
        print_msg "$GREEN" "✅ Virtual environment activated (Windows)"
    else
        print_msg "$RED" "❌ Failed to activate virtual environment"
        exit 1
    fi
}

# Function to install dependencies
install_deps() {
    print_msg "$YELLOW" "📦 Installing dependencies..."

    # Upgrade pip first
    pip install --upgrade pip >/dev/null 2>&1

    # Install requirements
    if [ -f "apparatus_cli_requirements.txt" ]; then
        pip install -r apparatus_cli_requirements.txt
        print_msg "$GREEN" "✅ CLI requirements installed"
    fi

    if [ -f "requirements.txt" ]; then
        pip install -r requirements.txt
        print_msg "$GREEN" "✅ General requirements installed"
    fi
}

# Function to check dependencies
check_deps() {
    local missing_deps=0

    # Check for Python modules
    python -c "import fastapi" 2>/dev/null || missing_deps=1
    python -c "import uvicorn" 2>/dev/null || missing_deps=1
    python -c "import requests" 2>/dev/null || missing_deps=1

    return $missing_deps
}

# Function to start API server
start_api() {
    if [ -f "$API_PID_FILE" ]; then
        local old_pid=$(cat "$API_PID_FILE")
        if kill -0 "$old_pid" 2>/dev/null; then
            print_msg "$YELLOW" "⚠️  API server already running (PID: $old_pid)"
            return 0
        else
            rm "$API_PID_FILE"
        fi
    fi

    if port_in_use "$API_PORT"; then
        print_msg "$RED" "❌ Port $API_PORT is already in use"
        print_msg "$YELLOW" "ℹ️  Try setting a different port: API_PORT=8002 $0"
        exit 1
    fi

    print_msg "$YELLOW" "🚀 Starting API server on port $API_PORT..."

    # Start API server in background
    export PYTHONPATH="$PWD/src:$PYTHONPATH"
    nohup python -m apparatus.api --port "$API_PORT" > apparatus_api.log 2>&1 &
    local api_pid=$!
    echo $api_pid > "$API_PID_FILE"

    # Wait for API to be ready
    local max_attempts=30
    local attempt=0
    while [ $attempt -lt $max_attempts ]; do
        if curl -s "$API_URL/health" >/dev/null 2>&1; then
            print_msg "$GREEN" "✅ API server started (PID: $api_pid)"
            return 0
        fi
        sleep 1
        attempt=$((attempt + 1))
    done

    print_msg "$RED" "❌ API server failed to start"
    kill $api_pid 2>/dev/null
    rm "$API_PID_FILE"
    exit 1
}

# Function to stop API server
stop_api() {
    if [ -f "$API_PID_FILE" ]; then
        local pid=$(cat "$API_PID_FILE")
        if kill -0 "$pid" 2>/dev/null; then
            print_msg "$YELLOW" "🛑 Stopping API server (PID: $pid)..."
            kill "$pid"
            rm "$API_PID_FILE"
            print_msg "$GREEN" "✅ API server stopped"
        else
            rm "$API_PID_FILE"
            print_msg "$YELLOW" "ℹ️  API server not running"
        fi
    else
        print_msg "$YELLOW" "ℹ️  No API server PID file found"
    fi
}


# Function to show status
show_status() {
    print_msg "$BLUE" "📊 The Apparatus Status"
    echo "------------------------"

    # Check API server
    if [ -f "$API_PID_FILE" ]; then
        local pid=$(cat "$API_PID_FILE")
        if kill -0 "$pid" 2>/dev/null; then
            print_msg "$GREEN" "✅ API Server: Running (PID: $pid, Port: $API_PORT)"
        else
            print_msg "$RED" "❌ API Server: Not running (stale PID file)"
        fi
    else
        print_msg "$YELLOW" "⚠️  API Server: Not running"
    fi

    # Check virtual environment
    if [ -d "$VENV_DIR" ]; then
        print_msg "$GREEN" "✅ Virtual Environment: Exists"
    else
        print_msg "$YELLOW" "⚠️  Virtual Environment: Not created"
    fi

    # Check log file
    if [ -f "apparatus_api.log" ]; then
        local log_size=$(du -h apparatus_api.log | cut -f1)
        print_msg "$BLUE" "📄 API Log: $log_size"
    fi
}

# Function to tail logs
tail_logs() {
    if [ -f "apparatus_api.log" ]; then
        print_msg "$BLUE" "📄 Tailing API logs (CTRL+C to stop)..."
        tail -f apparatus_api.log
    else
        print_msg "$YELLOW" "⚠️  No log file found"
    fi
}

# Main script logic
main() {
    case "${1:-}" in
        stop)
            stop_api
            ;;
        status)
            show_status
            ;;
        logs)
            tail_logs
            ;;
        install)
            setup_venv
            activate_venv
            install_deps
            print_msg "$GREEN" "✅ Dependencies installed"
            ;;
        clean)
            stop_api
            rm -f apparatus_api.log "$API_PID_FILE"
            print_msg "$GREEN" "✅ Cleaned up log and PID files"
            ;;
        help|--help|-h)
            echo "The Apparatus - Multi-Model Chain Review System API Server"
            echo ""
            echo "Usage: $0 [command]"
            echo ""
            echo "Commands:"
            echo "  (none)     Start the API server (default)"
            echo "  stop       Stop the API server"
            echo "  status     Show status of API server"
            echo "  logs       Tail API server logs"
            echo "  install    Install/update dependencies only"
            echo "  clean      Stop server and remove log files"
            echo "  help       Show this help message"
            echo ""
            echo "Environment Variables:"
            echo "  API_PORT   Port for API server (default: 8001)"
            echo ""
            echo "Example:"
            echo "  $0              # Start API server on port 8001"
            echo "  API_PORT=8002 $0  # Start on port 8002"
            ;;
        *)
            # Default: start API server
            print_msg "$BLUE" "🔬 The Apparatus - Multi-Model Chain Review System"
            print_msg "$BLUE" "================================================="
            echo ""

            # Check Python
            if ! command_exists python3 && ! command_exists python; then
                print_msg "$RED" "❌ Python 3 is required but not found"
                exit 1
            fi

            # Setup and activate virtual environment
            setup_venv
            activate_venv

            # Check and install dependencies if needed
            check_deps || install_deps

            # Start API server
            start_api

            print_msg "$GREEN" "✅ API server is running on port $API_PORT"
            print_msg "$YELLOW" "ℹ️  API endpoint: $API_URL"
            print_msg "$YELLOW" "ℹ️  View logs: tail -f apparatus_api.log"
            print_msg "$YELLOW" "ℹ️  Stop server: $0 stop"
            echo ""
            print_msg "$BLUE" "📝 Server is running in background. Press CTRL+C to exit this script."
            print_msg "$BLUE" "   (The server will continue running)"

            # Keep script running to show it's active
            trap 'echo ""; print_msg "$YELLOW" "ℹ️  Script exited. Server still running. Use $0 stop to stop server."; exit 0' INT TERM

            # Wait indefinitely
            while true; do
                sleep 60
            done
            ;;
    esac
}

# Run main function
main "$@"