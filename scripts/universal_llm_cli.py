#!/usr/bin/env python3
"""
Universal LLM CLI - Compatible with Claude Code, local models, and major LLM providers
Designed to work seamlessly with your RTX 3090 chain review system
"""

import asyncio
import click
import json
import os
import sys
import subprocess
import requests
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, Any, List
import yaml

class LLMProvider:
    """Base class for LLM providers"""
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.name = config.get('name', 'unknown')
    
    async def chat(self, message: str, context: Optional[str] = None) -> str:
        raise NotImplementedError
    
    async def code_review(self, code: str, language: str = "python") -> Dict[str, Any]:
        raise NotImplementedError

class ClaudeProvider(LLMProvider):
    """Claude Code integration via subprocess"""
    
    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.claude_path = config.get('claude_path', 'claude')
    
    async def chat(self, message: str, context: Optional[str] = None) -> str:
        """Use Claude Code CLI for general chat"""
        try:
            cmd = [self.claude_path, 'chat']
            if context:
                cmd.extend(['--context', context])
            cmd.append(message)
            
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            if result.returncode == 0:
                return result.stdout.strip()
            else:
                return f"Claude Error: {result.stderr}"
        except subprocess.TimeoutExpired:
            return "Claude request timed out"
        except Exception as e:
            return f"Claude integration error: {e}"
    
    async def code_review(self, code: str, language: str = "python") -> Dict[str, Any]:
        """Use Claude for code review (fallback for non-chain review)"""
        prompt = f"""
        Please review this {language} code for:
        1. Security issues
        2. Logic problems
        3. Performance concerns
        4. Style improvements
        
        Code:
        ```{language}
        {code}
        ```
        
        Provide a structured response with issues and suggestions.
        """
        
        review_text = await self.chat(prompt)
        
        return {
            "provider": "claude",
            "review_text": review_text,
            "structured": False,
            "execution_time": "N/A"
        }

class ChainReviewProvider(LLMProvider):
    """Your RTX 3090 GPU Chain Review System"""
    
    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.base_url = config.get('base_url', 'http://localhost:8000')
        self.timeout = config.get('timeout', 300)
    
    async def chat(self, message: str, context: Optional[str] = None) -> str:
        """Use DeepSeek for general chat via chain review API"""
        try:
            # Use the preloaded DeepSeek model for chat
            response = requests.post(
                f"{self.base_url}/chat-with-deepseek",
                json={"message": message, "context": context},
                timeout=30
            )
            if response.status_code == 200:
                return response.json()["response"]
            else:
                return f"Chain Review Chat Error: {response.text}"
        except Exception as e:
            return f"Chain Review integration error: {e}"
    
    async def code_review(self, code: str, language: str = "python") -> Dict[str, Any]:
        """Full GPU-optimized chain review"""
        try:
            review_request = {
                "original_code": code,
                "language": language,
                "max_iterations": 2,
                "consensus_threshold": 0.8,
                "stop_on_score": 9
            }
            
            response = requests.post(
                f"{self.base_url}/chain-review",
                json=review_request,
                timeout=self.timeout
            )
            
            if response.status_code == 200:
                return response.json()
            else:
                return {
                    "error": f"Chain review failed: {response.text}",
                    "provider": "chain-review-gpu"
                }
                
        except Exception as e:
            return {
                "error": f"Chain review error: {e}",
                "provider": "chain-review-gpu"
            }

class OpenAIProvider(LLMProvider):
    """OpenAI GPT integration"""
    
    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.api_key = config.get('api_key') or os.getenv('OPENAI_API_KEY')
        self.model = config.get('model', 'gpt-4')
        self.base_url = config.get('base_url', 'https://api.openai.com/v1')
    
    async def chat(self, message: str, context: Optional[str] = None) -> str:
        """OpenAI chat completion"""
        try:
            import openai
            openai.api_key = self.api_key
            openai.base_url = self.base_url
            
            messages = []
            if context:
                messages.append({"role": "system", "content": context})
            messages.append({"role": "user", "content": message})
            
            response = openai.chat.completions.create(
                model=self.model,
                messages=messages,
                max_tokens=2000
            )
            
            return response.choices[0].message.content
            
        except Exception as e:
            return f"OpenAI error: {e}"
    
    async def code_review(self, code: str, language: str = "python") -> Dict[str, Any]:
        """OpenAI code review"""
        prompt = f"Review this {language} code for security, logic, performance, and style issues:\n\n{code}"
        review_text = await self.chat(prompt)
        
        return {
            "provider": "openai",
            "model": self.model,
            "review_text": review_text,
            "structured": False
        }

