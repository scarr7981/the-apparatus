#!/usr/bin/env python3
"""
Test the fixed CLI to verify chat box works
"""

import subprocess
import time
import sys

def test_cli_interaction():
    """Test CLI with automated input"""
    print("🔧 Testing fixed Apparatus CLI...")
    print("=" * 50)
    
    # Prepare test commands
    test_commands = [
        "/help",      # Test help command
        "/quit"       # Exit cleanly
    ]
    
    # Create input string
    input_data = "\n".join(test_commands)
    
    # Run the CLI with test input
    try:
        process = subprocess.Popen(
            [sys.executable, "apparatus_cli.py"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )
        
        # Send commands and get output
        stdout, stderr = process.communicate(input=input_data, timeout=10)
        
        # Check results
        print("STDOUT Output:")
        print("-" * 40)
        print(stdout[:2000])  # First 2000 chars
        
        if stderr:
            print("\nSTDERR Output:")
            print("-" * 40)
            print(stderr[:1000])
        
        # Check if key functionality worked
        success_indicators = [
            "The Apparatus is ready",
            "apparatus>",
            "/help"
        ]
        
        results = []
        for indicator in success_indicators:
            found = indicator in stdout or indicator in stderr
            results.append(found)
            print(f"\n✓ '{indicator}': {'✅ Found' if found else '❌ Not found'}")
        
        return all(results)
        
    except subprocess.TimeoutExpired:
        print("❌ CLI timed out - possible input blocking issue")
        return False
    except Exception as e:
        print(f"❌ Error running CLI: {e}")
        return False

if __name__ == "__main__":
    print("APPARATUS CLI CHAT BOX TEST")
    print("=" * 50)
    
    # First activate venv
    print("Activating virtual environment...")
    subprocess.run(["bash", "-c", "source venv/bin/activate"], capture_output=True)
    
    # Test the CLI
    success = test_cli_interaction()
    
    print("\n" + "=" * 50)
    if success:
        print("✅ CLI CHAT BOX TEST PASSED")
    else:
        print("❌ CLI CHAT BOX TEST FAILED")
        print("\nIssues detected:")
        print("- Chat box may not be accepting input properly")
        print("- Screen mode might be interfering with input")
        print("- Consider using alternative input method")