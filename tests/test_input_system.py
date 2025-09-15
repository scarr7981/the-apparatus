#!/usr/bin/env python3
"""
Test the actual input system to diagnose chat box issues
"""

import asyncio
import sys
import os
from rich.console import Console
from rich.live import Live
from rich.layout import Layout
from rich.panel import Panel
from rich.text import Text

console = Console()

def test_simple_input():
    """Test basic Python input"""
    print("Testing simple Python input()...")
    try:
        response = input("Enter text: ")
        print(f"You entered: {response}")
        return True
    except Exception as e:
        print(f"Error: {e}")
        return False

def test_console_input():
    """Test Rich console input"""
    print("\nTesting Rich console.input()...")
    try:
        response = console.input("[bold cyan]Enter text:[/bold cyan] ")
        console.print(f"You entered: {response}")
        return True
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")
        return False

def test_live_with_input():
    """Test input within Rich Live context"""
    print("\nTesting input in Rich Live context...")
    
    layout = Layout()
    layout.split_column(
        Layout(name="top", size=3),
        Layout(name="middle"),
        Layout(name="bottom", size=3)
    )
    
    layout["top"].update(Panel("Top Panel", style="cyan"))
    layout["middle"].update(Panel("Middle Panel", style="green"))
    layout["bottom"].update(Panel("Input Area", style="yellow"))
    
    try:
        with Live(layout, console=console, screen=False, refresh_per_second=2) as live:
            # Method 1: Direct input (usually problematic)
            print("\n  Method 1: Direct input() in Live...")
            try:
                text = input("  Enter text (direct): ")
                print(f"  Got: {text}")
            except Exception as e:
                print(f"  ❌ Failed: {e}")
            
            # Method 2: Console print + input (my fix attempt)
            print("\n  Method 2: Console print + input()...")
            try:
                console.print("  [cyan]Enter text (console):[/cyan] ", end="")
                text = input()
                console.print(f"  Got: {text}")
            except Exception as e:
                console.print(f"  ❌ Failed: {e}")
        
        return True
    except Exception as e:
        print(f"Live context error: {e}")
        return False

if __name__ == "__main__":
    print("=" * 50)
    print("APPARATUS CLI INPUT SYSTEM DIAGNOSTIC")
    print("=" * 50)
    
    # Test 1: Simple input
    result1 = test_simple_input()
    
    # Test 2: Console input
    result2 = test_console_input()
    
    # Test 3: Live with input
    result3 = test_live_with_input()
    
    print("\n" + "=" * 50)
    print("RESULTS:")
    print(f"  Simple input: {'✅ PASS' if result1 else '❌ FAIL'}")
    print(f"  Console input: {'✅ PASS' if result2 else '❌ FAIL'}")
    print(f"  Live input: {'✅ PASS' if result3 else '❌ FAIL'}")
    print("=" * 50)