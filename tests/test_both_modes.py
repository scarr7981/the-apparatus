#!/usr/bin/env python3
"""
Test script for both Review and Conversation modes in The Apparatus
"""

import asyncio
import aiohttp
import json
import time
from typing import Dict, Any

class ApparatusTestSuite:
    def __init__(self, api_url: str = "http://localhost:8001"):
        self.api_url = api_url
        self.test_results = []
        
    async def test_health_check(self):
        """Test basic health check"""
        print("🔍 Testing health check...")
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(f"{self.api_url}/health") as response:
                    if response.status == 200:
                        data = await response.json()
                        print(f"✅ Health check passed: {data}")
                        return True
                    else:
                        print(f"❌ Health check failed: {response.status}")
                        return False
        except Exception as e:
            print(f"❌ Health check error: {e}")
            return False
    
    async def test_review_mode(self):
        """Test structured review mode"""
        print("\n📋 Testing Review Mode...")
        
        test_code = '''
def login(username, password):
    if password == "admin123":  # Hardcoded password
        return True
    return False

def process_data(data):
    result = eval(data)  # Security vulnerability
    return result
'''
        
        payload = {
            "original_code": test_code,
            "language": "python", 
            "context": "Test code for security review",
            "max_iterations": 2
        }
        
        try:
            async with aiohttp.ClientSession() as session:
                print("📨 Sending review request...")
                start_time = time.time()
                
                async with session.post(f"{self.api_url}/chain-review", json=payload) as response:
                    if response.status == 200:
                        result = await response.json()
                        duration = time.time() - start_time
                        
                        print(f"✅ Review completed in {duration:.1f}s")
                        print(f"🎯 Original score: {result['original_score']}")
                        print(f"🎯 Final score: {result['final_score']}")
                        print(f"🔄 Iterations: {result['iterations_performed']}")
                        print(f"📊 Consensus: {result['consensus_score']:.2f}")
                        
                        # Show some issues found
                        if result.get('review_stages'):
                            print("\n📝 Issues found:")
                            for stage in result['review_stages']:
                                if stage.get('issues_found'):
                                    for issue in stage['issues_found'][:2]:  # Show first 2
                                        print(f"   • {issue.get('description', issue)}")
                        
                        return True
                    else:
                        error = await response.text()
                        print(f"❌ Review failed: {response.status} - {error}")
                        return False
                        
        except Exception as e:
            print(f"❌ Review error: {e}")
            return False
    
    async def test_conversation_mode(self):
        """Test conversational mode"""
        print("\n💬 Testing Conversation Mode...")
        
        try:
            async with aiohttp.ClientSession() as session:
                # First, get available models
                print("📋 Getting available models...")
                async with session.get(f"{self.api_url}/chat/models") as response:
                    if response.status == 200:
                        models_data = await response.json()
                        print(f"✅ Available models: {models_data['models']}")
                        print(f"✅ Available modes: {models_data['modes']}")
                    else:
                        print(f"❌ Failed to get models: {response.status}")
                        return False
                
                # Test conversation with DeepSeek about security
                conversation_payload = {
                    "message": "Can you help me understand what makes this code insecure?",
                    "model": "deepseek-coder",
                    "mode": "security_chat",
                    "language": "python",
                    "code_context": '''def login(username, password):
    if password == "admin123":
        return True
    return False'''
                }
                
                print("🗣️  Starting security conversation with DeepSeek...")
                async with session.post(f"{self.api_url}/chat", json=conversation_payload) as response:
                    if response.status == 200:
                        result = await response.json()
                        conversation_id = result["conversation_id"]
                        
                        print(f"✅ Conversation started: {conversation_id[:8]}...")
                        print(f"🤖 Model response (first 200 chars):")
                        print(f"   {result['response'][:200]}...")
                        
                        # Continue conversation
                        followup_payload = {
                            "message": "What would be a better approach?",
                            "model": "deepseek-coder",
                            "mode": "security_chat", 
                            "language": "python",
                            "conversation_id": conversation_id
                        }
                        
                        print("\n🔄 Continuing conversation...")
                        async with session.post(f"{self.api_url}/chat", json=followup_payload) as response2:
                            if response2.status == 200:
                                result2 = await response2.json()
                                print(f"✅ Follow-up response (first 200 chars):")
                                print(f"   {result2['response'][:200]}...")
                                return True
                            else:
                                print(f"❌ Follow-up failed: {response2.status}")
                                return False
                    else:
                        error = await response.text()
                        print(f"❌ Conversation failed: {response.status} - {error}")
                        return False
                        
        except Exception as e:
            print(f"❌ Conversation error: {e}")
            return False
    
    async def test_memory_integration(self):
        """Test MCP memory integration"""
        print("\n🧠 Testing Memory Integration...")
        
        try:
            async with aiohttp.ClientSession() as session:
                # Check MCP status
                async with session.get(f"{self.api_url}/mcp/status") as response:
                    if response.status == 200:
                        status = await response.json()
                        print(f"✅ MCP Status: {status['status']}")
                        
                        if status['mcp_connected']:
                            # Test memory search
                            async with session.get(f"{self.api_url}/reviews/search?query=security&limit=3") as search_response:
                                if search_response.status == 200:
                                    search_results = await search_response.json()
                                    print(f"✅ Memory search found {search_results['total_count']} reviews")
                                    return True
                                else:
                                    print(f"❌ Memory search failed: {search_response.status}")
                                    return False
                        else:
                            print("⚠️  MCP not connected - memory features disabled")
                            return True  # Not a failure, just not available
                    else:
                        print(f"❌ MCP status check failed: {response.status}")
                        return False
                        
        except Exception as e:
            print(f"❌ Memory integration error: {e}")
            return False
    
    async def run_all_tests(self):
        """Run complete test suite"""
        print("🧪 Running Apparatus Test Suite")
        print("=" * 50)
        
        tests = [
            ("Health Check", self.test_health_check),
            ("Review Mode", self.test_review_mode),
            ("Conversation Mode", self.test_conversation_mode),
            ("Memory Integration", self.test_memory_integration)
        ]
        
        results = {}
        for test_name, test_func in tests:
            try:
                result = await test_func()
                results[test_name] = result
            except Exception as e:
                print(f"❌ {test_name} crashed: {e}")
                results[test_name] = False
        
        # Summary
        print("\n" + "=" * 50)
        print("📊 Test Results Summary:")
        passed = 0
        total = len(results)
        
        for test_name, result in results.items():
            status = "✅ PASS" if result else "❌ FAIL"
            print(f"   {test_name}: {status}")
            if result:
                passed += 1
        
        print(f"\n🎯 Overall: {passed}/{total} tests passed")
        
        if passed == total:
            print("🎉 All tests passed! Both modes are working correctly.")
        else:
            print("⚠️  Some tests failed. Check the output above.")
        
        return passed == total

async def main():
    """Run the test suite"""
    import sys
    
    api_url = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8001"
    
    print(f"🎯 Testing Apparatus at {api_url}")
    
    tester = ApparatusTestSuite(api_url)
    success = await tester.run_all_tests()
    
    sys.exit(0 if success else 1)

if __name__ == "__main__":
    asyncio.run(main())