class UniversalLLMCLI:
    """Universal CLI that works with all your LLM providers"""
    
    def __init__(self, config_path: Optional[str] = None):
        self.config_path = config_path or os.path.expanduser("~/.universal-llm-config.yaml")
        self.config = self.load_config()
        self.providers = self.initialize_providers()
        self.default_provider = self.config.get('default_provider', 'claude')
    
    def load_config(self) -> Dict[str, Any]:
        """Load configuration from YAML file"""
        if os.path.exists(self.config_path):
            with open(self.config_path, 'r') as f:
                return yaml.safe_load(f)
        else:
            # Create default config
            default_config = {
                'default_provider': 'claude',
                'providers': {
                    'claude': {
                        'name': 'Claude Code',
                        'type': 'claude',
                        'claude_path': 'claude'
                    },
                    'chain-review': {
                        'name': 'RTX 3090 Chain Review',
                        'type': 'chain_review',
                        'base_url': 'http://localhost:8001',
                        'timeout': 300
                    },
                    'openai': {
                        'name': 'OpenAI GPT',
                        'type': 'openai',
                        'model': 'gpt-4',
                        'api_key': '${OPENAI_API_KEY}'
                    }
                }
            }
            
            # Create config file
            os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
            with open(self.config_path, 'w') as f:
                yaml.dump(default_config, f, default_flow_style=False)
            
            return default_config
    
    def initialize_providers(self) -> Dict[str, LLMProvider]:
        """Initialize all configured providers"""
        providers = {}
        
        for name, provider_config in self.config.get('providers', {}).items():
            provider_type = provider_config.get('type')
            
            if provider_type == 'claude':
                providers[name] = ClaudeProvider(provider_config)
            elif provider_type == 'chain_review':
                providers[name] = ChainReviewProvider(provider_config)
            elif provider_type == 'openai':
                providers[name] = OpenAIProvider(provider_config)
            else:
                print(f"Warning: Unknown provider type '{provider_type}' for {name}")
        
        return providers
    
    def get_provider(self, name: Optional[str] = None) -> LLMProvider:
        """Get a provider by name or default"""
        provider_name = name or self.default_provider
        
        if provider_name not in self.providers:
            raise ValueError(f"Provider '{provider_name}' not found. Available: {list(self.providers.keys())}")
        
        return self.providers[provider_name]
    
    def list_providers(self) -> Dict[str, str]:
        """List all available providers"""
        return {name: provider.config.get('name', name) for name, provider in self.providers.items()}

# CLI Interface
@click.group()
@click.option('--config', '-c', help='Configuration file path')
@click.pass_context
def cli(ctx, config):
    """Universal LLM CLI - Work with Claude Code, local models, and more"""
    ctx.ensure_object(dict)
    ctx.obj['cli'] = UniversalLLMCLI(config)

@cli.command()
@click.pass_context
def providers(ctx):
    """List all available LLM providers"""
    cli_instance = ctx.obj['cli']
    providers_list = cli_instance.list_providers()
    
    click.echo("Available LLM Providers:")
    click.echo("=" * 40)
    for name, description in providers_list.items():
        default_marker = " (default)" if name == cli_instance.default_provider else ""
        click.echo(f"  {name}: {description}{default_marker}")

@cli.command()
@click.argument('message')
@click.option('--provider', '-p', help='LLM provider to use')
@click.option('--context', help='Additional context for the conversation')
@click.pass_context
def chat(ctx, message, provider, context):
    """Chat with an LLM provider"""
    cli_instance = ctx.obj['cli']
    
    try:
        llm_provider = cli_instance.get_provider(provider)
        click.echo(f"Using {llm_provider.name}...")
        
        # Run async chat
        response = asyncio.run(llm_provider.chat(message, context))
        click.echo("\n" + "="*60)
        click.echo(response)
        click.echo("="*60)
        
    except Exception as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)

