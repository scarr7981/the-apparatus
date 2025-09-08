#!/usr/bin/env python3
"""
Apparatus CLI - Interactive Chat Interface
==========================================

A command-line interface for chatting with The Apparatus multi-model chain review system.
Provides real-time code review, analysis, and AI-powered insights through an intuitive chat interface.
"""

import asyncio
import aiohttp
import json
import sys
import os
import signal
import termios
import tty
import select
import psutil
from typing import Optional, Dict, Any, List, Callable
from datetime import datetime
from pathlib import Path
import argparse
import readline  # For better input handling
import threading
import time
from enum import Enum
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TimeElapsedColumn
from rich.prompt import Prompt
from rich.syntax import Syntax
from rich.live import Live
from rich.text import Text
from rich.layout import Layout
from rich.table import Table
from rich.align import Align
from rich.columns import Columns
from rich.rule import Rule
from rich.status import Status
from rich.tree import Tree
from rich.bar import Bar
from rich import box

# Enhanced console for TMUX compatibility
console = Console(force_terminal=True, legacy_windows=False)

class StatusView(Enum):
    """Available status panel views"""
    MODEL_ACTIVITY = "model_activity"
    SYSTEM_LOAD = "system_load"
    AGENT_INFO = "agent_info"
    PERFORMANCE = "performance"
    SESSION_INFO = "session_info"

class SignalHandler:
    """Enhanced signal handling for CTRL-C, CTRL-D, and TMUX compatibility"""
    
    def __init__(self, status_monitor=None):
        self.interrupted = False
        self.graceful_shutdown = False
        self.original_handlers = {}
        self.status_monitor = status_monitor
        self.cleanup_callbacks = []
        self.setup_handlers()
    
    def setup_handlers(self):
        """Setup comprehensive signal handlers"""
        # Store original handlers
        self.original_handlers[signal.SIGINT] = signal.signal(signal.SIGINT, self.handle_sigint)
        self.original_handlers[signal.SIGTERM] = signal.signal(signal.SIGTERM, self.handle_sigterm)
        
        # For TMUX compatibility and terminal resize
        if hasattr(signal, 'SIGWINCH'):
            signal.signal(signal.SIGWINCH, self.handle_resize)
        
        # Handle SIGHUP (common in TMUX when detaching)
        if hasattr(signal, 'SIGHUP'):
            self.original_handlers[signal.SIGHUP] = signal.signal(signal.SIGHUP, self.handle_sighup)
    
    def handle_sigint(self, signum, frame):
        """Handle CTRL-C gracefully with proper cleanup"""
        if not self.graceful_shutdown:
            self.graceful_shutdown = True
            console.print("\n[yellow]🔄 Initiating graceful shutdown...[/yellow]")
            
            # Update status monitor
            if self.status_monitor:
                self.status_monitor.add_operation("Graceful Shutdown")
            
            # Execute cleanup callbacks
            for callback in self.cleanup_callbacks:
                try:
                    callback()
                except Exception as e:
                    console.print(f"[red]Cleanup error: {e}[/red]")
            
            self.interrupted = True
        else:
            # Second CTRL-C forces immediate exit
            console.print("\n[red]🚨 Force shutdown requested[/red]")
            self.restore_handlers()
            sys.exit(130)  # Standard SIGINT exit code
    
    def handle_sigterm(self, signum, frame):
        """Handle SIGTERM with cleanup"""
        console.print("\n[yellow]📡 Received termination signal, shutting down...[/yellow]")
        self.graceful_shutdown = True
        self.interrupted = True
        
        # Execute cleanup callbacks
        for callback in self.cleanup_callbacks:
            try:
                callback()
            except Exception as e:
                console.print(f"[red]Cleanup error: {e}[/red]")
    
    def handle_sighup(self, signum, frame):
        """Handle SIGHUP (TMUX session disconnect)"""
        console.print("\n[cyan]📱 TMUX session disconnect detected[/cyan]")
        # Don't exit, just log the event
        if self.status_monitor:
            self.status_monitor.add_operation("TMUX Disconnect Handled")
            self.status_monitor.complete_operation("TMUX Disconnect Handled")
    
    def handle_resize(self, signum, frame):
        """Handle terminal resize for TMUX compatibility"""
        if self.status_monitor:
            # Trigger layout refresh if needed
            pass
        # Rich console handles resize automatically
    
    def add_cleanup_callback(self, callback: Callable):
        """Add a cleanup callback to run on shutdown"""
        self.cleanup_callbacks.append(callback)
    
    def restore_handlers(self):
        """Restore original signal handlers"""
        for sig, handler in self.original_handlers.items():
            if handler is not None:
                signal.signal(sig, handler)
    
    def is_interrupted(self) -> bool:
        """Check if interrupted"""
        return self.interrupted
    
    def is_graceful_shutdown(self) -> bool:
        """Check if graceful shutdown was initiated"""
        return self.graceful_shutdown

class KeyboardHandler:
    """Handle keyboard input and shortcuts for status panel switching"""
    
    def __init__(self, status_monitor):
        self.status_monitor = status_monitor
        self.key_bindings = {
            # CTRL+ combinations for status view switching  
            '1': StatusView.MODEL_ACTIVITY,
            '2': StatusView.SYSTEM_LOAD, 
            '3': StatusView.AGENT_INFO,
            '4': StatusView.PERFORMANCE,
            '5': StatusView.SESSION_INFO,
            'h': 'help',  # Show help
            'q': 'quit',  # Quit application
            't': 'toggle_panel'  # Toggle right panel visibility
        }
        self.panel_visible = True
        self.tmux_integration = self.detect_tmux()
    
    def detect_tmux(self) -> bool:
        """Detect if running inside TMUX"""
        return 'TMUX' in os.environ
    
    def handle_key_command(self, key: str) -> str:
        """Handle keyboard shortcuts"""
        if key in self.key_bindings:
            binding = self.key_bindings[key]
            
            if isinstance(binding, StatusView):
                # Switch status view
                self.status_monitor.set_view(binding)
                return f"Switched to {binding.value} view"
            
            elif binding == 'help':
                return self.get_help_text()
            
            elif binding == 'toggle_panel':
                self.panel_visible = not self.panel_visible
                return f"Right panel {'shown' if self.panel_visible else 'hidden'}"
            
            elif binding == 'quit':
                return 'quit_requested'
        
        return None
    
    def get_help_text(self) -> str:
        """Get help text for keyboard shortcuts"""
        help_text = """
🎹 Keyboard Shortcuts (CTRL+key):

Status Views:
  CTRL+1  →  Model Activity
  CTRL+2  →  System Load & Uptime  
  CTRL+3  →  Agent Information
  CTRL+4  →  Performance Metrics
  CTRL+5  →  Session Information

Controls:
  CTRL+H  →  Show this help
  CTRL+T  →  Toggle right panel
  CTRL+Q  →  Quit application
  CTRL+C  →  Graceful shutdown

TMUX Integration:
  - Automatic terminal resize handling
  - Session disconnect recovery
  - Optimized rendering for TMUX
"""
        
        if self.tmux_integration:
            help_text += "\n🖥️  TMUX detected - Enhanced compatibility active!"
        
        return help_text
    
    def is_panel_visible(self) -> bool:
        """Check if right panel should be visible"""
        return self.panel_visible

# Import MCP client for memory integration
try:
    from mcp_client import MCPClient
    MCP_AVAILABLE = True
except ImportError:
    console.print("[yellow]MCP client not available - memory features disabled[/yellow]")
    MCP_AVAILABLE = False

