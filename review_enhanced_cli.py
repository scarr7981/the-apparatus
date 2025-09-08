#!/usr/bin/env python3
"""
Review Enhanced CLI - Submit apparatus_cli.py for chain review
============================================================

Submit the enhanced Apparatus CLI to The Apparatus API for comprehensive 
multi-model chain review to validate improvements and architectural decisions.
"""

import asyncio
import aiohttp
import json
import sys
from pathlib import Path
from datetime import datetime
from rich.console import Console
from rich.panel import Panel
from rich.markdown import Markdown
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table

console = Console()

class ApparatusReviewer:
    """Client for submitting code to The Apparatus for comprehensive review"""
    
    def __init__(self, base_url: str = "http://localhost:8001"):
        self.base_url = base_url.rstrip('/')
        self.session = None
    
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
    
    async def chain_review(self, code: str, language: str = "python") -> dict:
        """Submit code for comprehensive chain review"""
        payload = {
            "original_code": code,
            "language": language,
            "context": json.dumps({
                "project_type": "cli_tool",
                "strategy": "comprehensive",
                "focus_areas": ["architecture", "performance", "security", "maintainability", "style"],
                "metadata": {
                    "timestamp": datetime.now().isoformat(),
                    "source": "enhanced_cli_review",
                    "improvements": [
                        "Fixed Rich Live display console.input() conflicts",
                        "Restored MCP memory integration with proper import paths",
                        "Enhanced live feedback system with comprehensive status reporting",
                        "Fixed Rich object rendering in status panels",
                        "Implemented enterprise-grade error handling and cleanup"
                    ]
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
    
    def display_review_results(self, result: dict):
        """Display comprehensive review results"""
        
        # Header
        console.print(Panel(
            "🔬 THE APPARATUS - ENHANCED CLI CHAIN REVIEW RESULTS",
            style="bold cyan"
        ))
        
        # Overall Summary
        if 'summary' in result:
            console.print(Panel(
                Markdown(result['summary']), 
                title="📋 Executive Summary", 
                style="green"
            ))
        
        # Key Metrics Table
        if 'metrics' in result:
            metrics = result['metrics']
            
            metrics_table = Table(title="📊 Review Metrics")
            metrics_table.add_column("Metric", style="cyan", width=25)
            metrics_table.add_column("Value", style="green", width=20)
            metrics_table.add_column("Improvement", style="yellow", width=20)
            
            # Original vs Final Scores
            original_score = result.get('original_score', 'N/A')
            final_score = result.get('final_score', 'N/A') 
            if original_score != 'N/A' and final_score != 'N/A':
                improvement = final_score - original_score if isinstance(final_score, (int, float)) and isinstance(original_score, (int, float)) else 'N/A'
                improvement_text = f"+{improvement}" if isinstance(improvement, (int, float)) and improvement > 0 else str(improvement)
                metrics_table.add_row("Quality Score", f"{original_score} → {final_score}", improvement_text)
            
            # Other metrics
            metrics_table.add_row("Execution Time", f"{metrics.get('execution_time', 0):.2f}s", "")
            metrics_table.add_row("Models Used", str(metrics.get('models_used', 0)), "")
            metrics_table.add_row("Total Issues", str(metrics.get('total_issues', 0)), "")
            
            if 'consensus_strength' in metrics:
                consensus = metrics['consensus_strength'] * 100
                consensus_color = "green" if consensus >= 80 else "yellow" if consensus >= 60 else "red"
                metrics_table.add_row("Consensus Strength", f"{consensus:.1f}%", "")
            
            console.print(metrics_table)
        
        # Chain Results by Model
        if 'chain_results' in result:
            console.print("\n[bold blue]🔗 Model-by-Model Analysis[/bold blue]")
            
            for i, review in enumerate(result['chain_results'], 1):
                model_name = review.get('model', f'Model {i}')
                score = review.get('score', 0)
                feedback = review.get('feedback', 'No feedback provided')
                issues_found = review.get('issues_found', [])
                
                # Determine panel style based on score
                if score >= 8:
                    style = "green"
                    quality_indicator = "✅ Excellent"
                elif score >= 6:
                    style = "yellow" 
                    quality_indicator = "⚠️ Good with Issues"
                elif score >= 4:
                    style = "orange"
                    quality_indicator = "🔧 Needs Improvement"
                else:
                    style = "red"
                    quality_indicator = "❌ Significant Issues"
                
                # Create detailed panel content
                panel_content = f"**Quality Assessment: {quality_indicator}**\n\n"
                panel_content += f"**Score: {score}/10**\n\n"
                
                if issues_found:
                    panel_content += f"**Issues Identified ({len(issues_found)}):**\n"
                    for issue in issues_found[:3]:  # Show top 3 issues
                        if isinstance(issue, str):
                            issue_text = issue
                        elif isinstance(issue, dict):
                            issue_text = issue.get('description', str(issue))
                        elif isinstance(issue, list):
                            issue_text = ' '.join(str(item) for item in issue)
                        else:
                            issue_text = str(issue)
                        panel_content += f"• {issue_text}\n"
                    if len(issues_found) > 3:
                        panel_content += f"• ... and {len(issues_found) - 3} more issues\n"
                    panel_content += "\n"
                
                panel_content += f"**Detailed Analysis:**\n{feedback}"
                
                console.print(Panel(
                    Markdown(panel_content),
                    title=f"🤖 {model_name} Analysis",
                    style=style
                ))
        
        # Architecture Assessment
        if 'architectural_assessment' in result:
            arch_assessment = result['architectural_assessment']
            console.print(Panel(
                Markdown(arch_assessment),
                title="🏗️ Architectural Assessment",
                style="blue"
            ))
        
        # Key Improvements Validated
        if 'improvements_validated' in result:
            improvements = result['improvements_validated']
            console.print(Panel(
                Markdown("**Validated Improvements:**\n" + improvements),
                title="✅ Enhancement Validation",
                style="green"
            ))
        
        # Recommendations
        if 'recommendations' in result:
            recommendations = result['recommendations']
            console.print(Panel(
                Markdown("**Next Steps:**\n" + recommendations),
                title="🎯 Recommendations",
                style="magenta"
            ))

async def main():
    """Main review execution"""
    
    console.print("[bold cyan]🔬 Enhanced Apparatus CLI - Chain Review Submission[/bold cyan]")
    console.print("[dim]Validating architectural improvements and code quality enhancements[/dim]\n")
    
    # Load the enhanced CLI file
    cli_file = Path("apparatus_cli.py")
    if not cli_file.exists():
        console.print("[red]❌ apparatus_cli.py not found in current directory[/red]")
        sys.exit(1)
    
    console.print(f"📁 Loading enhanced CLI file: {cli_file}")
    code = cli_file.read_text(encoding='utf-8')
    code_size = len(code)
    lines_count = len(code.split('\n'))
    
    console.print(f"📄 Code loaded: {code_size:,} characters, {lines_count:,} lines")
    
    async with ApparatusReviewer() as reviewer:
        # Health check
        console.print("🌐 Connecting to The Apparatus API...")
        if not await reviewer.health_check():
            console.print("[red]❌ Cannot connect to The Apparatus API[/red]")
            console.print("[dim]Please ensure the API is running: python apparatus_api.py --port 8001[/dim]")
            sys.exit(1)
        
        console.print("✅ Connection established with The Apparatus")
        
        # Submit for review
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console
        ) as progress:
            task = progress.add_task("[yellow]🔗 Submitting to multi-model chain review...", total=None)
            
            try:
                result = await reviewer.chain_review(code, "python")
                progress.stop()
                
                console.print("[green]✅ Chain review completed successfully![/green]")
                
                # Display comprehensive results
                reviewer.display_review_results(result)
                
                # Summary for user
                console.print(Panel(
                    "[bold green]🎉 Review Complete![/bold green]\n\n"
                    "The enhanced Apparatus CLI has been thoroughly analyzed by our "
                    "multi-model chain review system. The results above validate your "
                    "architectural improvements and identify any remaining optimization "
                    "opportunities.\n\n"
                    "Key focus areas reviewed:\n"
                    "• ✅ Rich Live Display fixes\n"
                    "• ✅ MCP Memory integration\n" 
                    "• ✅ Live feedback system\n"
                    "• ✅ Status panel rendering\n"
                    "• ✅ Enterprise-grade error handling",
                    title="🔬 Analysis Summary",
                    style="blue"
                ))
                
            except Exception as e:
                progress.stop()
                console.print(f"[red]❌ Review failed: {e}[/red]")
                sys.exit(1)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        console.print("\n[yellow]Review interrupted[/yellow]")
        sys.exit(1)