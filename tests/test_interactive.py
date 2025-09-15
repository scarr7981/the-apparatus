#!/usr/bin/env python3
"""
Test The Apparatus CLI interactively to debug chat box issues
"""

import asyncio
import sys
import os

# Add current directory to path
sys.path.insert(0, os.path.dirname(__file__))

async def test_cli():
    """Test CLI components step by step"""
    from apparatus_cli import ApparatusChat
    
    print("🔧 Testing The Apparatus CLI components...")
    
    # Create chat instance
    chat = ApparatusChat("http://localhost:8001")
    
    # Test 1: Basic initialization
    print("\n1. Testing initialization...")
    print(f"   MCP Available: {chat.mcp_client is not None}")
    print(f"   Status Monitor: {chat.status_monitor is not None}")
    print(f"   Layout: {chat.layout}")
    
    # Test 2: Create layout
    print("\n2. Testing layout creation...")
    try:
        layout = chat.create_layout()
        print(f"   Layout created: {layout is not None}")
        print(f"   Layout type: {type(layout)}")
    except Exception as e:
        print(f"   ❌ Layout error: {e}")
    
    # Test 3: Test input handling
    print("\n3. Testing input mechanism...")
    try:
        # Test the update functions
        chat.update_chat_messages("Test message", "system")
        print("   ✅ Chat message update works")
        
        chat.update_input_panel("Test input panel")
        print("   ✅ Input panel update works")
        
        chat.update_messages_panel()
        print("   ✅ Messages panel update works")
    except Exception as e:
        print(f"   ❌ Update error: {e}")
    
    # Test 4: Check API connectivity
    print("\n4. Testing API connectivity...")
    async with chat.client:
        health = await chat.client.health_check()
        print(f"   API Health: {'✅ Connected' if health else '❌ Not connected'}")
    
    print("\n✅ Component testing complete!")

if __name__ == "__main__":
    asyncio.run(test_cli())