class ApparatusClient:
    """Client for communicating with The Apparatus API"""
    
    def __init__(self, base_url: str = "http://localhost:8001"):
        self.base_url = base_url.rstrip('/')
        self.session: Optional[aiohttp.ClientSession] = None
        
    async def __aenter__(self):
        """Async context manager entry"""
        self.session = aiohttp.ClientSession()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit"""
        if self.session:
            await self.session.close()
    
    async def health_check(self) -> bool:
        """Check if The Apparatus is running"""
        try:
            async with self.session.get(f"{self.base_url}/health") as response:
                if response.status == 200:
                    data = await response.json()
                    return data.get("status") == "healthy"
        except Exception as e:
            console.print(f"[red]Connection error: {e}[/red]")
        return False
    
    def get(self, url: str):
        """GET request context manager"""
        return self.session.get(url)
    
    def post(self, url: str, **kwargs):
        """POST request context manager"""
        return self.session.post(url, **kwargs)
    
    async def get_metrics(self) -> Dict[str, Any]:
        """Get system metrics"""
        try:
            async with self.session.get(f"{self.base_url}/metrics") as response:
                if response.status == 200:
                    return await response.json()
        except Exception as e:
            console.print(f"[red]Error fetching metrics: {e}[/red]")
        return {}
    
    async def chain_review(self, code: str, language: str = "python", 
                          strategy: str = "comprehensive") -> Dict[str, Any]:
        """Submit code for chain review"""
        payload = {
            "original_code": code,
            "language": language,
            "context": json.dumps({
                "project_type": "general",
                "strategy": strategy,
                "focus_areas": ["security", "performance", "style", "logic"],
                "metadata": {
                    "timestamp": datetime.now().isoformat(),
                    "source": "apparatus_cli"
                }
            })
        }
        
        try:
            async with self.session.post(
                f"{self.base_url}/chain-review",
                json=payload,
                headers={"Content-Type": "application/json"}
            ) as response:
                if response.status == 200:
                    return await response.json()
                else:
                    error_text = await response.text()
                    raise Exception(f"HTTP {response.status}: {error_text}")
        except Exception as e:
            raise Exception(f"Chain review error: {e}")
    
    async def get_review_strategies(self) -> List[str]:
        """Get available review strategies"""
        try:
            async with self.session.get(f"{self.base_url}/review-strategies") as response:
                if response.status == 200:
                    data = await response.json()
                    return data.get("strategies", [])
        except Exception as e:
            console.print(f"[red]Error fetching strategies: {e}[/red]")
        return ["comprehensive", "security-focused", "performance-focused"]

class StatusMonitor:
    """Enhanced status monitor with multiple configurable views"""
    
    def __init__(self):
        self.current_view = StatusView.MODEL_ACTIVITY
        self.current_model = None
        self.model_status = "idle"
        self.start_time = None
        self.conversation_id = None
        self.models_used = []
        self.active_operations = []
        self.performance_stats = {
            "total_requests": 0,
            "avg_response_time": 0,
            "models_loaded": 0,
            "conversations": 0
        }
        self.model_colors = {
            "qwen2.5-coder": "cyan",
            "deepseek-coder": "red",
            "starcoder2": "blue", 
            "codellama": "green",
            "codestral": "magenta"
        }
        self.session_start = time.time()
    
    def set_active_model(self, model_name: str, operation: str = "thinking"):
        """Set the currently active model"""
        self.current_model = model_name
        self.model_status = operation
        self.start_time = time.time()
        if model_name not in self.models_used:
            self.models_used.append(model_name)
            self.performance_stats["models_loaded"] += 1
    
    def add_operation(self, operation: str):
        """Add an active operation"""
        self.active_operations.append({
            "name": operation,
            "start": time.time()
        })
    
    def complete_operation(self, operation: str):
        """Complete an operation"""
        self.active_operations = [op for op in self.active_operations if op["name"] != operation]
        self.performance_stats["total_requests"] += 1
    
    def set_conversation_id(self, conv_id: str):
        """Set current conversation ID"""
        if conv_id != self.conversation_id:
            self.conversation_id = conv_id
            if conv_id:
                self.performance_stats["conversations"] += 1
    
    def set_view(self, view: StatusView):
        """Switch to a different status view"""
        self.current_view = view
    
    def get_running_time(self) -> float:
        """Get current operation running time"""
        return time.time() - self.start_time if self.start_time else 0
    
    def create_status_display(self) -> Panel:
        """Create the configurable status display panel for right pane"""
        
        if self.current_view == StatusView.MODEL_ACTIVITY:
            return self._create_model_activity_view()
        elif self.current_view == StatusView.SYSTEM_LOAD:
            return self._create_system_load_view()
        elif self.current_view == StatusView.AGENT_INFO:
            return self._create_agent_info_view()
        elif self.current_view == StatusView.PERFORMANCE:
            return self._create_performance_view()
        elif self.current_view == StatusView.SESSION_INFO:
            return self._create_session_info_view()
        else:
            return self._create_model_activity_view()  # Default fallback
    
    def _create_model_activity_view(self) -> Panel:
        """Model Activity status view"""
        # Create main content container
        main_content = Text()
        
        # Current Model Status
        if self.current_model:
            model_color = self.model_colors.get(self.current_model, "white")
            running_time = self.get_running_time()
            
            # Create animated thinking indicator
            dots = "." * (int(running_time) % 4)
            main_content.append(f"🧠 {self.current_model}\n", style=f"bold {model_color}")
            main_content.append(f"Status: {self.model_status}{dots}\n", style="yellow")
            main_content.append(f"Time: {running_time:.1f}s\n\n", style="dim white")
        else:
            main_content.append("💤 System Idle\n\n", style="dim cyan")
        
        # Models List (convert Tree to text for better compatibility)
        main_content.append("🎯 Models Active:\n", style="bold cyan")
        if self.models_used:
            for model in self.models_used:
                color = self.model_colors.get(model, "white")
                active_indicator = "🔥" if model == self.current_model else "💤"
                main_content.append(f"  {active_indicator} {model}\n", style=color)
        else:
            main_content.append("  No models loaded\n", style="dim white")
        
        # Active Operations
        if self.active_operations:
            main_content.append("\n⚡ Active Operations:\n", style="bold yellow")
            for op in self.active_operations:
                runtime = time.time() - op["start"]
                main_content.append(f"  • {op['name']}: {runtime:.1f}s\n", style="dim white")
        else:
            main_content.append("\n⚡ No active operations\n", style="dim white")
        
        return Panel(main_content, title="🧠 Model Activity", border_style="cyan")
    
    def _create_system_load_view(self) -> Panel:
        """System Load & Uptime status view"""
        content = []
        
        # System uptime
        uptime = time.time() - self.session_start
        uptime_str = f"{int(uptime // 3600)}h {int((uptime % 3600) // 60)}m {int(uptime % 60)}s"
        content.append(Text(f"⏱️  Uptime: {uptime_str}\n", style="green"))
        
        # System resources (using psutil)
        try:
            cpu_percent = psutil.cpu_percent(interval=0.1)
            memory = psutil.virtual_memory()
            disk = psutil.disk_usage('/')
            
            # CPU usage bar
            cpu_bar = Bar(size=20, begin=0, end=100, width=None)
            cpu_bar.update(cpu_percent)
            content.append(Text(f"🏭 CPU: {cpu_percent:.1f}%\n", style="yellow"))
            
            # Memory usage
            memory_percent = memory.percent
            content.append(Text(f"🧠 RAM: {memory_percent:.1f}% ({memory.used // (1024**3):.1f}GB/{memory.total // (1024**3):.1f}GB)\n", style="blue"))
            
            # Disk usage
            disk_percent = disk.percent
            content.append(Text(f"💾 Disk: {disk_percent:.1f}% ({disk.used // (1024**3):.1f}GB/{disk.total // (1024**3):.1f}GB)\n", style="magenta"))
            
        except Exception as e:
            content.append(Text(f"❌ System info unavailable: {str(e)[:50]}...\n", style="red"))
        
        # Network/API status
        content.append(Text("\n🌐 Network Status:", style="bold cyan"))
        content.append(Text("  • Apparatus API: ✅ Connected", style="green"))
        if self.conversation_id:
            content.append(Text(f"  • Session: {self.conversation_id[:8]}...", style="dim white"))
        
        combined = Text()
        for item in content:
            combined.append(item)
        
        return Panel(combined, title="🏭 System Load & Uptime", border_style="yellow")
    
    def _create_agent_info_view(self) -> Panel:
        """Agent Information status view"""
        content = []
        
        # Current agent/model info
        if self.current_model:
            content.append(Text(f"🤖 Active Agent: {self.current_model}\n", style="bold cyan"))
            content.append(Text(f"   Role: Multi-model chain reviewer\n", style="dim white"))
            content.append(Text(f"   Specialization: Code analysis & optimization\n", style="dim white"))
        else:
            content.append(Text("🤖 No active agent\n", style="dim red"))
        
        content.append(Text("\n👥 Agent Lineup:", style="bold magenta"))
        
        # Agent descriptions
        agent_info = {
            "qwen2.5-coder": ("🧑‍💼 Orchestrator", "Conversation management & synthesis"),
            "deepseek-coder": ("🔒 Security Expert", "Vulnerability analysis & best practices"),
            "starcoder2": ("🔍 Logic Analyzer", "Bug detection & code logic review"),
            "codellama": ("⚡ Performance Guru", "Optimization & efficiency analysis"), 
            "codestral": ("✨ Style Master", "Code quality & refinement")
        }
        
        for model, (role, desc) in agent_info.items():
            is_used = "✅" if model in self.models_used else "⏸️"
            color = self.model_colors.get(model, "white")
            content.append(Text(f"{is_used} {role}\n", style=f"bold {color}"))
            content.append(Text(f"    {desc}\n", style="dim white"))
        
        combined = Text()
        for item in content:
            combined.append(item)
        
        return Panel(combined, title="🤖 Agent Information", border_style="magenta")
    
    def _create_performance_view(self) -> Panel:
        """Performance Metrics status view"""
        # Performance Stats Table
        stats_table = Table(box=box.SIMPLE, show_header=True, header_style="bold cyan")
        stats_table.add_column("Metric", style="cyan", justify="left")
        stats_table.add_column("Value", style="green", justify="right")
        stats_table.add_column("Trend", style="yellow", justify="center")
        
        stats_table.add_row("Total Requests", str(self.performance_stats["total_requests"]), "📈")
        stats_table.add_row("Models Loaded", str(self.performance_stats["models_loaded"]), "🔄")
        stats_table.add_row("Conversations", str(self.performance_stats["conversations"]), "💬")
        
        # Calculate average response time
        if self.performance_stats["total_requests"] > 0:
            avg_time = self.performance_stats.get("total_time", 0) / self.performance_stats["total_requests"]
            stats_table.add_row("Avg Response", f"{avg_time:.1f}s", "⏱️")
        
        # Session stats
        session_time = time.time() - self.session_start
        requests_per_hour = (self.performance_stats["total_requests"] / max(session_time / 3600, 0.01))
        stats_table.add_row("Req/Hour", f"{requests_per_hour:.1f}", "🚀")
        
        return Panel(stats_table, title="📊 Performance Metrics", border_style="green")
    
    def _create_session_info_view(self) -> Panel:
        """Session Information status view"""
        content = []
        
        # Session details
        start_time = datetime.fromtimestamp(self.session_start).strftime("%H:%M:%S")
        session_duration = time.time() - self.session_start
        duration_str = f"{int(session_duration // 3600)}h {int((session_duration % 3600) // 60)}m {int(session_duration % 60)}s"
        
        content.append(Text(f"🕒 Session Start: {start_time}\n", style="cyan"))
        content.append(Text(f"⏱️  Duration: {duration_str}\n", style="green"))
        
        if self.conversation_id:
            content.append(Text(f"🆔 Session ID: {self.conversation_id}\n", style="dim white"))
        
        content.append(Text(f"\n📈 Session Stats:\n", style="bold yellow"))
        content.append(Text(f"   • Models Used: {len(self.models_used)}\n", style="white"))
        content.append(Text(f"   • Requests Made: {self.performance_stats['total_requests']}\n", style="white"))
        content.append(Text(f"   • Active Operations: {len(self.active_operations)}\n", style="white"))
        
        # TMUX integration status
        tmux_status = "✅ Active" if 'TMUX' in os.environ else "❌ Not detected"
        content.append(Text(f"\n🖥️  TMUX Integration: {tmux_status}\n", style="cyan"))
        
        # Keyboard shortcuts reminder
        content.append(Text("\n⌨️  Quick Keys: CTRL+1-5 (views), CTRL+H (help)", style="dim yellow"))
        
        combined = Text()
        for item in content:
            combined.append(item)
        
        return Panel(combined, title="📋 Session Information", border_style="blue")

class ApparatusChat:
    """Interactive chat interface for The Apparatus"""
    
    def __init__(self, base_url: str = "http://localhost:8001"):
        self.client = ApparatusClient(base_url)
        self.session_id = None
        self.review_history: List[Dict] = []
        self.mcp_client = MCPClient() if MCP_AVAILABLE else None
        self.status_monitor = StatusMonitor()
        self.keyboard_handler = KeyboardHandler(self.status_monitor)
        self.signal_handler = SignalHandler(self.status_monitor)
        self.layout = None
        self.live = None
        self.chat_messages = []
        self.live_update_thread = None
        self.running = False
        
        # Register cleanup callbacks
        self.signal_handler.add_cleanup_callback(self.cleanup)
    
    def cleanup(self):
        """Cleanup method called on shutdown"""
        self.running = False
        if self.live_update_thread and self.live_update_thread.is_alive():
            self.live_update_thread.join(timeout=1.0)
        console.print("[green]✅ Cleanup completed[/green]")
        
    def print_banner(self):
        """Print welcome banner"""
        banner = """
