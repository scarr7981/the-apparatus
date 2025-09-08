#!/usr/bin/env python3
"""
Simple test of the fixed input system
"""
import asyncio
from apparatus_cli import ApparatusChat

async def test_basic_functionality():
    """Test basic functionality without live display"""
    chat = ApparatusChat("http://localhost:8001")
    
    print("🔧 Testing basic functionality...")
    
    # Test simple input
    user_input = input("Enter test command: ").strip()
    print(f"You entered: {user_input}")
    
    # Test status monitor
    print("\n📊 Testing status monitor...")
    chat.status_monitor.set_active_model("deepseek-coder", "testing")
    chat.status_monitor.add_operation("Test Operation")
    
    panel = chat.status_monitor.create_status_display()
    print(f"Status panel created successfully: {type(panel)}")
    
    print("✅ Basic functionality test passed!")

if __name__ == "__main__":
    asyncio.run(test_basic_functionality())