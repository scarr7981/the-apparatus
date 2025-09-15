#!/usr/bin/env python3
"""
The Apparatus CLI - Simple, Traditional Terminal Interface
=========================================================
A straightforward command-line interface for The Apparatus code review system.
No fancy split-panes or live updates - just a clean, working terminal experience.
"""

import asyncio
import aiohttp
import sys
import os
import argparse
from typing import Optional, List, Dict, Any
from datetime import datetime
from pathlib import Path
from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.markdown import Markdown
from rich.table import Table
from rich import print as rprint

# Initialize console
console = Console()

# Try to import MCP client
try:
    from mcp_client import MCPClient
    MCP_AVAILABLE = True
except ImportError:
    MCP_AVAILABLE = False

class SimpleApparatusClient:
    """Simplified client for The Apparatus API"""
    
    def __init__(self, base_url: str = "http://localhost:8001"):
        self.base_url = base_url.rstrip('/')
        self.session: Optional[aiohttp.ClientSession] = None
    
    async def __aenter__(self):
        self.session = aiohttp.ClientSession()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self.session:
            await self.session.close()
    
    async def health_check(self) -> bool:
        """Check if API is healthy"""
        try:
            async with self.session.get(f"{self.base_url}/health") as response:
                return response.status == 200
        except:
            return False
    
    async def chain_review(self, code: str, language: str = "python", strategy: str = "comprehensive") -> Dict[str, Any]:
        """Submit code for chain review"""
        payload = {
            "original_code": code,
            "language": language,
            "max_iterations": 3,
            "consensus_threshold": 0.8
        }
        
        try:
            async with self.session.post(
                f"{self.base_url}/chain-review",
                json=payload,
                timeout=aiohttp.ClientTimeout(total=120)
            ) as response:
                if response.status == 200:
                    return await response.json()
                else:
                    error_text = await response.text()
                    console.print(f"[red]API returned status {response.status}: {error_text[:200]}[/red]")
        except Exception as e:
            console.print(f"[red]Review error: {e}[/red]")
        return {}
    
    async def chat_with_model(self, message: str) -> str:
        """Chat with DeepSeek-Coder conversational mode"""
        payload = {
            "message": message,
            "language": "python",  # Default language  
            "model": "deepseek-coder",  # Use DeepSeek instead of Qwen
            "mode": "general_help"
        }
        
        try:
            async with self.session.post(
                f"{self.base_url}/chat",
                json=payload,
                timeout=aiohttp.ClientTimeout(total=60)
            ) as response:
                if response.status == 200:
                    result = await response.json()
                    return result.get("response", "No response from Qwen")
                else:
                    error_text = await response.text()
                    return f"Chat error (status {response.status}): {error_text[:200]}"
        except Exception as e:
            return f"Chat connection error: {e}"