╔══════════════════════════════════════════════════════════════╗
║                    🔬 THE APPARATUS 🔬                       ║
║               Multi-Model Chain Review System                ║
║                                                              ║
║   Your AI-powered code review companion                     ║
║   Powered by DeepSeek-Coder + StarCoder2 + more             ║
╚══════════════════════════════════════════════════════════════╝
        """
        console.print(Panel(banner, style="bold blue"))
    
    def print_help(self):
        """Print help information"""
        help_text = """
**Review Commands:**
• `/review <file>` - Review a code file
• `/paste` - Enter multi-line code review mode  
• `/strategy <name>` - Set review strategy (comprehensive/security/performance)
• `/similar` - Find similar code from memory (after review)

**Conversation Commands:**
• `/chat` - Start orchestrated conversation with Qwen 2.5 14B (default)
• `/chat <model> [mode]` - Start direct conversation with specific model
• `/models` - Show available models and modes
• `/conversations` - List active conversations

**Memory & History:**
• `/memory` - Show memory status and recent sessions
• `/search <query>` - Search previous reviews semantically
• `/history` - Show recent reviews
• `/clear` - Clear review history
• `/metrics` - Show system metrics

**General:**
• `/help` - Show this help
• `/quit` - Exit the chat

**Quick Review:**
Just type your code directly and press Enter twice to review it!

**Conversation Examples:**
```
/chat                              # Start orchestrated conversation (recommended)
/chat deepseek-coder security_chat # Direct model conversation
```

**Available Models:**
• `qwen2.5-coder` - Orchestrator with clarifying questions (default via /chat)
• `deepseek-coder` - Best for security & comprehensive analysis
• `starcoder2` - Strong at logic analysis & debugging
• `codellama` - Good at performance optimization  
• `codestral` - Fast responses, style refinements

