"""
MCP Memory Client for The Apparatus
==================================

Provides a unified interface for all Apparatus components to store and retrieve
memories from the MCP (Model Context Protocol) memory service.

Key Features:
- Async HTTP client for MCP API calls
- Type-safe memory storage and retrieval
- Semantic search capabilities
- Review session memory management
- Code review context preservation
"""

import asyncio
import aiohttp
import json
from typing import Optional, List, Dict, Any, Union
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
import logging
import hashlib
import uuid

logger = logging.getLogger(__name__)

@dataclass
class Memory:
    """Represents a memory stored in MCP"""
    content: str
    content_hash: str
    tags: List[str]
    memory_type: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None
    created_at: Optional[float] = None
    updated_at: Optional[float] = None
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Memory':
        """Create Memory from MCP API response"""
        return cls(
            content=data['content'],
            content_hash=data['content_hash'],
            tags=data.get('tags', []),
            memory_type=data.get('memory_type'),
            metadata=data.get('metadata', {}),
            created_at=data.get('created_at'),
            updated_at=data.get('updated_at')
        )

@dataclass
class ReviewMemory:
    """Specialized memory for code review sessions"""
    session_id: str
    code: str
    language: str
    review_results: List[Dict[str, Any]]
    metrics: Dict[str, Any]
    strategy: str = "comprehensive"
    timestamp: Optional[datetime] = None
    
    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.now(timezone.utc)
    
    def to_memory(self) -> Dict[str, Any]:
        """Convert to MCP memory format"""
        content = f"""# Code Review Session: {self.session_id}

## Code ({self.language})
```{self.language}
{self.code[:1000]}{'...' if len(self.code) > 1000 else ''}
```

## Review Strategy
{self.strategy}

## Results Summary
- Models Used: {len(self.review_results)}
- Total Issues: {self.metrics.get('total_issues', 0)}
- Average Score: {self.metrics.get('average_score', 0):.1f}
- Execution Time: {self.metrics.get('execution_time', 0):.2f}s

## Key Findings
{self._format_findings()}
"""
        
        return {
            "content": content,
            "tags": [
                "review-session",
                f"language-{self.language.lower()}",
                f"strategy-{self.strategy}",
                f"session-{self.session_id}"
            ],
            "memory_type": "code_review",
            "metadata": {
                "session_id": self.session_id,
                "language": self.language,
                "strategy": self.strategy,
                "code_length": len(self.code),
                "models_count": len(self.review_results),
                "timestamp": self.timestamp.isoformat(),
                "metrics": self.metrics
            }
        }
    
    def _format_findings(self) -> str:
        """Format key findings from review results"""
        findings = []
        for i, result in enumerate(self.review_results, 1):
            model = result.get('model', f'Model {i}')
            score = result.get('score', 0)
            issues = len(result.get('issues_found', []))
            findings.append(f"- **{model}** (Score: {score}/10) - {issues} issues found")
        return "\n".join(findings) if findings else "No specific findings recorded"

