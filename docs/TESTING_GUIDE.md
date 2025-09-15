# 🧪 Apparatus Testing Guide

## Both Review and Conversation Modes

The Apparatus now supports both **structured review mode** and **conversational mode**. This guide helps you test both effectively.

## 📦 Model Storage Management

### Configure Custom Storage Path
```bash
# Configure model storage location (saves ~58GB of models)
./setup_model_storage.sh
```

### Manual Configuration
```bash
# Set custom path for Ollama models
export OLLAMA_MODELS="/path/to/your/models"

# Add to shell profile for persistence
echo 'export OLLAMA_MODELS="/path/to/your/models"' >> ~/.bashrc
```

### Model Requirements
- **deepseek-coder:33b** - ~18GB (Security analysis)
- **starcoder2:15b** - ~9GB (Logic analysis) 
- **codellama:34b** - ~19GB (Performance optimization)
- **codestral:22b** - ~12GB (Style refinement)
- **Total**: ~58GB

## 🚀 Quick Start Testing

### 1. Automated Test Suite
```bash
cd apparatus
python test_both_modes.py
```

This runs comprehensive tests of both modes automatically.

### 2. Manual CLI Testing
```bash
./apparatus-chat
```

## 📋 Review Mode Testing

### Test Structured Review
In the CLI, enter vulnerable code:
```python
def login(username, password):
    if password == "admin123":  # Hardcoded password
        return True
    return False

def process_data(data):
    result = eval(data)  # Security vulnerability  
    return result
```

Press Enter twice to trigger review. Should find:
- ✅ Hardcoded password vulnerability
- ✅ Code injection via eval()
- ✅ Missing input validation
- ✅ Improvement suggestions

### Test File Review
```bash
# Create test file
echo 'def unsafe_code():
    user_input = input("Enter code: ")
    exec(user_input)  # Dangerous!
    return "Done"' > test_security.py

# Review in CLI
/review test_security.py
```

## 💬 Conversation Mode Testing

### Test Orchestrated Conversation (Recommended)
```
/chat
```
Then ask: *"What makes this code insecure?"* with the vulnerable code above.

**Expected**: Qwen 2.5 14B asks clarifying questions, then coordinates with specialized models for analysis.

### Test Direct Security Conversation
```
/chat deepseek-coder security_chat
```
Then ask: *"What makes this code insecure?"* with the vulnerable code above.

**Expected**: Direct deep security analysis from DeepSeek-Coder.

### Test Logic Debugging
```
/chat starcoder2 logic_debug
```
Then provide buggy code:
```python
def fibonacci(n):
    if n <= 1:
        return n
    return fibonacci(n-1) + fibonacci(n-3)  # Bug: should be n-2
```

**Expected**: Step-by-step debugging, logic trace, fix suggestions.

### Test Performance Tuning
```
/chat codellama performance_tuning
```
Then provide inefficient code:
```python
def find_duplicates(lst):
    duplicates = []
    for i in range(len(lst)):
        for j in range(i+1, len(lst)):
            if lst[i] == lst[j] and lst[i] not in duplicates:
                duplicates.append(lst[i])
    return duplicates
```

**Expected**: Performance analysis, optimization suggestions, complexity discussion.

## 🎯 Test Scenarios

### Scenario 1: Review → Conversation Flow
1. Review code with `/paste` mode
2. Note issues found
3. Start conversation: `/chat deepseek-coder security_chat`
4. Ask about specific issues found
5. Get detailed explanations

### Scenario 2: Multi-Model Comparison
1. `/chat deepseek-coder security_chat` - Ask about security
2. `/quit` to end conversation
3. `/chat codellama performance_tuning` - Ask about performance
4. Compare responses and approaches

### Scenario 3: Code Context Conversation
1. Enter code in main chat
2. `/chat starcoder2 logic_debug` 
3. Code should be automatically provided as context
4. Ask questions about the logic

## 🔧 CLI Commands Reference

### Review Commands
- `/review <file>` - Review specific file
- `/paste` - Multi-line code entry
- `/strategy <name>` - Set review strategy
- `/similar` - Find similar reviewed code

### Conversation Commands
- `/chat <model> [mode]` - Start conversation
- `/models` - Show available models/modes
- `/conversations` - List active conversations

### Models Available
- `qwen2.5-coder` - Orchestrator with clarifying questions (default via `/chat`)
- `deepseek-coder` - Security & comprehensive analysis
- `starcoder2` - Logic analysis & debugging  
- `codellama` - Performance optimization
- `codestral` - Style & refinements

### Conversation Modes
- `security_chat` - Security-focused discussion
- `logic_debug` - Step-by-step debugging
- `performance_tuning` - Performance optimization
- `style_discussion` - Code style & best practices
- `general_help` - General assistance (default)

## 🧠 Memory Integration Testing

### Test Memory Features
```
# After reviewing code
/memory           # Check memory status
/search security  # Search previous reviews  
/similar         # Find similar code patterns
```

## ⚡ Performance Testing

### Test Response Times
- **Review Mode**: Should complete in 30-120 seconds for short code
- **Conversation Mode**: Should respond in 5-15 seconds per message
- **Memory Operations**: Should complete in <2 seconds

### Test Concurrent Usage
1. Open multiple CLI instances
2. Run reviews and conversations simultaneously
3. Check for conflicts or errors

## 🐛 Common Issues & Solutions

### Issue: "Model not available"
**Solution**: Check that Ollama is running and models are installed:
```bash
ollama list
ollama pull deepseek-coder:33b
```

### Issue: "MCP not connected"
**Solution**: Start MCP memory service on port 8000

### Issue: Conversation timeout
**Solution**: Check Ollama service and model memory requirements

## 📊 Success Criteria

✅ **Review Mode Works**: Finds security issues, suggests improvements  
✅ **Conversation Mode Works**: Provides detailed explanations  
✅ **Mode Switching**: Can switch between review and conversation seamlessly  
✅ **Memory Integration**: Stores and recalls previous sessions  
✅ **Multi-Model Support**: All 4 models respond appropriately  
✅ **Context Awareness**: Conversations reference provided code  

## 🎯 Expected Test Results

When running `python test_both_modes.py`:

```
🧪 Running Apparatus Test Suite
==================================================
✅ Health check passed
✅ Review completed in 45.2s
✅ Conversation started: 12ab34cd...
✅ Follow-up response received
✅ MCP Status: healthy

📊 Test Results Summary:
   Health Check: ✅ PASS
   Review Mode: ✅ PASS  
   Conversation Mode: ✅ PASS
   Memory Integration: ✅ PASS

🎯 Overall: 4/4 tests passed
🎉 All tests passed! Both modes are working correctly.
```

This confirms both structured review and conversational modes are fully operational!