class SimpleApparatusChat:
    """Simple, traditional CLI for The Apparatus"""
    
    def __init__(self, api_url: str = "http://localhost:8001"):
        self.client = SimpleApparatusClient(api_url)
        self.mcp_client = MCPClient() if MCP_AVAILABLE else None
        self.review_history = []
        self.current_strategy = "comprehensive"
    
    def print_banner(self):
        """Print welcome banner"""
        console.print("\n[bold cyan]═══════════════════════════════════════════════════════════[/bold cyan]")
        console.print("[bold cyan]           🔬 THE APPARATUS - Code Review System[/bold cyan]")
        console.print("[bold cyan]═══════════════════════════════════════════════════════════[/bold cyan]")
        console.print("[dim]Multi-model chain review: DeepSeek → StarCoder → CodeLlama → Codestral[/dim]")
        console.print(f"[dim]MCP Memory: {'✅ Connected' if MCP_AVAILABLE else '❌ Not available'}[/dim]")
        console.print("[yellow]Type /help for commands or paste code for review[/yellow]\n")
    
    def print_help(self):
        """Print help information"""
        help_text = """
[bold cyan]Available Commands:[/bold cyan]

[bold]Conversation:[/bold]
  Just type normally      - Chat with Qwen (default mode)
  /chat <message>        - Direct chat mode
  
[bold]Code Review:[/bold]
  /review <file>         - Review a code file
  /code <code>           - Review code snippet directly
  /paste                 - Enter multi-line code mode (end with <<<END>>>)
  /strategy <type>       - Set strategy (comprehensive/security/performance/style)
  
[bold]Memory & History:[/bold]
  /history               - Show recent reviews
  /search <query>        - Search previous reviews
  /clear                 - Clear review history
  
[bold]System:[/bold]
  /status                - Show system status
  /help                  - Show this help
  /quit or /exit         - Exit the CLI
  
[bold]Usage:[/bold]
  - Default: Type anything and chat with Qwen
  - Code Review: Use /code or /review commands
  - Ctrl+C twice to exit
        """
        console.print(help_text)
    
    async def review_code(self, code: str, language: str = None):
        """Review code with progress updates"""
        if not code.strip():
            console.print("[yellow]No code to review[/yellow]")
            return
        
        # Auto-detect language if not provided
        if not language:
            language = self.detect_language(code)
        
        console.print(f"\n[cyan]━━━ Starting {language} Code Review ━━━[/cyan]")
        console.print(f"[dim]Strategy: {self.current_strategy} | Code size: {len(code)} chars[/dim]")
        
        # Show progress
        with console.status("[yellow]Submitting to The Apparatus...[/yellow]") as status:
            result = await self.client.chain_review(code, language, self.current_strategy)
        
        if result:
            # Display results
            console.print("\n[green]✅ Review Complete![/green]\n")
            
            # Score improvement
            if 'original_score' in result and 'final_score' in result:
                orig = result['original_score']
                final = result['final_score']
                console.print(f"[bold]Score Improvement:[/bold] {orig} → {final} (+{final-orig})")
            
            # Consensus
            if 'consensus_strength' in result:
                consensus = result['consensus_strength'] * 100
                console.print(f"[bold]Model Consensus:[/bold] {consensus:.1f}%")
            
            # Execution time
            if 'metrics' in result:
                exec_time = result['metrics'].get('execution_time', 0)
                console.print(f"[bold]Analysis Time:[/bold] {exec_time:.1f}s\n")
            
            # Issues found
            if 'review_stages' in result:
                console.print("[bold cyan]Key Findings:[/bold cyan]")
                for stage in result['review_stages']:
                    model = stage.get('stage', 'Unknown')
                    score = stage.get('score', 0)
                    issues = stage.get('issues_found', [])
                    
                    if issues:
                        console.print(f"\n[bold]{model}[/bold] (Score: {score}/10)")
                        for i, issue in enumerate(issues[:3], 1):
                            if isinstance(issue, dict):
                                desc = issue.get('description', str(issue))
                            else:
                                desc = str(issue)
                            console.print(f"  {i}. {desc[:100]}...")
            
            # Store in history
            self.review_history.append({
                'timestamp': datetime.now(),
                'code': code[:200],
                'language': language,
                'score': result.get('final_score', 0)
            })
            
            # Store in MCP if available
            if MCP_AVAILABLE and self.mcp_client:
                await self.store_in_memory(code, language, result)
        else:
            console.print("[red]❌ Review failed - check API connection[/red]")
    
    async def store_in_memory(self, code: str, language: str, result: Dict[str, Any]):
        """Store review in MCP memory"""
        try:
            async with self.mcp_client:
                await self.mcp_client.store_memory(
                    content=f"Code review: {language}\nScore: {result.get('final_score', 0)}\nCode: {code[:500]}",
                    tags=["review", f"lang-{language}", f"score-{result.get('final_score', 0)}"],
                    memory_type="code_review"
                )
        except:
            pass  # Silently fail if memory storage doesn't work
    
    def detect_language(self, code: str) -> str:
        """Simple language detection"""
        if 'def ' in code or 'import ' in code or 'class ' in code:
            return 'python'
        elif 'function' in code or 'const ' in code or '=>' in code:
            return 'javascript'
        elif '#include' in code or 'int main' in code:
            return 'cpp'
        elif 'package ' in code or 'public class' in code:
            return 'java'
        elif 'fn ' in code or 'let mut' in code:
            return 'rust'
        elif 'func ' in code or 'package main' in code:
            return 'go'
        return 'python'  # Default
    
    async def review_file(self, filepath: str):
        """Review a file"""
        path = Path(filepath)
        if not path.exists():
            console.print(f"[red]File not found: {filepath}[/red]")
            return
        
        try:
            code = path.read_text()
            language = path.suffix[1:] if path.suffix else 'python'
            console.print(f"[cyan]Reviewing file: {filepath}[/cyan]")
            await self.review_code(code, language)
        except Exception as e:
            console.print(f"[red]Error reading file: {e}[/red]")
    
    def show_history(self):
        """Show review history"""
        if not self.review_history:
            console.print("[yellow]No review history[/yellow]")
            return
        
        table = Table(title="Review History")
        table.add_column("Time", style="cyan")
        table.add_column("Language", style="green")
        table.add_column("Score", style="yellow")
        table.add_column("Preview", style="dim")
        
        for review in self.review_history[-10:]:
            table.add_row(
                review['timestamp'].strftime("%H:%M:%S"),
                review['language'],
                str(review['score']),
                review['code'][:50] + "..."
            )
        
        console.print(table)
    
    async def show_status(self):
        """Show system status"""
        console.print("\n[bold cyan]System Status[/bold cyan]")
        
        # API Status
        api_health = await self.client.health_check()
        console.print(f"API Connection: {'✅ Connected' if api_health else '❌ Disconnected'}")
        
        # MCP Status
        if MCP_AVAILABLE and self.mcp_client:
            try:
                async with self.mcp_client:
                    mcp_health = await self.mcp_client.health_check()
                    console.print(f"MCP Memory: {'✅ Connected' if mcp_health else '❌ Disconnected'}")
            except:
                console.print("MCP Memory: ❌ Error")
        else:
            console.print("MCP Memory: ❌ Not available")
        
        # Current settings
        console.print(f"Review Strategy: {self.current_strategy}")
        console.print(f"Reviews in History: {len(self.review_history)}")
    
    async def run(self):
        """Main interaction loop - simple and traditional"""
        async with self.client:
            self.print_banner()
            
            # Check API connection
            if not await self.client.health_check():
                console.print("[red]⚠️  Cannot connect to The Apparatus API at http://localhost:8001[/red]")
                console.print("[yellow]Start the API with: python apparatus_api.py --port 8001[/yellow]")
            
            ctrl_c_count = 0
            
            while True:
                try:
                    prompt = "apparatus> "
                    
                    # Get input directly - no fancy stuff
                    user_input = input(prompt)
                    
                    # Reset Ctrl+C counter on successful input
                    ctrl_c_count = 0
                    
                    # Handle commands
                    if user_input.startswith('/'):
                        cmd = user_input.lower().split()
                        
                        if cmd[0] in ['/quit', '/exit']:
                            console.print("[cyan]Goodbye! 👋[/cyan]")
                            break
                        
                        elif cmd[0] == '/help':
                            self.print_help()
                        
                        elif cmd[0] == '/status':
                            await self.show_status()
                        
                        elif cmd[0] == '/history':
                            self.show_history()
                        
                        elif cmd[0] == '/clear':
                            self.review_history.clear()
                            console.print("[green]History cleared[/green]")
                        
                        elif cmd[0] == '/strategy' and len(cmd) > 1:
                            strategies = ['comprehensive', 'security', 'performance', 'style']
                            if cmd[1] in strategies:
                                self.current_strategy = cmd[1]
                                console.print(f"[green]Strategy set to: {self.current_strategy}[/green]")
                            else:
                                console.print(f"[yellow]Available strategies: {', '.join(strategies)}[/yellow]")
                        
                        elif cmd[0] == '/review' and len(cmd) > 1:
                            filepath = ' '.join(cmd[1:])
                            await self.review_file(filepath)
                        
                        elif cmd[0] == '/code' and len(cmd) > 1:
                            code_snippet = ' '.join(cmd[1:])
                            await self.review_code(code_snippet)
                        
                        elif cmd[0] == '/chat' and len(cmd) > 1:
                            message = ' '.join(cmd[1:])
                            response = await self.client.chat_with_model(message)
                            console.print(f"[green]DeepSeek:[/green] {response}")
                        
                        elif cmd[0] == '/paste':
                            console.print("[cyan]Paste your code below. End with <<<END>>> on a new line:[/cyan]")
                            paste_buffer = []
                            while True:
                                line = input()
                                if line.strip() == '<<<END>>>':
                                    break
                                paste_buffer.append(line)
                            
                            if paste_buffer:
                                code = '\n'.join(paste_buffer)
                                await self.review_code(code)
                        
                        elif cmd[0] == '/search' and len(cmd) > 1:
                            query = ' '.join(cmd[1:])
                            console.print(f"[yellow]Search not yet implemented: {query}[/yellow]")
                        
                        else:
                            console.print(f"[red]Unknown command: {cmd[0]}[/red]")
                            console.print("[yellow]Type /help for available commands[/yellow]")
                    
                    # Default: Chat with Qwen (not code review)
                    elif user_input.strip():
                        response = await self.client.chat_with_model(user_input)
                        console.print(f"[green]DeepSeek:[/green] {response}")
                    
                    # Empty line - just continue
                    else:
                        continue
                
                except KeyboardInterrupt:
                    ctrl_c_count += 1
                    if ctrl_c_count == 1:
                        console.print("\n[yellow]Use /quit to exit or press Ctrl+C again to force quit[/yellow]")
                    else:
                        console.print("\n[cyan]Force quitting... Goodbye! 👋[/cyan]")
                        break
                
                except EOFError:
                    console.print("\n[cyan]Goodbye! 👋[/cyan]")
                    break
                
                except Exception as e:
                    console.print(f"[red]Error: {e}[/red]")

async def main():
    """Main entry point"""
    parser = argparse.ArgumentParser(description="The Apparatus CLI - Simple Terminal Interface")
    parser.add_argument(
        "--url", 
        default="http://localhost:8001",
        help="Apparatus API URL (default: http://localhost:8001)"
    )
    parser.add_argument(
        "--file",
        help="Review a specific file and exit"
    )
    
    args = parser.parse_args()
    
    chat = SimpleApparatusChat(args.url)
    
    if args.file:
        # Single file mode
        async with chat.client:
            await chat.review_file(args.file)
    else:
        # Interactive mode
        await chat.run()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nGoodbye!")
    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)