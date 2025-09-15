"""
Conversational Mode for The Apparatus
Enables interactive dialogue with individual models about code issues
"""

from fastapi import HTTPException
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any, Union
from enum import Enum
from dataclasses import dataclass, field
from datetime import datetime
import asyncio
import json
import uuid
import logging
import requests
import re

logger = logging.getLogger(__name__)

class ConversationMode(str, Enum):
    """Different conversation modes available"""
    SECURITY_CHAT = "security_chat"      # Deep dive into security issues
    LOGIC_DEBUG = "logic_debug"          # Debug logic problems step by step
    PERFORMANCE_TUNING = "performance_tuning"  # Optimize performance interactively
    STYLE_DISCUSSION = "style_discussion"      # Discuss code style and best practices
    GENERAL_HELP = "general_help"        # General coding assistance

class ConversationRequest(BaseModel):
    """Request for starting or continuing a conversation"""
    message: str = Field(..., min_length=1, max_length=10000)
    code_context: Optional[str] = Field(None, max_length=50000)
    language: str = Field(..., min_length=1, max_length=50)
    conversation_id: Optional[str] = Field(None)
    mode: ConversationMode = Field(default=ConversationMode.GENERAL_HELP)
    model: str = Field(..., min_length=1, max_length=50)  # deepseek, starcoder, etc.
    previous_review_id: Optional[str] = Field(None)  # Link to a previous review
    
class ConversationResponse(BaseModel):
    """Response from conversational mode"""
    response: str
    conversation_id: str
    model_used: str
    mode: ConversationMode
    suggestions: Optional[List[str]] = None
    code_examples: Optional[List[Dict[str, str]]] = None
    follow_up_questions: Optional[List[str]] = None
    confidence: float = Field(ge=0.0, le=1.0)
    timestamp: datetime

@dataclass
class ConversationHistory:
    """Tracks conversation history for context"""
    conversation_id: str
    messages: List[Dict[str, Any]] = field(default_factory=list)
    code_context: Optional[str] = None
    language: str = ""
    mode: ConversationMode = ConversationMode.GENERAL_HELP
    model: str = ""
    created_at: datetime = field(default_factory=datetime.utcnow)
    last_updated: datetime = field(default_factory=datetime.utcnow)

