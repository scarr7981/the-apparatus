#!/bin/bash
"""
Model Storage Configuration for The Apparatus
Helps configure custom storage paths for Ollama models
"""

set -e

echo "🔬 The Apparatus - Model Storage Configuration"
echo "=============================================="
echo ""

# Check current storage
if [ -n "$OLLAMA_MODELS" ]; then
    echo "Current model storage: $OLLAMA_MODELS"
else
    echo "Current model storage: ~/.ollama/models/ (default)"
fi

echo ""
echo "Model Requirements for The Apparatus:"
echo "  - deepseek-coder:33b    (~19GB) - Security analysis & comprehensive review"
echo "  - starcoder2:15b        (~9GB)  - Logic analysis & bug detection"
echo "  - codellama:34b         (~19GB) - Performance optimization"
echo "  - codestral:22b         (~13GB) - Code style & polish"
echo "  - qwen2.5-coder:14b     (~9GB)  - Conversation orchestrator"
echo "  Total: ~69GB"
echo ""

read -p "Enter new model storage path (or press Enter to keep current): " new_path

if [ -n "$new_path" ]; then
    # Expand tilde if present
    expanded_path=$(eval echo "$new_path")
    
    # Create directory if it doesn't exist
    mkdir -p "$expanded_path"
    
    if [ ! -d "$expanded_path" ]; then
        echo "❌ Failed to create directory: $expanded_path"
        exit 1
    fi
    
    echo ""
    echo "Setting OLLAMA_MODELS to: $expanded_path"
    
    # Add to shell profile
    shell_profile=""
    if [ -n "$ZSH_VERSION" ]; then
        shell_profile="$HOME/.zshrc"
    elif [ -n "$BASH_VERSION" ]; then
        shell_profile="$HOME/.bashrc"
    fi
    
    if [ -n "$shell_profile" ]; then
        echo "export OLLAMA_MODELS='$expanded_path'" >> "$shell_profile"
        echo "✅ Added to $shell_profile"
        echo ""
        echo "Reload your shell or run:"
        echo "source $shell_profile"
        echo "export OLLAMA_MODELS='$expanded_path'"
    fi
    
    # Export for current session
    export OLLAMA_MODELS="$expanded_path"
    echo ""
    echo "✅ Model storage configured: $OLLAMA_MODELS"
    
    # If models already exist, offer to move them
    old_path="$HOME/.ollama/models"
    if [ -d "$old_path" ] && [ "$old_path" != "$expanded_path" ]; then
        echo ""
        echo "📁 Existing models found in: $old_path"
        echo "   Size: $(du -sh "$old_path" 2>/dev/null | cut -f1)"
        echo ""
        read -p "Move existing models to new location? (y/N): " move_models
        
        if [[ "$move_models" =~ ^[Yy]$ ]]; then
            echo "Moving models..."
            cp -r "$old_path"/* "$expanded_path/" 2>/dev/null || true
            echo "✅ Models moved to: $expanded_path"
            echo ""
            echo "You can safely remove the old directory:"
            echo "rm -rf $old_path"
        fi
    fi
else
    echo "No changes made to model storage path"
fi

echo ""
echo "Current configuration:"
echo "OLLAMA_MODELS: ${OLLAMA_MODELS:-~/.ollama/models/ (default)}"
echo ""
echo "To download The Apparatus models (after installing Ollama):"
echo "ollama pull deepseek-coder:33b"
echo "ollama pull starcoder2:15b"
echo "ollama pull codellama:34b"
echo "ollama pull codestral:22b"
echo "ollama pull qwen2.5-coder:14b"