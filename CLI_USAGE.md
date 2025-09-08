# The Apparatus CLI - Usage Guide

## Quick Start

```bash
# Run the simple, traditional CLI (recommended)
./apparatus-chat

# Or run the fancy interface with split panes
./apparatus-chat --fancy
```

## Simple CLI Commands

### Code Review
- **Paste and review**: Just paste your code and press Enter twice
- `/review <file>` - Review a specific file
- `/paste` - Enter multi-line mode (end with `<<<END>>>`)
- `/strategy <type>` - Set review strategy (comprehensive/security/performance/style)

### Memory & History
- `/history` - Show recent reviews
- `/search <query>` - Search previous reviews  
- `/clear` - Clear review history

### System
- `/status` - Show system status
- `/help` - Show help
- `/quit` or `/exit` - Exit

## Examples

### Quick Code Review
```
apparatus> print("hello world")

[Press Enter on empty line to review]
```

### File Review  
```
apparatus> /review my_script.py
```

### Multi-line Code
```
apparatus> /paste
Paste your code below. End with <<<END>>> on a new line:
def my_function():
    return "test"
<<<END>>>
```

### Change Strategy
```
apparatus> /strategy security
apparatus> /review suspicious_code.py
```

## Features

✅ **Simple Input**: Normal terminal input that actually works  
✅ **Real-time Feedback**: Progress indicators during reviews  
✅ **Multi-model Analysis**: 5 specialized models review your code  
✅ **Memory Integration**: Stores reviews for future reference  
✅ **File Review**: Direct file analysis  
✅ **History Tracking**: Review history and search  
✅ **Multiple Strategies**: Focus on security, performance, style, or comprehensive  

## Interface Comparison

| Feature | Simple CLI | Fancy CLI |
|---------|------------|-----------|
| Input handling | ✅ Works perfectly | ❌ Input issues |
| Visual design | Clean and minimal | Rich split-pane |
| Complexity | Low | High |
| Reliability | High | Variable |
| **Recommended** | ✅ **Yes** | Only for demos |

The simple CLI is the recommended interface for daily use.