@cli.command()
@click.argument('file_path')
@click.option('--provider', '-p', help='LLM provider to use')
@click.option('--language', '-l', help='Programming language')
@click.option('--output', '-o', help='Output file for results')
@click.pass_context
def review(ctx, file_path, provider, language, output):
    """Perform code review on a file"""
    cli_instance = ctx.obj['cli']
    
    try:
        # Read the code file
        with open(file_path, 'r') as f:
            code = f.read()
        
        # Detect language if not specified
        if not language:
            language = Path(file_path).suffix[1:] or 'text'
        
        # Determine best provider for code review
        if not provider:
            if 'chain-review' in cli_instance.providers:
                provider = 'chain-review'  # Use GPU chain review if available
            else:
                provider = cli_instance.default_provider
        
        llm_provider = cli_instance.get_provider(provider)
        click.echo(f"Reviewing {file_path} with {llm_provider.name}...")
        
        # Perform code review
        review_result = asyncio.run(llm_provider.code_review(code, language))
        
        # Format and display results
        if output:
            with open(output, 'w') as f:
                json.dump(review_result, f, indent=2)
            click.echo(f"Review results saved to {output}")
        else:
            click.echo("\n" + "="*80)
            click.echo(f"CODE REVIEW RESULTS - {provider}")
            click.echo("="*80)
            
            if 'error' in review_result:
                click.echo(f"Error: {review_result['error']}")
            elif review_result.get('structured'):
                # Structured response from chain review
                click.echo(f"Final Score: {review_result.get('final_score', 'N/A')}/10")
                click.echo(f"Improvement: {review_result.get('improvement_percentage', 0):.1f}%")
                click.echo(f"Issues Fixed: {review_result.get('total_issues_fixed', 0)}")
                click.echo(f"Execution Time: {review_result.get('execution_summary', {}).get('total_time', 'N/A')}s")
                
                if 'review_stages' in review_result:
                    click.echo("\nReview Stages:")
                    for stage in review_result['review_stages']:
                        click.echo(f"  {stage['stage']}: {stage['score']}/10 ({stage['issues_count']} issues)")
            else:
                # Text response
                click.echo(review_result.get('review_text', str(review_result)))
            
            click.echo("="*80)
        
    except FileNotFoundError:
        click.echo(f"Error: File '{file_path}' not found", err=True)
        sys.exit(1)
    except Exception as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)

@cli.command()
@click.pass_context
def status(ctx):
    """Check status of all LLM providers"""
    cli_instance = ctx.obj['cli']
    
    click.echo("LLM Provider Status:")
    click.echo("=" * 50)
    
    for name, provider in cli_instance.providers.items():
        try:
            if hasattr(provider, 'base_url') and provider.base_url:
                # Check if service is running
                if name == 'chain-review':
                    # For chain review, check the docs endpoint
                    response = requests.get(f"{provider.base_url}/docs", timeout=5)
                else:
                    response = requests.get(f"{provider.base_url}/health", timeout=5)
                
                if response.status_code == 200:
                    status = "✅ Online"
                    if name == 'chain-review':
                        # Add chain review specific info
                        status += " | Ready for multi-model review"
                else:
                    status = "❌ Offline"
            else:
                status = "🔗 External (not monitored)"
            
            click.echo(f"  {name}: {status}")
            
        except Exception as e:
            click.echo(f"  {name}: ❌ Error - {e}")

@cli.command()
@click.argument('directory', type=click.Path(exists=True))
@click.option('--provider', '-p', help='LLM provider to use')
@click.option('--pattern', default='*.py', help='File pattern to match')
@click.option('--output-dir', help='Directory to save review results')
@click.pass_context
def batch_review(ctx, directory, provider, pattern, output_dir):
    """Perform batch code review on multiple files"""
    cli_instance = ctx.obj['cli']
    
    from glob import glob
    import os
    
    # Find matching files
    files = glob(os.path.join(directory, '**', pattern), recursive=True)
    
    if not files:
        click.echo(f"No files matching '{pattern}' found in {directory}")
        return
    
    # Prepare output directory
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)
    
    click.echo(f"Found {len(files)} files to review")
    
    # Use chain review for batch processing if available
    if not provider and 'chain-review' in cli_instance.providers:
        provider = 'chain-review'
    
    with click.progressbar(files, label='Reviewing files') as files_progress:
        for file_path in files_progress:
            try:
                # Generate output filename
                if output_dir:
                    rel_path = os.path.relpath(file_path, directory)
                    output_file = os.path.join(output_dir, f"{rel_path}.review.json")
                    os.makedirs(os.path.dirname(output_file), exist_ok=True)
                else:
                    output_file = None
                
                # Perform review (reuse existing review command logic)
                ctx.invoke(review, file_path=file_path, provider=provider, output=output_file)
                
            except Exception as e:
                click.echo(f"Error reviewing {file_path}: {e}")

if __name__ == '__main__':
    cli()