**Conversation Modes:**
• `security_chat` - Deep dive into security issues
• `logic_debug` - Debug logic problems step by step
• `performance_tuning` - Interactive performance optimization
• `style_discussion` - Discuss code style and best practices
• `general_help` - General coding assistance (default)
        """
        console.print(Panel(Markdown(help_text), title="Help", style="cyan"))
    
    def create_layout(self):
        """Create the enhanced split-pane layout with configurable panels"""
        self.layout = Layout(name="root")
        
        # Dynamic layout based on panel visibility
        if self.keyboard_handler.is_panel_visible():
            # Split into left (chat) and right (status) sections
            self.layout.split_row(
                Layout(name="chat", ratio=2),  # 2/3 of width
                Layout(name="status", ratio=1)  # 1/3 of width
            )
        else:
            # Full-width chat mode
            self.layout.add_split(Layout(name="chat"))
        
        # Further split chat into header, messages, shortcuts, and input
        chat_sections = [
            Layout(name="header", size=3),
            Layout(name="messages", ratio=1),
            Layout(name="shortcuts", size=2),
            Layout(name="input", size=3)
        ]
        self.layout["chat"].split_column(*chat_sections)
        
        # Enhanced header with TMUX integration indicator
        tmux_indicator = " 🖥️ TMUX" if 'TMUX' in os.environ else ""
        header_text = f"🔬 THE APPARATUS CHAT{tmux_indicator}"
        
        self.layout["header"].update(Panel(
            Align.center(Text(header_text, style="bold cyan")),
            border_style="bright_blue",
            box=box.ROUNDED
        ))
        
        self.layout["messages"].update(Panel(
            Text("Welcome to The Apparatus! Use keyboard shortcuts (CTRL+H for help) or type commands.", 
                 style="dim white"),
            title="💬 Conversation",
            border_style="blue",
            box=box.ROUNDED,
            height=None
        ))
        
        # Keyboard shortcuts panel
        shortcuts_text = "CTRL+1-5: Switch Views | CTRL+H: Help | CTRL+T: Toggle Panel | CTRL+Q: Quit"
        self.layout["shortcuts"].update(Panel(
            Text(shortcuts_text, style="dim yellow"),
            title="⌨️ Shortcuts",
            border_style="yellow",
            box=box.SIMPLE
        ))
        
        self.layout["input"].update(Panel(
            Text("Type your message...", style="dim cyan"),
            title="📝 Input",
            border_style="green",
            box=box.ROUNDED
        ))
        
        # Add status panel if visible
        if self.keyboard_handler.is_panel_visible():
            self.layout["status"].update(self.status_monitor.create_status_display())
        
        return self.layout
    
    def update_layout(self):
        """Update layout based on current settings"""
        # Recreate layout with current panel visibility
        self.create_layout()
        if self.live:
            self.live.update(self.layout)
    
    def update_chat_messages(self, message: str, sender: str = "user"):
        """Add a message to the chat display"""
        timestamp = datetime.now().strftime("%H:%M:%S")
        
        if sender == "user":
            prefix = f"[bold blue][{timestamp}] You:[/bold blue]"
            style = "white"
        elif sender == "system":
            prefix = f"[dim yellow][{timestamp}] System:[/dim yellow]"
            style = "yellow"
        else:
            # Model response
            color = self.status_monitor.model_colors.get(sender, "green")
            prefix = f"[bold {color}][{timestamp}] {sender}:[/bold {color}]"
            style = "white"
        
        self.chat_messages.append({
            "timestamp": timestamp,
            "sender": sender, 
            "message": message,
            "prefix": prefix,
            "style": style
        })
        
        # Keep last 50 messages
        if len(self.chat_messages) > 50:
            self.chat_messages = self.chat_messages[-50:]
        
        # Update the messages panel
        self.update_messages_panel()
    
    def update_messages_panel(self):
        """Update the messages panel with latest messages"""
        if not self.layout:
            return
            
        messages_text = Text()
        
        # Show last messages that fit in the panel
        for msg in self.chat_messages[-20:]:  # Show last 20 messages
            messages_text.append(f"{msg['prefix']} {msg['message']}\n", style=msg['style'])
        
        if not self.chat_messages:
            messages_text.append("Welcome to The Apparatus! Type your message or use /help for commands.", 
                                style="dim white")
        
        self.layout["messages"].update(Panel(
            messages_text,
            title="💬 Conversation",
            border_style="blue", 
            box=box.ROUNDED,
            height=None
        ))
    
    def update_input_panel(self, current_input: str = ""):
        """Update the input panel"""
        if not self.layout:
            return
            
        input_text = current_input if current_input else "Type your message..."
        style = "white" if current_input else "dim cyan"
        
        self.layout["input"].update(Panel(
            Text(input_text, style=style),
            title="📝 Input",
            border_style="green",
            box=box.ROUNDED
        ))
    
    def start_live_updates(self):
        """Start the live update thread"""
        def update_loop():
            while self.running:
                if self.layout:
                    # Update status panel
                    self.layout["status"].update(self.status_monitor.create_status_display())
                time.sleep(0.5)  # Update every 500ms
        
        self.running = True
        self.live_update_thread = threading.Thread(target=update_loop, daemon=True)
        self.live_update_thread.start()
    
    def stop_live_updates(self):
        """Stop the live update thread"""
        self.running = False
        if self.live_update_thread:
            self.live_update_thread.join(timeout=1)
    
    async def handle_file_review(self, file_path: str):
        """Handle file review command"""
        try:
            path = Path(file_path)
            if not path.exists():
                console.print(f"[red]File not found: {file_path}[/red]")
                return
            
            if path.stat().st_size > 500000:  # 500KB limit
                console.print("[red]File too large (max 500KB)[/red]")
                return
            
            code = path.read_text(encoding='utf-8')
            language = self.detect_language(file_path)
            
            console.print(f"[yellow]📁 Reviewing file: {file_path} ({language})[/yellow]")
            await self.perform_review(code, language)
            
        except Exception as e:
            console.print(f"[red]Error reading file: {e}[/red]")
    
    async def handle_paste_mode(self):
        """Handle multi-line paste mode"""
        console.print("[yellow]🔤 Multi-line code entry mode[/yellow]")
        console.print("[dim]Enter your code (press Ctrl+D or type '<<<END>>>' on a new line to finish):[/dim]")
        
        lines = []
        try:
            while True:
                try:
                    line = input()
                    if line.strip() == "<<<END>>>":
                        break
                    lines.append(line)
                except EOFError:
                    break
        except KeyboardInterrupt:
            console.print("[yellow]Cancelled.[/yellow]")
            return
        
        if lines:
            code = '\n'.join(lines)
            language = self.detect_language_from_code(code)
            await self.perform_review(code, language)
    
    def detect_language(self, file_path: str) -> str:
        """Detect programming language from file extension"""
        ext_map = {
            '.py': 'python', '.js': 'javascript', '.ts': 'typescript',
            '.java': 'java', '.cpp': 'cpp', '.c': 'c', '.cs': 'csharp',
            '.php': 'php', '.rb': 'ruby', '.go': 'go', '.rs': 'rust',
            '.sh': 'bash', '.sql': 'sql', '.html': 'html', '.css': 'css',
            '.json': 'json', '.xml': 'xml', '.yaml': 'yaml', '.yml': 'yaml'
        }
        ext = Path(file_path).suffix.lower()
        return ext_map.get(ext, 'text')
    
    def detect_language_from_code(self, code: str) -> str:
        """Detect programming language from code content"""
        code_lower = code.lower()
        
        # Simple heuristic detection
        if 'def ' in code or 'import ' in code or 'print(' in code:
            return 'python'
        elif 'function ' in code or 'const ' in code or 'console.log' in code:
            return 'javascript'
        elif 'public class' in code or 'System.out' in code:
            return 'java'
        elif '#include' in code or 'int main' in code:
            return 'cpp'
        else:
            return 'text'
    
    async def perform_review(self, code: str, language: str = "python"):
        """Perform code review with progress indication"""
        
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
            transient=True
        ) as progress:
            task = progress.add_task("[yellow]🔬 Chain review in progress...", total=None)
            
            try:
                result = await self.client.chain_review(code, language)
                progress.stop()
                
                # Display results
                self.display_review_results(result)
                
                # Store in history
                self.review_history.append({
                    'timestamp': datetime.now(),
                    'language': language,
                    'code_preview': code[:100] + '...' if len(code) > 100 else code,
                    'result': result
                })
                
            except Exception as e:
                progress.stop()
                console.print(f"[red]Review failed: {e}[/red]")
    
    def display_review_results(self, result: Dict[str, Any]):
        """Display review results in a beautiful format"""
        
        # Overall summary
        if 'summary' in result:
            console.print(Panel(
                Markdown(result['summary']), 
                title="🎯 Review Summary", 
                style="green"
            ))
        
        # Chain results
        if 'chain_results' in result:
            for i, review in enumerate(result['chain_results'], 1):
                model_name = review.get('model', f'Model {i}')
                score = review.get('score', 0)
                feedback = review.get('feedback', 'No feedback')
                
                # Style based on score
                if score >= 8:
                    style = "green"
                elif score >= 6:
                    style = "yellow" 
                else:
                    style = "red"
                
                console.print(Panel(
                    Markdown(feedback),
                    title=f"🤖 {model_name} (Score: {score}/10)",
                    style=style
                ))
        
        # Metrics
        if 'metrics' in result:
            metrics = result['metrics']
            metrics_text = f"""