class ConversationalAgent:
    """Base class for conversational model agents"""
    
    def __init__(self, model_name: str, api_url: str = "http://localhost:11434"):
        self.model_name = model_name
        self.api_url = api_url
        self.conversations: Dict[str, ConversationHistory] = {}
        
    async def start_conversation(self, request: ConversationRequest) -> ConversationResponse:
        """Start a new conversation"""
        conversation_id = request.conversation_id or str(uuid.uuid4())
        
        # Create new conversation history
        history = ConversationHistory(
            conversation_id=conversation_id,
            code_context=request.code_context,
            language=request.language,
            mode=request.mode,
            model=request.model
        )
        
        # Add initial message
        history.messages.append({
            "role": "user",
            "content": request.message,
            "timestamp": datetime.utcnow().isoformat()
        })
        
        # Get response from model
        response_text = await self._get_model_response(request, history)
        
        # Add model response to history
        history.messages.append({
            "role": "assistant", 
            "content": response_text,
            "timestamp": datetime.utcnow().isoformat()
        })
        
        # Store conversation
        self.conversations[conversation_id] = history
        
        return ConversationResponse(
            response=response_text,
            conversation_id=conversation_id,
            model_used=self.model_name,
            mode=request.mode,
            confidence=0.8,  # TODO: Calculate actual confidence
            timestamp=datetime.utcnow()
        )
    
    async def continue_conversation(self, request: ConversationRequest) -> ConversationResponse:
        """Continue an existing conversation"""
        if not request.conversation_id or request.conversation_id not in self.conversations:
            raise HTTPException(status_code=404, detail="Conversation not found")
            
        history = self.conversations[request.conversation_id]
        
        # Add user message
        history.messages.append({
            "role": "user",
            "content": request.message, 
            "timestamp": datetime.utcnow().isoformat()
        })
        
        # Get response from model
        response_text = await self._get_model_response(request, history)
        
        # Add model response
        history.messages.append({
            "role": "assistant",
            "content": response_text,
            "timestamp": datetime.utcnow().isoformat()
        })
        
        history.last_updated = datetime.utcnow()
        
        return ConversationResponse(
            response=response_text,
            conversation_id=request.conversation_id,
            model_used=self.model_name,
            mode=request.mode,
            confidence=0.8,
            timestamp=datetime.utcnow()
        )
    
    async def _get_model_response(self, request: ConversationRequest, history: ConversationHistory) -> str:
        """Get response from the specific model"""
        # Build context-aware prompt
        system_prompt = self._build_system_prompt(request.mode, request.language)
        conversation_context = self._build_conversation_context(history)
        
        # Prepare the prompt
        full_prompt = f"{system_prompt}\n\n{conversation_context}\n\nUser: {request.message}\n\nAssistant:"
        
        try:
            # Make request to Ollama
            payload = {
                "model": self.model_name,
                "prompt": full_prompt,
                "stream": False,
                "options": {
                    "temperature": 0.7,
                    "top_p": 0.9,
                    "max_tokens": 2000
                }
            }
            
            response = requests.post(f"{self.api_url}/api/generate", json=payload, timeout=60)
            
            if response.status_code != 200:
                logger.error(f"Ollama API error: {response.status_code} - {response.text}")
                raise HTTPException(status_code=500, detail="Model API error")
                
            result = response.json()
            if "response" not in result:
                raise HTTPException(status_code=500, detail="Invalid model response format")
            return result["response"]
            
        except requests.exceptions.RequestException as e:
            logger.error(f"Error calling model API: {e}")
            raise HTTPException(status_code=500, detail="Failed to connect to model")
    
    def _build_system_prompt(self, mode: ConversationMode, language: str) -> str:
        """Build system prompt based on conversation mode"""
        base_prompt = f"You are an expert {language} developer assistant specializing in "
        
        mode_prompts = {
            ConversationMode.SECURITY_CHAT: f"{base_prompt}security analysis. Help identify and fix security vulnerabilities in code. Ask clarifying questions and provide step-by-step guidance.",
            
            ConversationMode.LOGIC_DEBUG: f"{base_prompt}logic analysis and debugging. Help trace through code logic, identify bugs, and suggest fixes. Break down complex problems step by step.",
            
            ConversationMode.PERFORMANCE_TUNING: f"{base_prompt}performance optimization. Analyze code performance, suggest optimizations, and explain trade-offs. Focus on efficiency and scalability.",
            
            ConversationMode.STYLE_DISCUSSION: f"{base_prompt}code style and best practices. Help improve code readability, maintainability, and adherence to language conventions.",
            
            ConversationMode.GENERAL_HELP: f"{base_prompt}general programming assistance. Provide comprehensive help with coding questions, explanations, and improvements."
        }
        
        return mode_prompts.get(mode, mode_prompts[ConversationMode.GENERAL_HELP])
    
    def _build_conversation_context(self, history: ConversationHistory) -> str:
        """Build conversation context from history"""
        context_parts = []
        
        if history.code_context:
            context_parts.append(f"Code Context:\n```{history.language}\n{history.code_context}\n```")
        
        # Include last few messages for context (limit to avoid token overflow)
        recent_messages = history.messages[-6:]  # Last 6 messages (3 exchanges)
        for msg in recent_messages:
            role = "User" if msg["role"] == "user" else "Assistant"
            context_parts.append(f"{role}: {msg['content']}")
        
        return "\n\n".join(context_parts)
    
    def get_conversation_summary(self, conversation_id: str) -> Dict[str, Any]:
        """Get summary of conversation"""
        if conversation_id not in self.conversations:
            return None
            
        history = self.conversations[conversation_id]
        return {
            "conversation_id": conversation_id,
            "message_count": len(history.messages),
            "mode": history.mode.value,
            "model": history.model,
            "language": history.language,
            "created_at": history.created_at.isoformat(),
            "last_updated": history.last_updated.isoformat(),
            "has_code_context": bool(history.code_context)
        }

class ConversationManager:
    """Manages conversations across different models"""
    
    def __init__(self):
        self.agents = {
            "deepseek-coder": ConversationalAgent("deepseek-coder:33b"),
            "starcoder2": ConversationalAgent("starcoder2:15b"), 
            "codellama": ConversationalAgent("codellama:34b"),
            "codestral": ConversationalAgent("codestral:22b"),
            "qwen2.5-coder": ConversationalAgent("qwen2.5-coder:14b")
        }
        
    async def chat(self, request: ConversationRequest) -> ConversationResponse:
        """Route conversation to appropriate model"""
        if request.model not in self.agents:
            raise HTTPException(
                status_code=400, 
                detail=f"Unsupported model: {request.model}. Available: {list(self.agents.keys())}"
            )
            
        agent = self.agents[request.model]
        
        if request.conversation_id and request.conversation_id in agent.conversations:
            return await agent.continue_conversation(request)
        else:
            return await agent.start_conversation(request)
    
    def get_active_conversations(self) -> List[Dict[str, Any]]:
        """Get list of all active conversations"""
        conversations = []
        for agent_name, agent in self.agents.items():
            for conv_id in agent.conversations:
                summary = agent.get_conversation_summary(conv_id)
                if summary:
                    summary["agent"] = agent_name
                    conversations.append(summary)
        return conversations
    
    def get_conversation_history(self, conversation_id: str) -> Optional[ConversationHistory]:
        """Get full conversation history"""
        for agent in self.agents.values():
            if conversation_id in agent.conversations:
                return agent.conversations[conversation_id]
        return None