class MCPClient:
    """Async client for MCP Memory Service"""
    
    def __init__(self, base_url: str = "http://localhost:8000"):
        self.base_url = base_url.rstrip('/')
        self.session: Optional[aiohttp.ClientSession] = None
        self._session_owner = False
    
    async def __aenter__(self):
        """Async context manager entry"""
        if self.session is None:
            self.session = aiohttp.ClientSession()
            self._session_owner = True
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit"""
        if self._session_owner and self.session:
            await self.session.close()
            self.session = None
            self._session_owner = False
    
    def set_session(self, session: aiohttp.ClientSession):
        """Set external aiohttp session"""
        self.session = session
        self._session_owner = False
    
    async def health_check(self) -> bool:
        """Check if MCP service is healthy"""
        try:
            async with self.session.get(f"{self.base_url}/api/health") as response:
                if response.status == 200:
                    data = await response.json()
                    return data.get("status") == "healthy"
        except Exception as e:
            logger.error(f"MCP health check failed: {e}")
        return False
    
    async def store_memory(self, content: str, tags: List[str] = None, 
                          memory_type: str = None, metadata: Dict[str, Any] = None) -> bool:
        """Store a memory in MCP"""
        payload = {
            "content": content,
            "tags": tags or [],
            "memory_type": memory_type,
            "metadata": metadata or {}
        }
        
        try:
            async with self.session.post(
                f"{self.base_url}/api/memories",
                json=payload,
                headers={"Content-Type": "application/json"}
            ) as response:
                if response.status in [200, 201]:
                    result = await response.json()
                    logger.info(f"Memory stored successfully: {result.get('content_hash', 'unknown')[:8]}")
                    return True
                else:
                    error_text = await response.text()
                    logger.error(f"Failed to store memory: HTTP {response.status} - {error_text}")
        except Exception as e:
            logger.error(f"Error storing memory: {e}")
        return False
    
    async def retrieve_memories(self, tags: List[str] = None, 
                               memory_type: str = None, limit: int = 50) -> List[Memory]:
        """Retrieve memories from MCP"""
        params = {}
        if tags:
            params['tags'] = ','.join(tags)
        if memory_type:
            params['memory_type'] = memory_type
        if limit:
            params['limit'] = limit
        
        try:
            async with self.session.get(
                f"{self.base_url}/api/memories",
                params=params
            ) as response:
                if response.status == 200:
                    data = await response.json()
                    memories = [Memory.from_dict(mem) for mem in data.get('memories', [])]
                    logger.info(f"Retrieved {len(memories)} memories")
                    return memories
                else:
                    logger.error(f"Failed to retrieve memories: HTTP {response.status}")
        except Exception as e:
            logger.error(f"Error retrieving memories: {e}")
        return []
    
    async def search_memories(self, query: str, limit: int = 10) -> List[Memory]:
        """Semantic search for memories"""
        try:
            async with self.session.get(
                f"{self.base_url}/api/memories/search",
                params={"query": query, "limit": limit}
            ) as response:
                if response.status == 200:
                    data = await response.json()
                    memories = [Memory.from_dict(mem) for mem in data.get('memories', [])]
                    logger.info(f"Search returned {len(memories)} results for: {query[:50]}")
                    return memories
                else:
                    logger.error(f"Search failed: HTTP {response.status}")
        except Exception as e:
            logger.error(f"Error searching memories: {e}")
        return []
    
    async def store_review_session(self, review_memory: ReviewMemory) -> bool:
        """Store a code review session"""
        memory_data = review_memory.to_memory()
        return await self.store_memory(
            content=memory_data["content"],
            tags=memory_data["tags"],
            memory_type=memory_data["memory_type"],
            metadata=memory_data["metadata"]
        )
    
    async def get_recent_reviews(self, language: str = None, 
                                strategy: str = None, limit: int = 10) -> List[Memory]:
        """Get recent code review sessions"""
        tags = ["review-session"]
        if language:
            tags.append(f"language-{language.lower()}")
        if strategy:
            tags.append(f"strategy-{strategy}")
        
        return await self.retrieve_memories(
            tags=tags,
            memory_type="code_review",
            limit=limit
        )
    
    async def find_similar_code(self, code_snippet: str, language: str = None) -> List[Memory]:
        """Find similar code reviews using semantic search"""
        query = f"{language} code: {code_snippet[:200]}" if language else code_snippet[:200]
        return await self.search_memories(query, limit=5)
    
    async def store_model_insight(self, model_name: str, insight: str, 
                                 code_context: str = None, metadata: Dict[str, Any] = None) -> bool:
        """Store insights from specific models"""
        content = f"# Model Insight: {model_name}\n\n{insight}"
        if code_context:
            content += f"\n\n## Code Context\n```\n{code_context[:500]}\n```"
        
        tags = ["model-insight", f"model-{model_name.lower()}"]
        
        return await self.store_memory(
            content=content,
            tags=tags,
            memory_type="model_insight",
            metadata=metadata or {"model": model_name}
        )
    
    async def get_model_history(self, model_name: str, limit: int = 20) -> List[Memory]:
        """Get historical insights from a specific model"""
        return await self.retrieve_memories(
            tags=[f"model-{model_name.lower()}"],
            memory_type="model_insight",
            limit=limit
        )

# Convenience function for quick MCP operations
async def quick_store(content: str, tags: List[str] = None, **kwargs) -> bool:
    """Quick memory storage without managing client lifecycle"""
    async with MCPClient() as client:
        return await client.store_memory(content, tags, **kwargs)

async def quick_search(query: str, limit: int = 10) -> List[Memory]:
    """Quick memory search without managing client lifecycle"""
    async with MCPClient() as client:
        return await client.search_memories(query, limit)

# Example usage patterns
if __name__ == "__main__":
    async def demo():
        async with MCPClient() as client:
            # Store a review session
            review = ReviewMemory(
                session_id="test-123",
                code="def hello(): print('hello')",
                language="python",
                review_results=[{"model": "deepseek", "score": 8, "issues_found": []}],
                metrics={"execution_time": 2.5, "total_issues": 0}
            )
            
            await client.store_review_session(review)
            
            # Search for similar code
            similar = await client.find_similar_code("print hello", "python")
            for mem in similar:
                print(f"Found: {mem.content[:100]}...")
    
    asyncio.run(demo())