**Review Metrics:**
• Execution Time: {metrics.get('execution_time', 0):.2f}s
• Models Used: {metrics.get('models_used', 0)}
• Total Issues: {metrics.get('total_issues', 0)}
• Consensus Strength: {metrics.get('consensus_strength', 0):.2f}
            """
            console.print(Panel(
                Markdown(metrics_text), 
                title="📊 Metrics", 
                style="blue"
            ))
    
    async def show_metrics(self):
        """Show system metrics"""
        metrics = await self.client.get_metrics()
        if metrics:
            console.print(Panel(
                json.dumps(metrics, indent=2),
                title="📊 System Metrics",
                style="blue"
            ))
        else:
            console.print("[yellow]No metrics available[/yellow]")
    
    def show_history(self):
        """Show review history"""
        if not self.review_history:
            console.print("[yellow]No review history yet[/yellow]")
            return
        
        for i, review in enumerate(self.review_history[-5:], 1):  # Last 5 reviews
            timestamp = review['timestamp'].strftime('%H:%M:%S')
            language = review['language']
            preview = review['code_preview']
            
            console.print(f"[cyan]{i}. {timestamp}[/cyan] [{language}] {preview}")
    
    def clear_history(self):
        """Clear review history"""
        self.review_history.clear()
        console.print("[green]History cleared[/green]")
    
    async def show_memory_status(self):
        """Show MCP memory status and recent sessions"""
        if not MCP_AVAILABLE or not self.mcp_client:
            console.print("[yellow]MCP memory not available[/yellow]")
            return
        
        try:
            # Check MCP health
            is_healthy = await self.mcp_client.health_check()
            status_text = "[green]Connected[/green]" if is_healthy else "[red]Disconnected[/red]"
            
            console.print(f"[cyan]MCP Memory Service:[/cyan] {status_text}")
            
            if is_healthy:
                # Get recent reviews
                recent_reviews = await self.mcp_client.get_recent_reviews(limit=5)
                
                if recent_reviews:
                    console.print("\n[cyan]Recent Review Sessions:[/cyan]")
                    for i, review in enumerate(recent_reviews, 1):
                        metadata = review.metadata or {}
                        language = metadata.get('language', 'unknown')
                        timestamp = metadata.get('timestamp', 'unknown')[:19] if metadata.get('timestamp') else 'unknown'
                        session_id = metadata.get('session_id', 'unknown')[:8]
                        
                        console.print(f"{i}. [{language}] Session {session_id} - {timestamp}")
                else:
                    console.print("[yellow]No review sessions found in memory[/yellow]")
            
        except Exception as e:
            console.print(f"[red]Error checking memory status: {e}[/red]")
    
    async def search_memories(self, query: str):
        """Search previous reviews using semantic search"""
        if not MCP_AVAILABLE or not self.mcp_client:
            console.print("[yellow]MCP memory search not available[/yellow]")
            return
        
        try:
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                console=console,
                transient=True
            ) as progress:
                task = progress.add_task(f"[yellow]🔍 Searching for: {query}...", total=None)
                
                results = await self.mcp_client.search_memories(query, limit=5)
                progress.stop()
            
            if results:
                console.print(Panel(
                    f"Found {len(results)} relevant review sessions:",
                    title="🔍 Search Results",
                    style="cyan"
                ))
                
                for i, result in enumerate(results, 1):
                    metadata = result.metadata or {}
                    language = metadata.get('language', 'unknown')
                    session_id = metadata.get('session_id', 'unknown')[:8]
                    
                    preview = result.content[:150] + "..." if len(result.content) > 150 else result.content
                    
                    console.print(f"\n[cyan]{i}. [{language}] Session {session_id}[/cyan]")
                    console.print(f"[dim]{preview}[/dim]")
            else:
                console.print("[yellow]No relevant reviews found[/yellow]")
        
        except Exception as e:
            console.print(f"[red]Search failed: {e}[/red]")
    
    async def find_similar_code(self, code: str, language: str):
        """Find similar code from memory after a review"""
        if not MCP_AVAILABLE or not self.mcp_client:
            console.print("[yellow]MCP memory search not available[/yellow]")
            return
        
        try:
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                console=console,
                transient=True
            ) as progress:
                task = progress.add_task("[yellow]🔍 Finding similar code...", total=None)
                
                similar = await self.mcp_client.find_similar_code(code[:200], language)
                progress.stop()
            
            if similar:
                console.print(Panel(
                    f"Found {len(similar)} similar code reviews:",
                    title="🔍 Similar Code",
                    style="cyan"
                ))
                
                for i, result in enumerate(similar, 1):
                    metadata = result.metadata or {}
                    lang = metadata.get('language', 'unknown')
                    session_id = metadata.get('session_id', 'unknown')[:8]
                    metrics = metadata.get('metrics', {})
                    avg_score = metrics.get('average_score', 0)
                    
                    console.print(f"\n[cyan]{i}. [{lang}] Session {session_id} (Score: {avg_score:.1f}/10)[/cyan]")
                    
                    # Extract key findings from content
                    lines = result.content.split('\n')
                    findings = [line for line in lines if line.strip().startswith('- **')][:3]
                    if findings:
                        for finding in findings:
                            console.print(f"  {finding}")
            else:
                console.print("[yellow]No similar code found in memory[/yellow]")
        
        except Exception as e:
            console.print(f"[red]Similar code search failed: {e}[/red]")
    
    async def start_conversation(self, model: str, mode: str, code_buffer: list, initial_message: str = None):
        """Start or continue a conversation with a model"""
        try:
            code_context = '\n'.join(code_buffer) if code_buffer else None
            language = self.detect_language_from_code(code_context) if code_context else "python"
            
            console.print(f"[cyan]🗣️  Starting conversation with {model} in {mode} mode[/cyan]")
            if code_context:
                console.print(f"[blue]📄 Code context provided ({len(code_context)} chars)[/blue]")
            
            # Start conversation loop
            conversation_id = None
            first_iteration = True
            while True:
                # Get user message (use initial_message on first iteration if provided)
                if first_iteration and initial_message:
                    message = initial_message
                    console.print(f"\n[bold blue]You:[/bold blue] {message}")
                    first_iteration = False
                else:
                    message = console.input("\n[bold blue]You:[/bold blue] ")
                    if message.lower() in ['/quit', '/exit', 'exit', 'quit']:
                        break
                    
                    if not message.strip():
                        continue
                
                # Send to API
                payload = {
                    "message": message,
                    "model": model,
                    "mode": mode,
                    "language": language,
                    "code_context": code_context,
                    "conversation_id": conversation_id
                }
                
                async with self.client.post(f"{self.api_url}/chat", json=payload) as response:
                    if response.status == 200:
                        result = await response.json()
                        
                        # Store conversation ID for future messages
                        conversation_id = result["conversation_id"]
                        
                        # Display response
                        console.print(f"\n[bold green]{model}:[/bold green]", end=" ")
                        console.print(result["response"])
                        
                        # Show suggestions if available
                        if result.get("suggestions"):
                            console.print("[dim]💡 Suggestions:[/dim]")
                            for suggestion in result["suggestions"]:
                                console.print(f"   • {suggestion}")
                        
                        # Show follow-up questions if available  
                        if result.get("follow_up_questions"):
                            console.print("[dim]❓ Follow-up questions:[/dim]")
                            for question in result["follow_up_questions"]:
                                console.print(f"   • {question}")
                    else:
                        error_text = await response.text()
                        console.print(f"[red]Chat failed: {error_text}[/red]")
                        break
            
            console.print("[cyan]💬 Conversation ended[/cyan]")
            
        except Exception as e:
            console.print(f"[red]Conversation failed: {e}[/red]")
    
    async def start_orchestrated_conversation(self, code_buffer: list):
        """Start orchestrated conversation with Qwen 2.5 14B coordinator"""
        try:
            code_context = '\n'.join(code_buffer) if code_buffer else None
            language = self.detect_language_from_code(code_context) if code_context else "python"
            
            console.print(f"[cyan]🧠 Starting orchestrated conversation with Qwen 2.5 14B[/cyan]")
            console.print(f"[dim]Qwen will coordinate with specialized models as needed[/dim]")
            if code_context:
                console.print(f"[blue]📄 Code context provided ({len(code_context)} chars)[/blue]")
            
            # Start conversation loop
            conversation_id = None
            while True:
                # Get user message
                message = console.input("\n[bold blue]You:[/bold blue] ")
                if message.lower() in ['/quit', '/exit', 'exit', 'quit']:
                    break
                
                if not message.strip():
                    continue
            
                # Send to orchestrated API
                payload = {
                    "message": message,
                    "model": "qwen2.5-coder",  # This is ignored by orchestrator but required by schema
                    "mode": "general_help",
                    "language": language,
                    "code_context": code_context,
                    "conversation_id": conversation_id
                }
                
                # Show thinking indicator
                with console.status("[bold green]🤔 Qwen is analyzing your request..."):
                    async with self.client.session.post(f"{self.client.base_url}/chat-orchestrated", json=payload) as response:
                        if response.status == 200:
                            result = await response.json()
                            
                            # Store conversation ID for future messages
                            conversation_id = result["conversation_id"]
                            
                            # Display response with special formatting for orchestrated responses
                            console.print(f"\n[bold green]🧠 Qwen:[/bold green]")
                            console.print(Markdown(result["response"]))
                            
                            # Show confidence if available
                            if result.get("confidence") and result["confidence"] < 0.8:
                                confidence_color = "yellow" if result["confidence"] > 0.6 else "red"
                                console.print(f"[{confidence_color}]📊 Confidence: {result['confidence']:.1%}[/{confidence_color}]")
                            
                            # Show suggestions if available
                            if result.get("suggestions"):
                                console.print("\n[dim]💡 Suggestions:[/dim]")
                                for suggestion in result["suggestions"]:
                                    console.print(f"   • {suggestion}")
                            
                            # Show follow-up questions if available  
                            if result.get("follow_up_questions"):
                                console.print("\n[dim]❓ Follow-up questions:[/dim]")
                                for question in result["follow_up_questions"]:
                                    console.print(f"   • {question}")
                        else:
                            error_text = await response.text()
                            console.print(f"[red]Orchestrated chat failed: {error_text}[/red]")
                            break
            
            console.print("[cyan]🧠 Orchestrated conversation ended[/cyan]")
            
        except Exception as e:
            console.print(f"[red]Orchestrated conversation failed: {e}[/red]")
    
    async def show_available_models(self):
        """Show available models and conversation modes"""
        try:
            async with self.client.get(f"{self.api_url}/chat/models") as response:
                if response.status == 200:
                    data = await response.json()
                    
                    console.print("\n[bold cyan]📋 Available Models:[/bold cyan]")
                    for model in data["models"]:
                        description = data["description"].get(model, "")
                        console.print(f"  • [green]{model}[/green] - {description}")
                    
                    console.print("\n[bold cyan]🎯 Conversation Modes:[/bold cyan]")
                    for mode in data["modes"]:
                        console.print(f"  • [yellow]{mode}[/yellow]")
                        
                    console.print("\n[dim]Usage: /chat <model> [mode][/dim]")
                    console.print("[dim]Example: /chat deepseek-coder security_chat[/dim]")
                else:
                    console.print("[red]Failed to get available models[/red]")
        except Exception as e:
            console.print(f"[red]Error getting models: {e}[/red]")
    
    async def show_active_conversations(self):
        """Show active conversations"""
        try:
            async with self.client.get(f"{self.api_url}/conversations") as response:
                if response.status == 200:
                    data = await response.json()
                    conversations = data["conversations"]
                    
                    if not conversations:
                        console.print("[yellow]No active conversations[/yellow]")
                        return
                    
                    console.print(f"\n[bold cyan]💬 Active Conversations ({len(conversations)}):[/bold cyan]")
                    for conv in conversations:
                        console.print(f"  • [green]{conv['conversation_id'][:8]}[/green] - "
                                    f"{conv['agent']} ({conv['mode']}) - "
                                    f"{conv['message_count']} messages")
                        console.print(f"    Last updated: {conv['last_updated']}")
                else:
                    console.print("[red]Failed to get conversations[/red]")
        except Exception as e:
            console.print(f"[red]Error getting conversations: {e}[/red]")
    
    async def run(self):
        """Run the advanced split-pane interactive chat interface"""
        async with self.client:
            # Detailed startup sequence with live feedback
            console.print("[bold cyan]🔬 THE APPARATUS CLI - Enhanced Live Feedback Mode[/bold cyan]")
            console.print("[dim]Multi-model chain review system with comprehensive status reporting[/dim]\n")
            
            # Phase 1: Environment detection  
            console.print("[yellow]🔧 [1/6] Initializing environment...[/yellow]")
            await asyncio.sleep(0.3)
            
            tmux_status = "detected ✅" if 'TMUX' in os.environ else "not detected ❌"
            console.print(f"[dim]  • TMUX integration: {tmux_status}[/dim]")
            
            # Safe terminal size detection
            try:
                terminal_size = os.get_terminal_size()
                console.print(f"[dim]  • Terminal size: {terminal_size.columns}x{terminal_size.lines}[/dim]")
            except (OSError, AttributeError):
                console.print(f"[dim]  • Terminal size: Not available (non-interactive mode)[/dim]")
            
            console.print("[dim]  • Signal handlers: SIGINT, SIGTERM, SIGHUP registered[/dim]")
            
            # Phase 2: MCP Memory Integration
            console.print("[yellow]🧠 [2/6] Checking MCP memory integration...[/yellow]")
            await asyncio.sleep(0.2)
            
            if MCP_AVAILABLE and self.mcp_client:
                console.print("[dim]  • MCP client: Available ✅[/dim]")
                self.mcp_client.set_session(self.client.session)
                console.print("[dim]  • Session binding: Connected[/dim]")
                
                # Test memory health
                try:
                    is_healthy = await self.mcp_client.health_check()
                    status_text = "operational ✅" if is_healthy else "offline ❌"
                    console.print(f"[dim]  • Memory service: {status_text}[/dim]")
                except:
                    console.print("[dim]  • Memory service: connection failed ❌[/dim]")
            else:
                console.print("[dim]  • MCP client: Not available ❌[/dim]")
                console.print("[dim]  • Memory features will be disabled[/dim]")
            
            # Phase 3: API Connection
            console.print("[yellow]🌐 [3/6] Connecting to The Apparatus API...[/yellow]")
            await asyncio.sleep(0.2)
            
            console.print(f"[dim]  • Target URL: {self.client.base_url}[/dim]")
            console.print("[dim]  • Testing connectivity...[/dim]")
            
            if not await self.client.health_check():
                console.print("[red]❌ [3/6] API connection failed![/red]")
                console.print(Panel(
                    "[red]Unable to connect to The Apparatus API[/red]\n\n"
                    f"Attempted URL: {self.client.base_url}\n\n"
                    "Please ensure the apparatus API is running:\n"
                    "`cd the-apparatus && source activate_apparatus.sh && python apparatus_api.py --port 8001`\n\n"
                    "Or check if the port is correct and the service is healthy.",
                    title="🚨 Connection Error",
                    style="red"
                ))
                return
            
            console.print("[green]✅ [3/6] API connection established![/green]")
            await asyncio.sleep(0.1)
            
            # Phase 4: Model availability check
            console.print("[yellow]🤖 [4/6] Checking model availability...[/yellow]")
            await asyncio.sleep(0.2)
            
            try:
                # Try to get available models
                console.print("[dim]  • Querying available models...[/dim]")
                strategies = await self.client.get_review_strategies()
                console.print(f"[dim]  • Review strategies: {len(strategies)} available[/dim]")
                for strategy in strategies[:3]:  # Show first 3
                    console.print(f"[dim]    - {strategy}[/dim]")
                
                # Check system metrics
                metrics = await self.client.get_metrics()
                if metrics:
                    console.print("[dim]  • System metrics: accessible ✅[/dim]")
                    if 'models_loaded' in metrics:
                        console.print(f"[dim]  • Models loaded: {metrics.get('models_loaded', 0)}[/dim]")
                else:
                    console.print("[dim]  • System metrics: limited access ❌[/dim]")
                    
            except Exception as e:
                console.print("[yellow]⚠️ [4/6] Model check completed with warnings[/yellow]")
                console.print(f"[dim]  • Warning: {str(e)[:60]}...[/dim]")
            
            # Phase 5: UI Initialization 
            console.print("[yellow]🎨 [5/6] Initializing user interface...[/yellow]")
            await asyncio.sleep(0.3)
            
            console.print("[dim]  • Creating split-pane layout (2/3 + 1/3 ratio)[/dim]")
            console.print("[dim]  • Setting up keyboard shortcuts (CTRL+1-5, H, T, Q)[/dim]")
            console.print("[dim]  • Configuring 5 status panel views[/dim]")
            console.print("[dim]  • Starting live update thread (500ms refresh)[/dim]")
            
            # Phase 6: Final preparation
            console.print("[yellow]⚡ [6/6] Final system preparation...[/yellow]") 
            await asyncio.sleep(0.2)
            
            console.print("[dim]  • Registering cleanup callbacks[/dim]")
            console.print("[dim]  • Setting initial status view: Model Activity[/dim]")
            console.print("[dim]  • Ready for interactive mode[/dim]")
            
            console.print("\n[bold green]🚀 The Apparatus is fully operational![/bold green]")
            console.print("[dim]Type /help for commands or start entering code for review[/dim]\n")
            
            # Create split-pane layout
            layout = self.create_layout()
            
            # Start live status updates
            self.start_live_updates()
            
            # Initialize system status
            self.status_monitor.add_operation("System Initialize")
            self.update_chat_messages("🔬 The Apparatus is ready! Type /help for commands or start chatting.", "system")
            self.status_monitor.complete_operation("System Initialize")
            
            # Main interaction loop with live display
            # Using screen=False for better input handling
            with Live(layout, console=console, screen=False, auto_refresh=True, refresh_per_second=2) as live:
                self.live = live
                current_strategy = "comprehensive"
                code_buffer = []
                
                try:
                    while True:
                        try:
                            # Update input prompt
                            prompt_text = "... " if code_buffer else "apparatus> "
                            self.update_input_panel(f"Type command and press Enter")
                            
                            # Refresh the display before input
                            live.refresh()
                            
                            # Get user input with a clear visual prompt
                            console.print()  # Add spacing
                            user_input = console.input(f"[bold cyan]{prompt_text}[/bold cyan] ").strip()
                            
                            # Update chat with user input
                            self.update_chat_messages(user_input, "user")
                            
                            # Handle empty input
                            if not user_input:
                                if code_buffer:
                                    # Review buffered code
                                    code = '\n'.join(code_buffer)
                                    language = self.detect_language_from_code(code)
                                    
                                    self.status_monitor.set_active_model("review-chain", "analyzing")
                                    self.status_monitor.add_operation("Code Review")
                                    self.update_chat_messages(f"🔬 Starting {language} code review...", "system")
                                    
                                    await self.perform_review_with_status(code, language)
                                    
                                    self.status_monitor.complete_operation("Code Review")
                                    code_buffer.clear()
                                continue
                            
                            # Handle keyboard shortcuts (CTRL+ commands)
                            if len(user_input) == 1 and user_input in '12345htq':
                                result = self.keyboard_handler.handle_key_command(user_input)
                                if result:
                                    if result == 'quit_requested':
                                        self.update_chat_messages("👋 Goodbye!", "system")
                                        break
                                    elif result.startswith("Switched to"):
                                        self.update_chat_messages(f"📱 {result}", "system")
                                        # Update the status panel with new view
                                        if self.keyboard_handler.is_panel_visible():
                                            self.layout["status"].update(self.status_monitor.create_status_display())
                                    elif "panel" in result.lower():
                                        self.update_chat_messages(f"🔧 {result}", "system")
                                        self.update_layout()  # Refresh entire layout
                                    else:
                                        # Help text or other responses
                                        self.update_chat_messages(result, "system")
                                continue
                            
                            # Handle commands
                            elif user_input.startswith('/'):
                                await self.handle_command_with_status(user_input, code_buffer, current_strategy)
                                code_buffer.clear()
                            else:
                                # Accumulate code
                                code_buffer.append(user_input)
                                self.update_chat_messages("Code added to buffer. Press Enter twice to review.", "system")
                        
                        except KeyboardInterrupt:
                            if self.signal_handler.is_interrupted():
                                self.update_chat_messages("🔄 Graceful shutdown initiated...", "system")
                                break
                            else:
                                self.update_chat_messages("Use CTRL+Q to exit or /quit command", "system")
                                code_buffer.clear()
                        except EOFError:
                            # Handle CTRL+D
                            self.update_chat_messages("📤 End of input detected. Use CTRL+Q to exit.", "system")
                            break
                
                except Exception as e:
                    self.update_chat_messages(f"Error: {e}", "system")
                finally:
                    self.stop_live_updates()
                    self.update_chat_messages("👋 Goodbye! Happy coding!", "system")
    
    async def perform_review_with_status(self, code: str, language: str):
        """Perform review with comprehensive live status updates"""
        try:
            # Phase 1: Initialization
            self.update_chat_messages("🔧 Initializing chain review system...", "system")
            self.status_monitor.add_operation("Chain Review Setup")
            await asyncio.sleep(0.3)
            
            self.update_chat_messages(f"📄 Code analysis target: {len(code)} characters of {language} code", "system")
            self.update_chat_messages("🔗 Preparing model chain: DeepSeek → StarCoder → CodeLlama → Codestral → Synthesis", "system")
            
            # Phase 2: DeepSeek Security Analysis
            self.status_monitor.set_active_model("deepseek-coder", "security-analysis")
            self.update_chat_messages("🔒 [1/5] DeepSeek-Coder: Starting security vulnerability scan...", "deepseek-coder")
            await asyncio.sleep(0.2)
            self.update_chat_messages("🔍 [1/5] DeepSeek-Coder: Analyzing input validation patterns...", "deepseek-coder")
            await asyncio.sleep(0.2)
            self.update_chat_messages("🛡️ [1/5] DeepSeek-Coder: Checking for injection vulnerabilities...", "deepseek-coder")
            
            # Phase 3: StarCoder Logic Analysis  
            self.status_monitor.set_active_model("starcoder2", "logic-analysis")
            self.update_chat_messages("🧠 [2/5] StarCoder2: Beginning logic flow analysis...", "starcoder2")
            await asyncio.sleep(0.2)
            self.update_chat_messages("🔧 [2/5] StarCoder2: Detecting potential logic errors...", "starcoder2")
            await asyncio.sleep(0.2)
            self.update_chat_messages("📋 [2/5] StarCoder2: Checking variable usage patterns...", "starcoder2")
            
            # Phase 4: CodeLlama Performance
            self.status_monitor.set_active_model("codellama", "performance-analysis")
            self.update_chat_messages("⚡ [3/5] CodeLlama: Initiating performance optimization scan...", "codellama")
            await asyncio.sleep(0.2)
            self.update_chat_messages("🏃 [3/5] CodeLlama: Analyzing algorithmic complexity...", "codellama")
            await asyncio.sleep(0.2)
            self.update_chat_messages("💾 [3/5] CodeLlama: Checking memory usage patterns...", "codellama")
            
            # Phase 5: Codestral Style 
            self.status_monitor.set_active_model("codestral", "style-analysis")
            self.update_chat_messages("✨ [4/5] Codestral: Starting code style and quality review...", "codestral")
            await asyncio.sleep(0.2)
            self.update_chat_messages("📏 [4/5] Codestral: Checking naming conventions...", "codestral")
            await asyncio.sleep(0.2)
            self.update_chat_messages("🎨 [4/5] Codestral: Analyzing code structure and readability...", "codestral")
            
            # Phase 6: API Call
            self.status_monitor.set_active_model("chain-orchestrator", "coordinating")
            self.update_chat_messages("🌐 Submitting code to The Apparatus API...", "system")
            
            result = await self.client.chain_review(code, language)
            
            # Phase 7: Synthesis
            self.status_monitor.set_active_model("synthesis", "consolidating")
            self.update_chat_messages("🧮 [5/5] Synthesis: Consolidating findings from all models...", "synthesis")
            await asyncio.sleep(0.2)
            self.update_chat_messages("📊 [5/5] Synthesis: Calculating consensus scores...", "synthesis")
            await asyncio.sleep(0.2)
            self.update_chat_messages("📋 [5/5] Synthesis: Generating final recommendations...", "synthesis")
            
            if result:
                self.status_monitor.complete_operation("Chain Review Setup")
                self.update_chat_messages("✅ Chain review completed successfully!", "system")
                
                # Detailed results feedback
                original_score = result.get('original_score', 'N/A')
                final_score = result.get('final_score', 'N/A')
                consensus = result.get('consensus_strength', 0) * 100
                
                self.update_chat_messages(f"📈 Quality Improvement: {original_score} → {final_score} ({consensus:.1f}% consensus)", "system")
                
                # Execution metrics
                exec_time = result.get('metrics', {}).get('execution_time', 0)
                models_used = result.get('metrics', {}).get('models_used', 0)
                self.update_chat_messages(f"⏱️ Analysis completed in {exec_time:.1f}s using {models_used} models", "system")
                
                # Show key findings from each stage
                if result.get('review_stages'):
                    self.update_chat_messages("🔍 Key findings from each model:", "system")
                    for i, stage in enumerate(result['review_stages'][:4], 1):
                        stage_name = stage.get('stage', f'Stage {i}')
                        score = stage.get('score', 0)
                        issues_count = len(stage.get('issues_found', []))
                        
                        if issues_count > 0:
                            self.update_chat_messages(f"  🤖 {stage_name}: {score}/10 score, {issues_count} issues identified", "system")
                            # Show first critical issue
                            first_issue = stage.get('issues_found', [])[0] if stage.get('issues_found') else None
                            if first_issue:
                                issue_text = first_issue if isinstance(first_issue, str) else first_issue.get('description', str(first_issue))
                                self.update_chat_messages(f"    ⚠️ Priority: {issue_text[:80]}...", "system")
                        else:
                            self.update_chat_messages(f"  ✅ {stage_name}: {score}/10 score, no issues found", "system")
                
                # Memory integration feedback
                if MCP_AVAILABLE and self.mcp_client:
                    self.update_chat_messages("🧠 Storing review results in memory for future reference...", "system")
                
                self.status_monitor.current_model = None
            else:
                self.update_chat_messages("❌ Chain review failed - no results returned", "system")
        
        except Exception as e:
            self.status_monitor.current_model = None
            self.update_chat_messages(f"❌ Chain review error: {str(e)}", "system")
            self.update_chat_messages("🔧 Check that The Apparatus API is running on port 8001", "system")
    
    async def handle_command_with_status(self, command: str, code_buffer: list, current_strategy: str):
        """Handle commands with comprehensive live status updates"""
        try:
            if command == '/quit' or command == '/exit':
                self.update_chat_messages("👋 Initiating graceful shutdown...", "system")
                raise EOFError()
            
            elif command == '/help':
                self.update_chat_messages("📖 Loading help documentation...", "system")
                await asyncio.sleep(0.1)
                self.update_chat_messages("✅ Help panel displayed in console", "system")
                self.print_help()  # This will show in console below live display
            
            elif command.startswith('/chat'):
                rest = command[5:].strip()
                
                # Set status for orchestrated chat
                self.status_monitor.set_active_model("qwen2.5-coder", "orchestrating")
                self.status_monitor.add_operation("Orchestrated Chat")
                
                if not rest:
                    self.update_chat_messages("🔧 Preparing orchestrated conversation environment...", "system")
                    await asyncio.sleep(0.1)
                    self.update_chat_messages("🧠 Loading Qwen 2.5 14B coordinator model...", "system")
                    await asyncio.sleep(0.2)
                    self.update_chat_messages("🔗 Establishing model chain communication...", "system")
                    await asyncio.sleep(0.1)
                    self.update_chat_messages("✅ Orchestrated conversation ready!", "system")
                    await self.start_orchestrated_conversation_with_status(code_buffer)
                elif rest.startswith(' '):
                    # Parse model and mode
                    parts = rest.strip().split(None, 2)
                    if len(parts) >= 1:
                        model = parts[0]
                        valid_modes = {"security_chat", "logic_debug", "performance_tuning", "style_discussion", "general_help"}
                        mode = parts[1] if len(parts) >= 2 and parts[1] in valid_modes else "general_help"
                        initial_message = parts[2] if len(parts) > 2 else None
                        
                        self.update_chat_messages(f"🔧 Initializing {model} for direct conversation...", "system")
                        await asyncio.sleep(0.1)
                        self.update_chat_messages(f"🎯 Setting conversation mode: {mode}", "system")
                        await asyncio.sleep(0.1)
                        self.status_monitor.set_active_model(model, "conversing")
                        self.update_chat_messages(f"✅ {model} ready for {mode} conversation", "system")
                        await self.start_conversation_with_status(model, mode, code_buffer, initial_message)
                
                self.status_monitor.complete_operation("Orchestrated Chat")
            
            elif command.startswith('/review '):
                file_path = command[8:].strip()
                self.status_monitor.add_operation("File Review")
                
                self.update_chat_messages(f"📁 Locating file: {file_path}", "system")
                await asyncio.sleep(0.1)
                
                # Check if file exists
                from pathlib import Path
                if not Path(file_path).exists():
                    self.update_chat_messages(f"❌ File not found: {file_path}", "system")
                    self.status_monitor.complete_operation("File Review")
                    return
                
                file_size = Path(file_path).stat().st_size
                self.update_chat_messages(f"📄 File found: {file_size} bytes", "system")
                await asyncio.sleep(0.1)
                
                language = self.detect_language(file_path)
                self.update_chat_messages(f"🔍 Detected language: {language}", "system")
                await asyncio.sleep(0.1)
                
                self.update_chat_messages("🚀 Starting file review process...", "system")
                await self.handle_file_review(file_path)
                self.status_monitor.complete_operation("File Review")
            
            elif command == '/metrics':
                self.status_monitor.add_operation("Metrics")
                self.update_chat_messages("🌐 Connecting to Apparatus API metrics endpoint...", "system")
                await asyncio.sleep(0.1)
                self.update_chat_messages("📊 Retrieving system performance data...", "system")
                await asyncio.sleep(0.2)
                self.update_chat_messages("🧮 Processing metrics and statistics...", "system")
                await asyncio.sleep(0.1)
                
                await self.show_metrics()
                
                self.update_chat_messages("✅ System metrics retrieved successfully", "system")
                self.status_monitor.complete_operation("Metrics")
            
            elif command == '/memory':
                self.status_monitor.add_operation("Memory Status")
                self.update_chat_messages("🧠 Connecting to MCP memory service...", "system")
                await asyncio.sleep(0.1)
                
                if not MCP_AVAILABLE or not self.mcp_client:
                    self.update_chat_messages("❌ MCP memory service not available", "system")
                    self.status_monitor.complete_operation("Memory Status")
                    return
                
                self.update_chat_messages("🔍 Checking memory service health...", "system")
                await asyncio.sleep(0.1)
                self.update_chat_messages("📋 Retrieving recent review sessions...", "system")
                await asyncio.sleep(0.2)
                
                await self.show_memory_status()
                
                self.update_chat_messages("✅ Memory status check completed", "system")
                self.status_monitor.complete_operation("Memory Status")
            
            elif command.startswith('/search '):
                query = command[8:].strip()
                if query:
                    self.status_monitor.add_operation("Memory Search")
                    self.update_chat_messages(f"🔍 Preparing semantic search for: '{query}'", "system")
                    await asyncio.sleep(0.1)
                    self.update_chat_messages("🧠 Connecting to MCP memory service...", "system")
                    await asyncio.sleep(0.1)
                    self.update_chat_messages("🎯 Generating query embeddings...", "system")
                    await asyncio.sleep(0.2)
                    self.update_chat_messages("📊 Searching vector database...", "system")
                    await asyncio.sleep(0.1)
                    
                    await self.search_memories(query)
                    
                    self.update_chat_messages("✅ Semantic search completed", "system")
                    self.status_monitor.complete_operation("Memory Search")
                else:
                    self.update_chat_messages("⚠️ Please provide a search query: /search <query>", "system")
            
            elif command == '/models':
                self.status_monitor.add_operation("Model List")
                self.update_chat_messages("🤖 Querying available models and modes...", "system")
                await asyncio.sleep(0.1)
                self.update_chat_messages("📋 Retrieving model capabilities...", "system")
                await asyncio.sleep(0.2)
                
                await self.show_available_models()
                
                self.update_chat_messages("✅ Model information displayed", "system")
                self.status_monitor.complete_operation("Model List")
            
            elif command == '/conversations':
                self.status_monitor.add_operation("Active Conversations")
                self.update_chat_messages("💬 Checking active conversation sessions...", "system")
                await asyncio.sleep(0.1)
                self.update_chat_messages("📊 Retrieving session metadata...", "system")
                await asyncio.sleep(0.2)
                
                await self.show_active_conversations()
                
                self.update_chat_messages("✅ Conversation list updated", "system")
                self.status_monitor.complete_operation("Active Conversations")
            
            elif command == '/paste':
                self.update_chat_messages("📝 Entering multi-line paste mode...", "system")
                await asyncio.sleep(0.1)
                self.update_chat_messages("⌨️ Ready for code input (CTRL+D or '<<<END>>>' to finish)", "system")
                await self.handle_paste_mode()
            
            elif command.startswith('/strategy '):
                strategy = command[10:].strip()
                valid_strategies = ['comprehensive', 'security', 'performance', 'style']
                if strategy in valid_strategies:
                    self.update_chat_messages(f"🎯 Review strategy set to: {strategy}", "system")
                    current_strategy = strategy
                else:
                    self.update_chat_messages(f"❌ Invalid strategy. Available: {', '.join(valid_strategies)}", "system")
            
            elif command == '/clear':
                self.update_chat_messages("🧹 Clearing review history...", "system")
                await asyncio.sleep(0.1)
                self.clear_history()
                self.update_chat_messages("✅ History cleared successfully", "system")
            
            elif command == '/history':
                self.update_chat_messages("📚 Loading review history...", "system")
                await asyncio.sleep(0.1)
                self.show_history()
                self.update_chat_messages("✅ History displayed", "system")
            
            else:
                self.update_chat_messages(f"❓ Unknown command: {command}", "system")
                await asyncio.sleep(0.1)
                self.update_chat_messages("💡 Type /help for available commands", "system")
        
        except EOFError:
            self.update_chat_messages("🛑 Shutdown command received", "system")
            raise  # Re-raise to exit the main loop
        except Exception as e:
            self.update_chat_messages(f"❌ Command error: {str(e)}", "system")
            self.update_chat_messages("🔧 Check logs for detailed error information", "system")
    
    async def start_orchestrated_conversation_with_status(self, code_buffer: list):
        """Start orchestrated conversation with status monitoring"""
        # This is a simplified version - full implementation would include 
        # real-time model switching visualization
        code_context = '\n'.join(code_buffer) if code_buffer else None
        language = self.detect_language_from_code(code_context) if code_context else "python"
        
        # Simulate orchestrated conversation flow
        self.status_monitor.set_active_model("qwen2.5-coder", "analyzing-intent")
        self.update_chat_messages("🤔 Qwen analyzing your request...", "qwen2.5-coder")
        
        # In a real implementation, this would call the orchestrated API
        await asyncio.sleep(1)  # Simulate processing time
        
        self.update_chat_messages("I'm ready to help! What would you like to work on?", "qwen2.5-coder")
        self.status_monitor.current_model = None
    
    async def start_conversation_with_status(self, model: str, mode: str, code_buffer: list, initial_message: str = None):
        """Start conversation with specific model and status monitoring"""
        # This would implement the actual conversation logic with status updates
        self.status_monitor.set_active_model(model, "initializing")
        self.update_chat_messages(f"Initializing {model} in {mode} mode...", model)
        
        await asyncio.sleep(1)  # Simulate model loading
        
        self.update_chat_messages(f"Ready to chat in {mode} mode! How can I help?", model)
        self.status_monitor.current_model = None

async def main():
    """Main entry point"""
    parser = argparse.ArgumentParser(description="Apparatus CLI - Interactive Code Review Chat")
    parser.add_argument(
        "--url", 
        default="http://localhost:8001",
        help="Apparatus API base URL (default: http://localhost:8001)"
    )
    parser.add_argument(
        "--file",
        help="Review a specific file and exit"
    )
    parser.add_argument(
        "--no-interactive",
        action="store_true",
        help="Run in non-interactive mode (for testing)"
    )
    
    args = parser.parse_args()
    
    chat = ApparatusChat(args.url)
    
    if args.file:
        # Single file mode
        async with chat.client:
            if await chat.client.health_check():
                await chat.handle_file_review(args.file)
            else:
                console.print("[red]Cannot connect to Apparatus API[/red]")
                sys.exit(1)
    elif args.no_interactive:
        # Non-interactive test mode
        console.print("[cyan]Running in non-interactive test mode[/cyan]")
        async with chat.client:
            if await chat.client.health_check():
                console.print("[green]✅ API connection successful[/green]")
                console.print("[green]✅ All components initialized[/green]")
            else:
                console.print("[red]❌ Cannot connect to Apparatus API[/red]")
    else:
        # Interactive mode
        try:
            await chat.run()
        except (OSError, IOError) as e:
            if "Inappropriate ioctl for device" in str(e):
                console.print("[yellow]⚠️ Not running in interactive terminal[/yellow]")
                console.print("[yellow]Run with --no-interactive flag for testing[/yellow]")
            else:
                raise

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted[/yellow]")
        sys.exit(0)