class QwenOrchestrator:
    """Qwen 2.5 14B orchestrator for conversational coordination"""
    
    def __init__(self, api_url: str = "http://localhost:11434"):
        self.model_name = "qwen2.5-coder:14b"
        self.api_url = api_url
        self.conversations: Dict[str, ConversationHistory] = {}
        
    async def orchestrate_conversation(self, request: ConversationRequest) -> ConversationResponse:
        """Handle conversation with orchestration logic"""
        conversation_id = request.conversation_id or str(uuid.uuid4())
        
        # Get or create conversation history
        if conversation_id in self.conversations:
            history = self.conversations[conversation_id]
        else:
            history = ConversationHistory(
                conversation_id=conversation_id,
                code_context=request.code_context,
                language=request.language,
                mode=ConversationMode.GENERAL_HELP,
                model="qwen2.5-coder"
            )
            self.conversations[conversation_id] = history
        
        # Add user message to history
        history.messages.append({
            "role": "user",
            "content": request.message,
            "timestamp": datetime.utcnow().isoformat()
        })
        
        # Analyze user intent
        intent_analysis = await self._analyze_user_intent(request.message, history)
        
        # Generate response based on intent
        if intent_analysis["needs_clarification"]:
            response_text = await self._ask_clarifying_questions(intent_analysis, history)
        elif intent_analysis["needs_code_review"]:
            response_text = await self._generate_review_prompt(intent_analysis, history)
        elif intent_analysis["needs_code_generation"]:
            response_text = await self._generate_code_prompt(intent_analysis, history)
        else:
            response_text = await self._general_conversation(request, history)
        
        # Add response to history
        history.messages.append({
            "role": "assistant",
            "content": response_text,
            "timestamp": datetime.utcnow().isoformat()
        })
        
        history.last_updated = datetime.utcnow()
        
        return ConversationResponse(
            response=response_text,
            conversation_id=conversation_id,
            model_used="qwen2.5-coder",
            mode=ConversationMode.GENERAL_HELP,
            confidence=intent_analysis.get("confidence", 0.8),
            timestamp=datetime.utcnow()
        )
    
    async def _analyze_user_intent(self, message: str, history: ConversationHistory) -> Dict[str, Any]:
        """Analyze user intent to determine next action"""
        context = self._build_analysis_context(message, history)
        
        system_prompt = """You are Qwen 2.5 14B, an intelligent code conversation orchestrator. 
Analyze the user's message and determine:

1. needs_clarification: Does the request need more details before proceeding?
2. needs_code_review: Does this require the specialized review chain (DeepSeek, StarCoder, etc.)?
3. needs_code_generation: Does this require generating new code?
4. confidence: How confident are you in this analysis (0.0-1.0)?
5. clarifying_questions: If clarification needed, what questions to ask?
6. suggested_action: What should happen next?

Respond in JSON format only."""

        prompt = f"{system_prompt}\n\nContext: {context}\n\nUser message: {message}\n\nAnalysis:"
        
        try:
            response = await self._call_model(prompt)
            return json.loads(response)
        except (json.JSONDecodeError, Exception) as e:
            logger.error(f"Intent analysis error: {e}")
            return {
                "needs_clarification": True,
                "needs_code_review": False,
                "needs_code_generation": False,
                "confidence": 0.5,
                "clarifying_questions": ["Could you provide more details about what you're trying to accomplish?"],
                "suggested_action": "ask_for_clarification"
            }
    
    async def _ask_clarifying_questions(self, intent_analysis: Dict[str, Any], history: ConversationHistory) -> str:
        """Generate clarifying questions based on intent analysis"""
        questions = intent_analysis.get("clarifying_questions", [])
        
        if not questions:
            questions = ["Could you provide more details about what you're trying to accomplish?"]
        
        context = self._build_conversation_context(history)
        
        system_prompt = """You are Qwen 2.5 14B, a helpful code conversation orchestrator.
Ask thoughtful clarifying questions to better understand the user's needs.
Be conversational and helpful. Focus on understanding:
- What they're trying to build or fix
- What programming language/framework
- What specific challenges they're facing
- What their experience level is"""

        prompt = f"{system_prompt}\n\nConversation context:\n{context}\n\nSuggested questions: {questions}\n\nGenerate a helpful response with clarifying questions:"
        
        return await self._call_model(prompt)
    
    async def _generate_review_prompt(self, intent_analysis: Dict[str, Any], history: ConversationHistory) -> str:
        """Generate optimized prompt for the review chain"""
        context = self._build_conversation_context(history)
        
        system_prompt = """You are Qwen 2.5 14B orchestrating a code review.
The user needs their code reviewed by the specialized review chain:
- DeepSeek-Coder: Security & comprehensive analysis
- StarCoder2: Logic & bug detection  
- CodeLlama: Performance optimization
- Codestral: Style & polish

Generate a clear, structured prompt that will help the review chain understand:
1. What specific aspects to focus on
2. The context and purpose of the code
3. Any particular concerns or requirements
4. The target language/framework

Also explain to the user what will happen next."""

        prompt = f"{system_prompt}\n\nConversation context:\n{context}\n\nGenerate review coordination response:"
        
        return await self._call_model(prompt)
    
    async def _generate_code_prompt(self, intent_analysis: Dict[str, Any], history: ConversationHistory) -> str:
        """Generate optimized prompt for code generation by specialized models"""
        context = self._build_conversation_context(history)
        
        system_prompt = """You are Qwen 2.5 14B orchestrating code generation.
Instead of writing code yourself, you create optimized prompts for the specialized models:
- DeepSeek-Coder: For complex, secure implementations
- StarCoder2: For logic-heavy or multi-language solutions
- CodeLlama: For performance-critical code
- Codestral: For clean, well-structured code

Based on the conversation, determine which model should handle this and create a detailed prompt.
Also explain to the user your reasoning and what will happen next."""

        prompt = f"{system_prompt}\n\nConversation context:\n{context}\n\nGenerate code generation coordination response:"
        
        return await self._call_model(prompt)
    
    async def _general_conversation(self, request: ConversationRequest, history: ConversationHistory) -> str:
        """Handle general conversation"""
        context = self._build_conversation_context(history)
        
        system_prompt = """You are Qwen 2.5 14B, a helpful code conversation assistant.
You're the conversational layer for The Apparatus code review system.
Be helpful, ask good questions, and guide users toward productive outcomes.
If they need code review or generation, explain how the specialized models can help."""

        prompt = f"{system_prompt}\n\nConversation context:\n{context}\n\nUser: {request.message}\n\nResponse:"
        
        return await self._call_model(prompt)
    
    async def _call_model(self, prompt: str) -> str:
        """Call Qwen 2.5 14B model"""
        try:
            payload = {
                "model": self.model_name,
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": 0.7,
                    "top_p": 0.9,
                    "max_tokens": 2000
                }
            }
            
            response = requests.post(f"{self.api_url}/api/generate", json=payload, timeout=60)
            
            if response.status_code != 200:
                logger.error(f"Qwen API error: {response.status_code} - {response.text}")
                raise HTTPException(status_code=500, detail=f"Model API error: {response.status_code}")
                
            result = response.json()
            if "response" not in result:
                raise HTTPException(status_code=500, detail="Invalid model response format")
            return result["response"]
            
        except requests.exceptions.RequestException as e:
            logger.error(f"Error calling Qwen model: {e}")
            raise HTTPException(status_code=500, detail=f"Failed to connect to Qwen model: {str(e)}")
    
    def _build_analysis_context(self, message: str, history: ConversationHistory) -> str:
        """Build context for intent analysis"""
        context_parts = []
        
        if history.code_context:
            context_parts.append(f"Code context provided: {len(history.code_context)} characters")
        
        if len(history.messages) > 2:
            recent_messages = history.messages[-4:]  # Last 4 messages
            context_parts.append("Recent conversation:")
            for msg in recent_messages[:-1]:  # Exclude current message
                role = "User" if msg["role"] == "user" else "Assistant"
                context_parts.append(f"{role}: {msg['content'][:100]}...")
        
        context_parts.append(f"Language: {history.language}")
        
        return "\n".join(context_parts)
    
    def _build_conversation_context(self, history: ConversationHistory) -> str:
        """Build conversation context"""
        context_parts = []
        
        if history.code_context:
            context_parts.append(f"Code Context:\n```{history.language}\n{history.code_context}\n```")
        
        # Include recent messages for context
        recent_messages = history.messages[-6:]  # Last 6 messages
        for msg in recent_messages:
            role = "User" if msg["role"] == "user" else "Assistant"
            context_parts.append(f"{role}: {msg['content']}")
        
        return "\n\n".join(context_parts)

# Global orchestrator and conversation manager instances
qwen_orchestrator = QwenOrchestrator()
conversation_manager = ConversationManager()